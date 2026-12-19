"""interactive-drama: the GDScript assets and SKILL.md patterns, run headless on Godot 4.8."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/genres/interactive-drama"
RUNNER = ROOT / "skills/godot/godot-dev-cycle/assets/test_runner.gd"
ENGINE = os.environ.get("GODOT_BIN") or os.environ.get("GODOT_MONO_BIN") or shutil.which("godot") or shutil.which("godot4")


def gdscript_block(heading, index=0):
    section = (SKILL / "SKILL.md").read_text(encoding="utf-8").split(heading, 1)
    if len(section) < 2:
        raise AssertionError(f"Missing heading {heading!r} in SKILL.md")
    return re.findall(r"```gdscript\n(.*?)```", section[1], re.S)[index]


def asset(name):
    return (SKILL / "assets" / name).read_text(encoding="utf-8")


SCENE = """\
[gd_scene format=3]
[ext_resource type="Script" path="res://drama_scene.gd" id="1"]
[ext_resource type="Script" path="res://timed_choice.gd" id="2"]
[ext_resource type="Script" path="res://quick_time_event.gd" id="3"]
[node name="Drama" type="Control"]
script = ExtResource("1")
[node name="Lines" type="Label" parent="."]
unique_name_in_owner = true
[node name="Choices" type="VBoxContainer" parent="."]
unique_name_in_owner = true
[node name="TimedChoice" type="Node" parent="."]
unique_name_in_owner = true
script = ExtResource("2")
[node name="QuickTimeEvent" type="Node" parent="."]
unique_name_in_owner = true
script = ExtResource("3")
"""

# Behaviour the C# module checks too (tests/test_csharp_interactive_drama.py).
DRAMA_TESTS = '''\
extends RefCounted

const STORY := "res://story/night_ferry.beats.json"


func director() -> StoryDirector:
    return StoryDirector.new(StoryDirector.load_graph(STORY))


func ids(choices: Array) -> Array:
    return choices.map(func(choice: Dictionary) -> String: return choice.id)


## Takes choices in order; beats with "next" advance by themselves.
func play(d: StoryDirector, choices: Array) -> void:
    for choice: String in choices:
        while d.beat().has("next"):
            d.advance()
        d.choose(choice)


func press() -> InputEventAction:
    var event := InputEventAction.new()
    event.action = &"ui_accept"
    event.pressed = true
    return event


func test_start_enters_the_first_beat_with_fresh_state(t) -> void:
    var d := director()
    var entered := []
    d.beat_entered.connect(func(id: String, _beat: Dictionary) -> void: entered.append(id))
    d.start()
    d.vars.trust = 5.0
    d.start()
    t.equal("pier,pier", ",".join(entered), "entered")
    t.equal(0.0, d.vars.trust, "trust starts again from the graph (JSON numbers are floats)")
    t.equal(0, d.path.size(), "path cleared")


func test_a_choice_applies_its_consequence_on_the_edge(t) -> void:
    var d := director()
    d.start()
    d.advance()
    t.check(d.choose("truth"), "truth is on offer")
    t.equal(1.0, d.vars.trust, "trust")
    t.equal("dock", d.beat_id, "beat")
    t.equal("pier>next|radio>truth", "|".join(d.path), "path")


func test_a_gated_choice_is_hidden_and_refused(t) -> void:
    var d := director()
    d.start()
    play(d, ["truth", "leave"])
    t.equal(["guess"], ids(d.available_choices()), "no clues: only guess")
    t.check(not d.choose("deduce"), "deduce refused")
    t.equal("boathouse", d.beat_id, "still at the boathouse")
    t.equal(3, d.path.size(), "nothing recorded")


func test_an_investigation_clue_is_offered_once(t) -> void:
    var d := director()
    d.start()
    play(d, ["truth", "rope"])
    t.equal("dock", d.beat_id, "back at the hub")
    t.equal(1.0, d.vars.clues, "one clue")
    t.equal(["prints", "lantern", "leave"], ids(d.available_choices()), "rope is gone")


func test_a_timeout_takes_the_default(t) -> void:
    var d := director()
    d.start()
    d.advance()
    t.check(d.time_out(), "default taken")
    t.equal("radio>hesitate", d.path[-1], "edge")
    t.equal(-1.0, d.vars.trust, "trust")


func test_a_failed_qte_moves_the_story_on(t) -> void:
    var d := director()
    d.start()
    play(d, ["lie", "leave", "guess"])
    t.equal("jump", d.beat_id, "at the QTE")
    d.resolve_qte(false)
    t.equal("open_water", d.beat_id, "the story continues")
    t.equal(true, d.vars.pilot_hurt, "failure has a cost")
    t.equal(-1.0, d.vars.trust, "trust")


func test_the_first_matching_branch_wins(t) -> void:
    var d := director()
    d.start()
    play(d, ["truth", "rope", "prints", "leave", "deduce"])
    d.resolve_qte(true)
    d.advance()
    t.equal("together", d.beat_id, "help_comes is listed before own_search")
    t.equal("dawn_together", d.beat().get("ending", ""), "ending")


func test_an_ending_fires_once_when_a_listener_advances_at_once(t) -> void:
    var d := director()
    var endings := []
    d.ending_reached.connect(func(id: String) -> void: endings.append(id))
    var advance_at_once := func(_id: String, beat: Dictionary) -> void:
        if beat.has("next") or beat.has("branch"):
            d.advance()
    d.beat_entered.connect(advance_at_once)
    d.start()
    play(d, ["lie", "leave", "guess"])
    d.resolve_qte(true)
    d.beat_entered.disconnect(advance_at_once)       # the lambda holds d: break the cycle
    t.equal("lost", d.beat_id, "a lie and no clues")
    t.equal(["lost_at_sea"], endings, "one ending signal")


func test_a_save_in_the_middle_of_a_branch_resumes_the_same_story(t) -> void:
    var first := director()
    first.start()
    play(first, ["lie", "rope"])
    t.equal(OK, StorySave.write(first, "user://drama_slot.json"), "saved")
    var second := director()
    var entered := []
    second.beat_entered.connect(func(id: String, _beat: Dictionary) -> void: entered.append(id))
    t.check(StorySave.read(second, "user://drama_slot.json"), "loaded")
    t.equal(["dock"], entered, "the beat is entered again")
    t.equal(1.0, second.vars.clues, "clues")
    t.equal(true, second.vars.lied, "the lie is remembered")
    t.equal(["prints", "lantern", "leave"], ids(second.available_choices()), "the rope stays searched")
    for d: StoryDirector in [first, second]:
        play(d, ["prints", "leave", "deduce"])
        d.resolve_qte(true)
        d.advance()
    t.equal("|".join(first.path), "|".join(second.path), "same path")
    t.equal("found_alone", second.beat().get("ending", ""), "same ending")


func test_a_foreign_or_stale_save_is_refused_and_changes_nothing(t) -> void:
    var d := director()
    d.start()
    var data := d.to_save()
    data.beat = "removed_in_a_patch"
    t.check(not d.load_save(data), "missing beat refused")
    data.beat = "radio"
    data.story = "another_story"
    t.check(not d.load_save(data), "other story refused")
    data.story = "night_ferry"
    data.format = 2
    t.check(not d.load_save(data), "newer format refused")
    t.equal("pier", d.beat_id, "unchanged")
    t.check(not StorySave.read(d, "user://no_such_slot.json"), "missing file refused")
    data.format = 1
    data.vars = {"lied": true, "flag_removed_since": true}
    t.check(d.load_save(data), "an old save loads")
    t.equal("radio", d.beat_id, "at the saved beat")
    t.check(not d.vars.has("flag_removed_since"), "removed variable dropped")
    t.equal(0.0, d.vars.clues, "missing variable keeps its start value")
    t.equal(true, d.vars.lied, "saved value kept")


func test_a_timed_choice_picks_the_default_when_time_runs_out(t) -> void:
    var timed := TimedChoice.new()
    var results := []
    timed.resolved.connect(func(id: String, timed_out: bool) -> void: results.append([id, timed_out]))
    timed.open(6.0, "hesitate")
    timed.tick(5.9)
    t.equal(0, results.size(), "still open at 5.9 s")
    timed.tick(0.2)
    timed.pick("truth")
    t.equal([["hesitate", true]], results, "default once, late pick ignored")
    timed.free()


func test_a_pick_wins_and_a_zero_scale_turns_the_timer_off(t) -> void:
    var timed := TimedChoice.new()
    var results := []
    timed.resolved.connect(func(id: String, timed_out: bool) -> void: results.append([id, timed_out]))
    timed.open(6.0, "hesitate")
    timed.pick("truth")
    timed.tick(10.0)
    timed.timer_scale = 0.0
    timed.open(6.0, "hesitate")
    timed.tick(100.0)
    timed.pick("lie")
    timed.timer_scale = 2.0
    timed.open(6.0, "hesitate")
    t.equal([["truth", false], ["lie", false]], results, "picks only")
    t.equal(12.0, timed.duration, "a scale of 2 doubles the timer")
    timed.free()


func test_pausing_the_tree_pauses_the_countdown(t) -> void:
    var timed := TimedChoice.new()
    t.scratch.add_child(timed)
    var results := []
    timed.resolved.connect(func(id: String, timed_out: bool) -> void: results.append([id, timed_out]))
    timed.open(0.2, "hesitate")
    t.tree.paused = true
    await t.seconds(0.4)
    var while_paused := results.size()
    t.tree.paused = false
    await t.seconds(0.4)
    t.equal(0, while_paused, "no timeout while paused")
    t.equal([["hesitate", true]], results, "times out after unpausing")


func test_a_qte_press_succeeds_and_a_timeout_fails(t) -> void:
    var qte := QuickTimeEvent.new()
    t.scratch.add_child(qte)
    qte.set_process(false)
    var results := []
    qte.resolved.connect(func(success: bool) -> void: results.append(success))
    qte.open(&"ui_accept", 1.5)
    qte._unhandled_input(press())
    qte._unhandled_input(press())
    qte.open(&"ui_accept", 1.5)
    qte.tick(1.6)
    t.equal([true, false], results, "one result per open")


func test_a_mash_qte_ignores_key_repeat(t) -> void:
    var qte := QuickTimeEvent.new()
    t.scratch.add_child(qte)
    qte.set_process(false)
    var results := []
    qte.resolved.connect(func(success: bool) -> void: results.append(success))
    qte.open(&"ui_accept", 2.0, 3)
    var held := InputEventKey.new()
    held.keycode = KEY_ENTER
    held.pressed = true
    held.echo = true
    for i in 5:
        qte._unhandled_input(held)
    t.equal(0, qte.presses, "repeats are not presses")
    for i in 3:
        qte._unhandled_input(press())
    t.equal([true], results, "three presses win")


func test_auto_succeed_resolves_on_the_next_frame(t) -> void:
    var qte := QuickTimeEvent.new()
    t.scratch.add_child(qte)
    var results := []
    qte.resolved.connect(func(success: bool) -> void: results.append(success))
    qte.auto_succeed = true
    qte.window_scale = 2.0
    qte.open(&"ui_accept", 1.0)
    var at_once := results.size()
    t.equal(2.0, qte.time_left, "a scale of 2 doubles the window")
    await t.process_frames(1)
    t.equal(0, at_once, "not inside open()")
    t.equal([true], results, "succeeds by itself")


func status(rows: Array[Dictionary], beat: String, edge: String) -> String:
    for row in rows:
        if row.beat == beat and row.edge == edge:
            return row.status
    return "(missing)"


func test_the_flowchart_marks_this_run_earlier_runs_and_locked_edges(t) -> void:
    var graph := StoryDirector.load_graph(STORY)
    var record := FlowchartRecord.new()
    var first := director()
    first.start()
    play(first, ["truth", "leave", "guess"])
    record.record(first.path)
    var second := director()
    second.start()
    play(second, ["lie", "rope"])
    var rows := record.chapter_rows(graph, "storm", second.path)
    t.equal("before", status(rows, "radio", "truth"), "an earlier run")
    t.equal("this_run", status(rows, "radio", "lie"), "this run")
    t.equal("locked", status(rows, "radio", "hesitate"), "never taken")
    t.equal("(missing)", status(rows, "open_water", "help_comes"), "other chapters left out")
    t.equal(12, rows.size(), "every storm edge")
    record.record(second.path)
    t.equal(6.0 / 15.0, record.completion(graph), "6 of 15 edges uncovered")
    record.save("user://drama_flowchart.json")
    var reloaded := FlowchartRecord.new()
    reloaded.load_from("user://drama_flowchart.json")
    t.equal(record.completion(graph), reloaded.completion(graph), "survives a restart")


func button(scene: Node, text: String) -> Button:
    for child in scene.choice_box.get_children():
        if child.text == text and not child.is_queued_for_deletion():
            return child
    return null


func test_the_scene_plays_beats_from_clicks_and_a_qte(t) -> void:
    var scene: Node = load("res://drama.tscn").instantiate()
    t.scratch.add_child(scene)
    await t.process_frames(2)
    t.equal("radio", scene.director.beat_id, "pier advanced by itself")
    t.equal(3, scene.choice_box.get_child_count(), "three choices")
    button(scene, "FERRY_RADIO_TRUTH").pressed.emit()
    await t.process_frames(1)
    t.equal(4, scene.choice_box.get_child_count(), "the dock hub")
    button(scene, "FERRY_DOCK_LEAVE").pressed.emit()
    await t.process_frames(1)
    t.equal(1, scene.choice_box.get_child_count(), "no clues: one choice")
    button(scene, "FERRY_BOATHOUSE_GUESS").pressed.emit()
    t.equal("jump", scene.director.beat_id, "at the QTE")
    scene.qte._unhandled_input(press())
    await t.process_frames(2)
    t.equal("dawn_together", scene.director.beat().get("ending", ""), "ending")
    t.equal("FERRY_END_TOGETHER", scene.lines.text, "ending line shown")


func test_the_scene_takes_the_default_when_the_timer_runs_out(t) -> void:
    var scene: Node = load("res://drama.tscn").instantiate()
    t.scratch.add_child(scene)
    await t.process_frames(2)
    scene.timed_choice.tick(6.5)
    t.equal("dock", scene.director.beat_id, "moved on")
    t.equal("radio>hesitate", scene.director.path[-1], "the default")
'''


def project_files():
    return {
        "project.godot": ('config_version=5\n[application]\nconfig/name="Drama"\n'
                          '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'),
        "story_director.gd": asset("story_director.gd"),
        "timed_choice.gd": asset("timed_choice.gd"),
        "quick_time_event.gd": asset("quick_time_event.gd"),
        "flowchart_record.gd": asset("flowchart_record.gd"),
        "story/night_ferry.beats.json": asset("night_ferry.beats.json"),
        "drama_scene.gd": gdscript_block("### 2. Play beats in a scene"),
        "story_save.gd": gdscript_block("### 3. Save and load in the middle of a branch"),
        "drama.tscn": SCENE,
        "tests/test_runner.gd": RUNNER.read_text(encoding="utf-8"),
        "tests/test_routes.gd": gdscript_block("### 4. Route tests from the checker"),
        "tests/test_drama.gd": DRAMA_TESTS,
    }


@unittest.skipUnless(ENGINE, "Set GODOT_BIN to a Godot 4.8 editor")
class InteractiveDramaGdscript(unittest.TestCase):
    maxDiff = None

    def run_project(self, files):
        with tempfile.TemporaryDirectory() as directory:
            for name, content in files.items():
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            godot = [ENGINE, "--headless", "--path", directory]
            subprocess.run(godot + ["--import"], capture_output=True, timeout=300)
            done = subprocess.run(godot + ["--script", "res://tests/test_runner.gd"], capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=300)
            return done.returncode, done.stdout + done.stderr

    def test_assets_and_patterns_pass(self):
        code, log = self.run_project(project_files())
        self.assertEqual(code, 0, log)
        self.assertIn("Results: 22 passed, 0 failed", log, log)
        self.assertNotIn("SCRIPT ERROR", log, log)


if __name__ == "__main__":
    unittest.main()
