"""adaptive-difficulty: the GDScript templates, the profile Resource and the published patterns.

Builds one throwaway Godot project from the skill's assets, the SKILL.md blocks and the
telemetry sink in references/signals-and-events.md, with godot-telemetry's real autoload, runs
every GDScript test in it with godot-dev-cycle's test_runner.gd, and reports each test separately.
Needs GODOT_BIN (or GODOT_MONO_BIN, or godot on PATH); skipped without it.
"""
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/disciplines/adaptive-difficulty"
RUNNER = ROOT / "skills/godot/godot-dev-cycle/assets/test_runner.gd"
TELEMETRY = ROOT / "skills/godot/godot-telemetry/assets/telemetry.gd"
ENGINE = os.environ.get("GODOT_BIN") or os.environ.get("GODOT_MONO_BIN") or shutil.which("godot") or shutil.which("godot4")
TEMPLATES = ("skill_estimator.gd", "difficulty_knob.gd", "difficulty_profile.gd", "difficulty_director.gd")


def block(heading, language, index=0, doc="SKILL.md"):
    section = (SKILL / doc).read_text(encoding="utf-8").split(heading, 1)
    if len(section) < 2:
        raise AssertionError(f"Missing heading {heading!r} in {doc}")
    blocks = re.findall(r"```" + language + r"\n(.*?)```", section[1], re.S)
    if len(blocks) <= index:
        raise AssertionError(f"Missing {language} block {index} after {heading!r} in {doc}")
    return blocks[index]


# Checks of the templates' contract that the published pattern does not cover.
CONTRACT = '''\
extends RefCounted

const PROFILE := "res://difficulty/forest_1.tres"
# Keys of godot-telemetry's envelope (references/event-schema.md), besides "event".
const ENVELOPE := ["v", "seq", "session", "run", "build", "ts", "t_ms", "game_ms", "level", "data"]

func make(t, overrides := {}) -> DifficultyDirector:
	var profile: DifficultyProfile = load(PROFILE).duplicate()
	for key in overrides:
		profile.set(key, overrides[key])
	var director := DifficultyDirector.new()
	t.scratch.add_child(director)
	director.set_process(false)
	director.start(profile)
	return director

func of_type(director: DifficultyDirector, type: String) -> Array:
	return director.events.filter(func(e: Dictionary) -> bool: return e["event"] == type)

func near(t, expected: float, actual: float, label: String) -> void:
	t.check(is_equal_approx(expected, actual), "%s: expected %s, got %s" % [label, expected, actual])

func test_changes_wait_for_play_time_and_attempts(t) -> void:
	# 10 s attempts: the 30 s cooldown is what holds; 60 s attempts: the 2-attempt minimum is.
	for seconds in [10.0, 60.0]:
		var director := make(t)
		for i in 60:
			director.advance(seconds)
			director.record_attempt(i < 30)
		var attempts_seen := 0
		var last_ms := -INF
		var changes := 0
		for e in director.events:
			if e["event"] == "difficulty_attempt":
				attempts_seen += 1
			elif e["event"] == "difficulty_adjusted":
				changes += 1
				t.check(e["play_ms"] - last_ms >= 30000, "%s s attempts: change %.0f ms after the last" % [seconds, e["play_ms"] - last_ms])
				t.check(attempts_seen >= 2, "%s s attempts: change after %d attempts" % [seconds, attempts_seen])
				attempts_seen = 0
				last_ms = e["play_ms"]
		t.check(changes >= 4, "%s s attempts: the level moved up and down (%d changes)" % [seconds, changes])

func test_every_change_is_logged_and_signalled(t) -> void:
	var director := make(t)
	var signalled := []
	var logged := []
	director.difficulty_changed.connect(func(from: float, to: float) -> void: signalled.append(to))
	director.event_logged.connect(func(e: Dictionary) -> void: logged.append(e))
	var changes := 0
	for i in 80:
		var before := director.level
		director.advance(15.0)
		director.record_attempt(i < 40)
		if not is_equal_approx(before, director.level):
			changes += 1
	var adjusted := of_type(director, "difficulty_adjusted")
	t.check(changes >= 4, "the run moved the level (%d changes)" % changes)
	t.equal(changes, adjusted.size(), "one difficulty_adjusted per change")
	t.equal(changes, signalled.size(), "one difficulty_changed per change")
	t.equal(director.events.size(), logged.size(), "every event went out through event_logged")
	for e in adjusted:
		for key in ["event", "reason", "from", "to", "skill", "uncertainty", "expected", "knobs", "profile", "play_ms"]:
			t.check(e.has(key), "difficulty_adjusted has %s" % key)
		t.check(e["reason"] in ["too_easy", "too_hard"], "reason %s" % e["reason"])
		t.equal("forest_1", e["profile"], "profile id is a String")
		t.equal(4, e["knobs"].size(), "every knob value is logged")
		t.check(JSON.parse_string(JSON.stringify(e)) is Dictionary, "event survives JSON")

func test_profile_resource_and_knob_values(t) -> void:
	var profile: DifficultyProfile = load(PROFILE)
	t.equal(&"forest_1", profile.id, "id from the .tres")
	t.equal(4, profile.knobs.size(), "knobs from the .tres")
	t.equal(0.9, profile.max_level, "bounds from the .tres")
	var director := make(t)
	director.level = 0.0
	t.equal(0.6, director.value(&"enemy_damage"), "easy end")
	t.equal(2.0, director.value(&"pack_size"), "count at the easy end")
	director.level = 0.5
	t.equal(4.5, director.value(&"spawn_interval"), "easy may be larger than hard")
	t.equal(4.0, director.value(&"pack_size"), "count snapped to its step")
	director.level = 1.0
	near(t, 1.3, director.value(&"enemy_damage"), "hard end")
	t.equal(5.0, director.value(&"pack_size"), "count at the hard end")
	var knob := DifficultyKnob.new()
	knob.easy = 1.0
	knob.hard = 2.6
	knob.step = 1.0
	t.equal(2.6, knob.value_at(1.0), "snapping never leaves the range")
	t.equal(1.0, knob.value_at(-3.0), "levels below 0 read the easy end")
	t.expect_error("has no knob")
	t.equal(7.0, director.value(&"missing", 7.0), "a missing knob returns the fallback")

func test_next_level_keeps_the_estimate_inside_its_own_bounds(t) -> void:
	var director := make(t)
	for i in 30:
		director.advance(15.0)
		director.record_attempt(true)
	var skill := director.estimator.skill
	t.check(director.level > 0.6, "a strong start climbed (%.2f)" % director.level)
	var next: DifficultyProfile = load(PROFILE).duplicate()
	next.id = &"forest_2"
	next.max_level = 0.6
	director.use_profile(next)
	t.equal(skill, director.estimator.skill, "the estimate carries over")
	t.equal(0.6, director.level, "the level is inside the new bounds")
	var last: Dictionary = director.events[-1]
	t.equal("profile", last["reason"], "logged as a profile change")
	t.equal("forest_2", last["profile"], "with the new profile id")

func test_offers_help_once_per_streak_of_failures(t) -> void:
	var director := make(t)
	var offers := []
	director.assist_suggested.connect(func(failures: int) -> void: offers.append(failures))
	for i in 12:
		director.record_attempt(false)
	t.equal(1, offers.size(), "one offer for one streak")
	t.equal(5, offers[0], "after offer_assist_after failures")
	director.record_attempt(true)
	for i in 5:
		director.record_attempt(false)
	t.equal(2, offers.size(), "a clear starts a new streak")
	t.equal(2, of_type(director, "difficulty_assist_offered").size(), "each offer is logged")

func test_fixed_difficulty_logs_but_never_moves(t) -> void:
	var director := make(t)
	director.adaptive = false
	director.level = 0.3
	for i in 40:
		director.advance(15.0)
		director.record_attempt(true)
	t.equal(0.3, director.level, "the chosen level holds")
	t.equal(0, of_type(director, "difficulty_adjusted").size(), "no adjustments")
	t.equal(40, of_type(director, "difficulty_attempt").size(), "attempts still logged")

func test_a_strong_player_who_starts_failing_gets_relief_quickly(t) -> void:
	var director := make(t)
	for i in 60:
		director.advance(15.0)
		director.record_attempt(true)
	var top := director.level
	var failures := 0
	while director.level >= top and failures < 30:
		director.advance(15.0)
		director.record_attempt(false)
		failures += 1
	t.check(failures <= 4, "eased off after %d failures" % failures)

func test_estimator_calibrates_learns_and_forgets(t) -> void:
	var e := SkillEstimator.new()
	e.calibrate(0.4, 0.7)
	t.check(is_equal_approx(e.level_for(0.7), 0.4), "level_for undoes calibrate")
	t.check(is_equal_approx(e.expected(0.4), 0.7), "expected matches the target there")
	var before := e.skill
	e.observe(1.0, 0.4)
	var first_step := e.skill - before
	t.check(first_step > 0.0, "a clear raises the estimate")
	for i in 20:
		e.observe(float(i % 2), 0.4)
	before = e.skill
	e.observe(1.0, 0.4)
	t.check(e.skill - before < first_step * 0.5, "steps shrink as evidence builds up")
	e.forget(0.5)
	t.check(e.uncertainty > 0.5 and e.uncertainty < 0.6, "forget raises uncertainty")
	e.forget(5.0)
	t.equal(1.0, e.uncertainty, "uncertainty stays at most 1")

func test_encounter_reads_knobs_at_begin_and_reports_signals(t) -> void:
	Difficulty.start(load(PROFILE))
	var level_root: Node2D = load("res://levels/forest_1.gd").new()
	t.scratch.add_child(level_root)
	t.equal("profile", Difficulty.events[-1]["reason"], "the level handed over its profile")
	var encounter := Encounter.new()
	t.scratch.add_child(encounter)
	Difficulty.level = 0.5
	encounter.begin()
	t.equal(4, encounter.enemy_count, "pack_size at level 0.5")
	near(t, 0.95, encounter.enemy_damage, "enemy_damage at level 0.5")
	Difficulty.level = 0.9
	near(t, 0.95, encounter.enemy_damage, "values read at begin() do not change mid-fight")
	encounter.on_player_hurt(25.0)
	Difficulty.advance(12.0)
	encounter.end(true)
	var e: Dictionary = Difficulty.events.filter(func(x: Dictionary) -> bool: return x["event"] == "difficulty_attempt")[-1]
	t.equal(0.25, e["signals"]["damage_taken_ratio"], "damage as a share of max health")
	t.equal(0.875, e["outcome"], "a costly clear scores below 1")
	near(t, 0.9, e["difficulty"], "logged at the difficulty it was played at")
	t.equal(12000, e["signals"]["duration_ms"], "duration in ms on the director's clock")
	t.equal(4, e["signals"]["enemy_count"], "extra signals are logged")

func test_events_fit_the_telemetry_contract(t) -> void:
	var director := make(t)
	for i in 12:
		director.advance(15.0)
		director.record_attempt(i >= 6)
	var names := {}
	for e in director.events:
		var event_name: String = e["event"]
		names[event_name] = true
		t.check(event_name.begins_with("difficulty_"), "%s keeps the skill's prefix" % event_name)
		for key in ENVELOPE:
			t.check(not e.has(key), "%s has no envelope key %s" % [event_name, key])
		t.check(e.get("play_ms") is int, "%s logs play_ms as integer milliseconds" % event_name)
		if event_name != "difficulty_adjusted":
			var value: Variant = e.get("difficulty")
			t.check(value is float and value >= director.profile.min_level and value <= director.profile.max_level,
					"%s logs its difficulty (%s) within the bounds" % [event_name, value])
	t.equal(3, names.size(), "attempts, changes and an offer were logged")

func test_the_sink_writes_one_telemetry_line_per_event(t) -> void:
	t.check(Telemetry.is_recording(), "telemetry records in editor runs")
	t.scratch.add_child(load("res://difficulty/difficulty_telemetry.gd").new())
	Telemetry.start_level("forest_1")
	Difficulty.start(load(PROFILE))
	var first := Difficulty.events.size()
	for i in 8:
		Difficulty.advance(15.0)
		Difficulty.record_attempt(i >= 5, 0.25)
	Telemetry.end_level("quit")
	Telemetry.flush()
	var lines := []
	for text in FileAccess.get_file_as_string(Telemetry.file_path).split("\\n", false):
		var line: Dictionary = JSON.parse_string(text)
		if line["event"].begins_with("difficulty_"):
			lines.append(line)
	var sent := Difficulty.events.slice(first)
	t.equal(sent.size(), lines.size(), "one telemetry line per director event")
	t.check(sent.size() >= 9, "attempts, a change and an offer were sent (%d)" % sent.size())
	for i in mini(sent.size(), lines.size()):
		var line: Dictionary = lines[i]
		var data: Dictionary = line["data"]
		t.equal(sent[i]["event"], line["event"], "the name keeps its prefix")
		t.equal("forest_1", line["level"], "the envelope's level is the level id")
		t.check(not data.has("event") and not data.has("level"), "%s: no envelope keys in data" % line["event"])
		t.check(sent[i].has("event"), "the director's own copy keeps its name")
		t.equal(sent[i]["profile"], data["profile"], "the fields go into data")
		if sent[i].has("difficulty"):
			t.check(absf(sent[i]["difficulty"] - data["difficulty"]) < 0.0001, "difficulty in data")
'''

GDSCRIPT_TESTS = (
    "test_weak_average_and_strong_players_settle_near_the_target",
    "test_never_leaves_its_bounds",
    "test_changes_stop_once_settled",
)
CONTRACT_TESTS = tuple(re.findall(r"^func (test_\w+)\(", CONTRACT, re.M))


def project_files():
    files = {
        "project.godot": ('config_version=5\n[application]\nconfig/name="Adaptive difficulty"\n'
                          '[autoload]\nTelemetry="*res://telemetry.gd"\n'
                          'Difficulty="*res://difficulty/difficulty_director.gd"\n'
                          '[telemetry]\nrequire_consent.editor=false\n'),
        "difficulty/forest_1.tres": block("### 1. A level's profile as a Resource", "ini"),
        "levels/forest_1.gd": block("### 2. One encounter is one attempt", "gdscript", 0),
        "levels/encounter.gd": block("### 2. One encounter is one attempt", "gdscript", 1),
        "tests/test_difficulty_director.gd": block("### 3. Prove it with simulated players", "gdscript"),
        "difficulty/difficulty_telemetry.gd": block("## Into the telemetry stream", "gdscript", 0,
                                                    "references/signals-and-events.md"),
        "telemetry.gd": TELEMETRY.read_text(encoding="utf-8"),
        "tests/test_director_contract.gd": CONTRACT,
        "tests/test_runner.gd": RUNNER.read_text(encoding="utf-8"),
    }
    for name in TEMPLATES:
        files["difficulty/" + name] = (SKILL / "assets" / name).read_text(encoding="utf-8")
    return files


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN")
class AdaptiveDifficultyGdscriptTests(unittest.TestCase):
    log = ""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            for name, content in project_files().items():
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(textwrap.dedent(content), encoding="utf-8")
            subprocess.run([ENGINE, "--headless", "--path", directory, "--import"],
                           capture_output=True, timeout=180)
            done = subprocess.run([ENGINE, "--headless", "--path", directory, "--script",
                                   "res://tests/test_runner.gd", "--", "--timeout", "60",
                                   f"--telemetry-dir={Path(directory) / 'telemetry'}"],
                                  capture_output=True, encoding="utf-8", errors="replace", timeout=600)
            cls.code, cls.log = done.returncode, done.stdout + done.stderr

    def assert_passed(self, script, name):
        self.assertIn(f"PASS {script}::{name}\n", self.log, self.log)

    def test_published_simulation_tests_pass(self):
        for name in GDSCRIPT_TESTS:
            with self.subTest(name=name):
                self.assert_passed("test_difficulty_director", name)

    def test_template_contract(self):
        self.assertGreaterEqual(len(CONTRACT_TESTS), 8)
        for name in CONTRACT_TESTS:
            with self.subTest(name=name):
                self.assert_passed("test_director_contract", name)

    def test_run_is_clean(self):
        total = len(GDSCRIPT_TESTS) + len(CONTRACT_TESTS)
        self.assertIn(f"Results: {total} passed, 0 failed", self.log, self.log)
        self.assertEqual(self.code, 0, self.log)
        unexpected = [line for line in self.log.splitlines()
                      if re.match(r"\s*(SCRIPT ERROR|ERROR):", line) and "has no knob" not in line]
        self.assertEqual([], unexpected, self.log)


if __name__ == "__main__":
    unittest.main()
