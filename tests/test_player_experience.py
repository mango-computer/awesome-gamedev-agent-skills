"""player-experience: its GDScript patterns and assets on Godot 4.8, and the shared event names."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/disciplines/player-experience"
RUNNER = ROOT / "skills/godot/godot-dev-cycle/assets/test_runner.gd"
SCHEMA = ROOT / "skills/godot/godot-telemetry/references/event-schema.md"
ENGINE = os.environ.get("GODOT_BIN") or os.environ.get("GODOT_MONO_BIN") or shutil.which("godot") or shutil.which("godot4")
ASSETS = {"px/px_metrics.gd": "px_metrics.gd", "px/micro_survey.gd": "micro_survey.gd", "px/idle_watch.gd": "idle_watch.gd"}
PATTERNS = {
    "px_log.gd": ("### 1. Log the events", 0),
    "level.gd": ("### 1. Log the events", 1),
    "tests/test_px_level.gd": ("### 2. Read the proxies in a test", 0),
    "results_screen.gd": ("### 3. Ask one question at a natural break", 0),
    "game.gd": ("### 4. Pause and idle", 0),
    "px_report.gd": ("### 5. Read a telemetry log", 0),
}


def block(path, heading, index=0, language="gdscript"):
    section = path.read_text(encoding="utf-8").split(heading, 1)
    if len(section) < 2:
        raise AssertionError(f"missing heading {heading!r} in {path}")
    return re.findall(r"```" + language + r"\n(.*?)```", section[1], re.S)[index]


# Behaviour tests for the assets and patterns; the published test from Pattern 2 joins them.
TESTS = {
    "tests/test_px_metrics.gd": """\
extends RefCounted


func ev(event: String, t: float, fields := {}) -> Dictionary:
    var e := fields.duplicate()
    e["event"] = event
    e["t"] = t
    return e


func test_time_pause_and_idle(t) -> void:
    var report := PxMetrics.session([
        ev("session_start", 0.0),
        ev("experience_pause", 10.0), ev("experience_resume", 20.0),
        ev("experience_idle_start", 45.0, {"after_s": 15.0}), ev("experience_idle_end", 60.0),
        ev("session_end", 100.0),
    ])
    t.equal(100.0, report.session_s, "session length")
    t.equal(10.0, report.paused_s, "paused")
    t.equal(30.0, report.idle_s, "idle is backdated by after_s")
    t.equal(60.0, report.active_s, "active excludes pause and idle")
    t.check(is_equal_approx(report.idle_ratio, 30.0 / 90.0), "idle ratio over unpaused time")
    t.check(report.ended, "session_end seen")
    var overlap := PxMetrics.session([
        ev("session_start", 0.0), ev("experience_pause", 10.0),
        ev("experience_idle_start", 15.0, {"after_s": 10.0}), ev("experience_resume", 20.0),
        ev("experience_idle_end", 25.0),
        ev("session_end", 100.0),
    ])
    t.equal(80.0, overlap.active_s, "idle inside a pause is not subtracted twice")


func test_attempts_retries_replays_and_quit(t) -> void:
    var report := PxMetrics.session([
        ev("session_start", 0.0),
        ev("attempt_start", 0.0, {"segment": "1-1", "retry": false}),
        ev("death", 5.0, {"segment": "1-1", "x": 100.0, "y": 50.0}),
        ev("attempt_end", 5.0, {"segment": "1-1", "outcome": "fail"}),
        ev("attempt_start", 8.0, {"segment": "1-1", "retry": true}),
        ev("experience_hint", 10.0, {"segment": "1-1"}),
        ev("attempt_end", 12.0, {"segment": "1-1", "outcome": "fail"}),
        ev("attempt_start", 13.0, {"segment": "1-1", "retry": true}),
        ev("experience_pause", 14.0), ev("experience_resume", 24.0),
        ev("attempt_end", 30.0, {"segment": "1-1", "outcome": "success"}),
        ev("attempt_start", 40.0, {"segment": "1-1", "retry": true}),
        ev("attempt_end", 50.0, {"segment": "1-1", "outcome": "success"}),
        ev("attempt_start", 55.0, {"segment": "1-2"}),
        ev("attempt_end", 60.0, {"segment": "1-2", "outcome": "fail"}),
        ev("session_end", 70.0),
    ], {"1-1": 32.0})
    var a: Dictionary = report.segments["1-1"]
    t.equal([4, 2, 2, 0], [a.attempts, a.successes, a.fails, a.abandons], "attempt outcomes")
    t.equal([2, 1], [a.retries, a.replays], "retries before the clear, replays after it")
    t.equal([1, 1, 1], [a.deaths, a.hints, a.fails_before_first_hint], "deaths and hints")
    t.equal([2, 0], [a.max_fail_streak, a.fail_streak], "fail streaks")
    t.equal(26.0, a.active_s, "active seconds inside attempts, pause excluded")
    t.equal(3, a.attempts_to_first_success, "attempts to first success")
    t.equal(16.0, a.time_to_first_success_s, "active seconds to first success")
    t.equal(0.5, a.par_ratio, "pace against the par time")
    var b: Dictionary = report.segments["1-2"]
    t.equal([1, 1, -1, -1.0], [b.fails, b.fail_streak, b.attempts_to_first_success, b.par_ratio], "uncleared segment")
    t.equal({"state": "after_fail", "segment": "1-2", "since_last_s": 10.0}, report.quit, "quit right after a fail")
    t.equal([], report.problems, "clean stream")


func test_quit_mid_attempt_without_session_end(t) -> void:
    var report := PxMetrics.session([
        ev("session_start", 0.0),
        ev("attempt_start", 2.0, {"segment": "boss"}),
        ev("death", 3.0, {"segment": "boss"}),
    ])
    t.check(not report.ended, "no session_end: crash or kill")
    t.equal("mid_attempt", report.quit.state, "quit inside an attempt")
    t.equal(1, report.segments["boss"].abandons, "the open attempt counts as abandoned")
    t.equal(3.0, report.session_s, "the last event ends the session")
    var later := PxMetrics.session([
        ev("session_start", 0.0),
        ev("attempt_start", 1.0, {"segment": "a"}),
        ev("attempt_end", 2.0, {"segment": "a", "outcome": "success"}),
        ev("session_end", 500.0),
    ])
    t.equal("elsewhere", later.quit.state, "a quit long after the last attempt")


func test_problems_are_reported(t) -> void:
    var report := PxMetrics.session([
        ev("session_start", 0.0),
        ev("attempt_end", 1.0, {"segment": "a", "outcome": "fail"}),
        ev("attempt_start", 2.0, {"segment": "a"}),
        ev("attempt_end", 1.5, {"segment": "a", "outcome": "win"}),
        ev("attempt_start", 3.0, {"segment": "a"}),
        ev("attempt_start", 4.0, {"segment": "a", "retry": true}),
    ])
    t.equal(3, report.problems.size(), "three data problems: %s" % [report.problems])
    t.equal(3, report.segments["a"].abandons, "unknown outcome, restart without end, open at the end")


func test_death_clusters(t) -> void:
    var events := [
        ev("death", 1.0, {"segment": "A", "x": 10.0, "y": 10.0}),
        ev("death", 2.0, {"segment": "A", "x": 20.0, "y": 30.0}),
        ev("death", 3.0, {"segment": "A", "x": 60.0, "y": 60.0}),
        ev("death", 4.0, {"segment": "A", "x": 70.0, "y": 10.0}),
        ev("death", 5.0, {"segment": "B", "x": -10.0, "y": -10.0}),
        ev("death", 6.0, {"segment": "B", "x": -20.0, "y": -5.0}),
        ev("death", 7.0, {"segment": "B", "x": -1.0, "y": -60.0}),
        ev("death", 8.0, {"segment": "B"}),
    ]
    var clusters := PxMetrics.death_clusters(events, 64.0, 3)
    t.equal(2, clusters.size(), "two cells reach three deaths")
    t.equal(["A", Vector2i(0, 0), 3, 0.75], [clusters[0].segment, clusters[0].cell, clusters[0].deaths, clusters[0].share], "first cluster")
    t.check(clusters[0].center.is_equal_approx(Vector2(30.0, 100.0 / 3.0)), "center is the mean death position")
    t.equal(["B", Vector2i(-1, -1), 1.0], [clusters[1].segment, clusters[1].cell, clusters[1].share], "negative positions floor down")
    var ground := PxMetrics.death_clusters([
        ev("death", 1.0, {"x": 1.0, "y": 50.0, "z": 2.0}), ev("death", 2.0, {"x": 3.0, "y": 0.0, "z": 4.0}),
    ], 10.0, 2, ["x", "z"])
    t.equal(Vector2i(0, 0), ground[0].cell, "3D deaths cluster on the x/z ground plane")


func test_survey_summary(t) -> void:
    var items := PxMetrics.survey([
        ev("experience_survey_shown", 1.0, {"item": "fair"}),
        ev("experience_survey_answer", 2.0, {"item": "fair", "value": 2}),
        ev("experience_survey_shown", 3.0, {"item": "fair"}),
        ev("experience_survey_answer", 4.0, {"item": "fair", "value": 4.0}),
        ev("experience_survey_shown", 5.0, {"item": "fair"}), ev("experience_survey_skipped", 6.0, {"item": "fair"}),
        ev("experience_survey_shown", 7.0, {"item": "fun"}),
        ev("experience_survey_answer", 8.0, {"item": "fun", "value": 5}),
    ])
    var fair: Dictionary = items["fair"]
    t.equal([3, 2, 1], [fair.shown, fair.answered, fair.skipped], "counts")
    t.check(is_equal_approx(fair.response_rate, 2.0 / 3.0), "response rate")
    t.equal(3.0, fair.median, "median of 2 and 4")
    t.equal({2: 1, 4: 1}, fair.counts, "answers per value; JSON floats become ints")
    t.equal(5.0, items["fun"].median, "one answer")
""",
    "tests/test_micro_survey.gd": """\
extends RefCounted

const ITEM := {"id": "fair", "text": "How fair did that feel?", "low": "Unfair", "high": "Fair"}


func make(t, log: Array) -> MicroSurvey:
    var survey := MicroSurvey.new()
    survey.arm_delay_s = 0.1
    survey.min_gap_s = 0.0
    survey.observed.connect(func(event: String, fields: Dictionary) -> void: log.append([event, fields]))
    t.scratch.add_child(survey)
    return survey


func press(t, action: String) -> void:
    for pressed in [true, false]:
        var event := InputEventAction.new()
        event.action = action
        event.pressed = pressed
        t.tree.root.push_input(event)
    await t.process_frames(1)


func test_arms_late_focuses_skip_and_records_an_answer(t) -> void:
    var log := []
    var survey := make(t, log)
    t.check(not survey.visible, "hidden until asked")
    t.check(survey.ask(ITEM, {"segment": "1-3"}), "asks at a break")
    t.equal(["experience_survey_shown", {"segment": "1-3", "item": "fair"}], log[0], "shown event carries the context")
    var four: Button = survey.find_child("Value4", true, false)
    var skip: Button = survey.find_child("Skip", true, false)
    t.check(four.disabled and skip.disabled, "disabled while arming")
    four.grab_focus()
    await press(t, "ui_accept")
    t.equal(1, log.size(), "a mashed confirm during arming answers nothing")
    await t.seconds(0.2)
    t.check(not four.disabled and skip.has_focus(), "armed, with Skip focused")
    var closed := []
    survey.closed.connect(func(id: String, value: int) -> void: closed.append([id, value]))
    four.grab_focus()
    await press(t, "ui_accept")
    t.equal("experience_survey_answer", log[1][0], "answer event")
    t.equal([4, 5, "fair", "1-3"], [log[1][1].value, log[1][1].scale, log[1][1].item, log[1][1].segment], "answer fields")
    t.check(log[1][1].latency_s >= 0.1, "latency includes the arming delay")
    t.equal([["fair", 4]], closed, "closed with the value")
    t.check(not survey.visible, "hidden after answering")


func test_gap_cap_sampling_and_opt_out(t) -> void:
    var log := []
    var survey := make(t, log)
    survey.max_per_session = 2
    for i in 2:
        t.check(survey.ask(ITEM), "ask %d" % i)
        await t.seconds(0.15)
        await press(t, "ui_cancel")
    t.equal(["experience_survey_shown", "experience_survey_skipped", "experience_survey_shown", "experience_survey_skipped"],
            log.map(func(e: Array) -> String: return e[0]), "back skips")
    t.check(not survey.ask(ITEM), "the session cap stops a third prompt")
    var gapped := make(t, [])
    gapped.min_gap_s = 100.0
    t.check(gapped.ask(ITEM), "first prompt")
    gapped.hide()
    t.check(not gapped.ask(ITEM), "the gap stops the next one")
    var never := make(t, log)
    never.sample_rate = 0.0
    t.check(not never.ask(ITEM) and log.size() == 4, "sampled out: nothing shown or logged")
    var stop_log := []
    var stopper := make(t, stop_log)
    stopper.ask(ITEM)
    await t.seconds(0.15)
    (stopper.find_child("Stop", true, false) as Button).grab_focus()
    await press(t, "ui_accept")
    t.check(stopper.opted_out and stop_log[-1][0] == "experience_survey_opt_out", "opt-out is recorded")
    t.check(not stopper.can_ask(), "and respected")


func test_works_while_paused(t) -> void:
    var log := []
    var survey := make(t, log)
    t.tree.paused = true
    survey.ask(ITEM)
    await t.seconds(0.2)
    var two: Button = survey.find_child("Value2", true, false)
    two.grab_focus()
    await press(t, "ui_accept")
    t.tree.paused = false
    t.equal(["experience_survey_answer", 2], [log[-1][0], log[-1][1].value], "answered during a pause")
""",
    "tests/test_idle_watch.gd": """\
extends RefCounted


func make(t, log: Array) -> IdleWatch:
    var watch := IdleWatch.new()
    watch.idle_after_s = 0.2
    watch.observed.connect(func(event: String, _fields: Dictionary) -> void: log.append(event))
    t.scratch.add_child(watch)
    return watch


func key(pressed: bool) -> void:
    var event := InputEventKey.new()
    event.keycode = KEY_SPACE
    event.physical_keycode = KEY_SPACE
    event.pressed = pressed
    Input.parse_input_event(event)


func stick(value: float) -> void:
    var event := InputEventJoypadMotion.new()
    event.axis = JOY_AXIS_LEFT_X
    event.axis_value = value
    Input.parse_input_event(event)


func test_idle_after_quiet_ends_on_input_and_held_keys_count(t) -> void:
    var log := []
    var watch := make(t, log)
    await t.seconds(0.35)
    t.equal(["experience_idle_start"], log, "idle after the quiet time")
    t.check(watch.idle, "idle flag")
    key(true)
    await t.process_frames(2)
    t.equal(["experience_idle_start", "experience_idle_end"], log, "the next input ends it")
    await t.seconds(0.35)
    t.equal(2, log.size(), "a held key is play, not idle")
    key(false)
    await t.seconds(0.35)
    t.equal("experience_idle_start", log[-1], "idle again after release")


func test_stick_drift_is_not_input_but_a_held_stick_is(t) -> void:
    var log := []
    make(t, log)
    for i in 8:
        stick(0.05)
        await t.seconds(0.05)
    t.equal(["experience_idle_start"], log, "drift below the deadzone does not count")
    stick(0.9)
    await t.seconds(0.35)
    t.equal(["experience_idle_start", "experience_idle_end"], log, "a held stick keeps the player active")
    stick(0.0)
    await t.seconds(0.35)
    t.equal("experience_idle_start", log[-1], "released stick goes idle")


func test_pause_and_cutscenes_are_not_idle(t) -> void:
    var log := []
    var watch := make(t, log)
    t.tree.paused = true
    await t.seconds(0.35)
    t.tree.paused = false
    t.equal([], log, "no idle while the tree is paused")
    watch.suspended = true
    await t.seconds(0.35)
    t.equal([], log, "no idle while suspended")
    watch.suspended = false
    await t.seconds(0.35)
    t.equal(["experience_idle_start"], log, "counts again afterwards")
""",
    "tests/test_px_patterns.gd": """\
extends RefCounted


func names(events: Array) -> Array:
    return events.map(func(e: Dictionary) -> String: return e.event)


func test_results_screen_asks_once_then_focuses_continue(t) -> void:
    var first: int = Px.events.size()
    var screen: Control = load("res://results_screen.gd").new()
    var survey := MicroSurvey.new()
    survey.name = "MicroSurvey"
    survey.arm_delay_s = 0.1
    screen.add_child(survey)
    var proceed := Button.new()
    proceed.name = "Continue"
    screen.add_child(proceed)
    t.scratch.add_child(screen)
    screen.show_results("1-3", "success")
    await t.seconds(0.2)
    t.check(not proceed.has_focus(), "Continue waits for the question")
    (survey.find_child("Value5", true, false) as Button).grab_focus()
    for pressed in [true, false]:
        var event := InputEventAction.new()
        event.action = "ui_accept"
        event.pressed = pressed
        t.tree.root.push_input(event)
    await t.process_frames(2)
    t.check(proceed.has_focus(), "Continue focused after the answer")
    var logged: Array = Px.events.slice(first)
    t.equal(["experience_survey_shown", "experience_survey_answer"], names(logged), "logged through Px")
    t.equal(["1-3", "success", 5], [logged[1].segment, logged[1].outcome, logged[1].value], "context and value")
    screen.show_results("1-4", "fail")
    await t.process_frames(1)
    t.check(proceed.has_focus() and Px.events.size() == first + 2, "inside the gap: no second question")


func test_pause_is_logged_once_and_idle_reaches_the_log(t) -> void:
    var first: int = Px.events.size()
    var game: Node = load("res://game.gd").new()
    var watch := IdleWatch.new()
    watch.name = "IdleWatch"
    watch.idle_after_s = 0.2
    game.add_child(watch)
    t.scratch.add_child(game)
    game.set_paused(true)
    game.set_paused(true)
    await t.seconds(0.3)
    game.set_paused(false)
    await t.seconds(0.35)
    var logged: Array = Px.events.slice(first)
    t.equal(["experience_pause", "experience_resume", "experience_idle_start"], names(logged),
            "one pause, then idle once unpaused")
    var report := PxMetrics.session(logged)
    t.check(report.paused_s > 0.25 and report.paused_s < 0.6, "paused seconds from the log: %s" % report.paused_s)
""",
    "tests/test_px_telemetry.gd": """\
extends RefCounted


func lines(path: String) -> Array:
    var parsed := []
    for text in FileAccess.get_file_as_string(path).split("\\n", false):
        parsed.append(JSON.parse_string(text))
    return parsed


func line(event: String, t_ms: int, level: Variant, data := {}, v := 1) -> Dictionary:
    return {"v": v, "event": event, "seq": 0, "session": "s1", "t_ms": t_ms, "level": level, "data": data}


func names(records: Array) -> Array:
    return records.map(func(e: Dictionary) -> String: return e.event)


func near(actual: Array, expected: Array) -> bool:
    if actual.size() != expected.size():
        return false
    for i in expected.size():
        if not is_equal_approx(float(actual[i]), float(expected[i])):
            return false
    return true


func test_schema_example_session(t) -> void:
    var problems := []
    var records := PxMetrics.from_telemetry(lines("res://tests/schema_example.jsonl"), problems)
    t.equal(["session_start", "attempt_start", "death", "attempt_end", "session_end"], names(records), "level lines become attempts")
    t.equal([], problems, "every line is schema v1")
    var death: Dictionary = records[2]
    t.equal(["forest_1", 412.3, -96.0, "enemy:slime"], [death.segment, death.x, death.y, death.cause], "level is the segment, pos is x and y")
    t.check(not death.has("pos") and not death.has("data"), "flat record")
    t.equal(["1.2.0", "success"], [records[0].build, records[3].outcome], "build from the envelope, complete is success")
    var report := PxMetrics.session(records)
    var s: Dictionary = report.segments["forest_1"]
    t.equal([1, 1, 0, 1], [s.attempts, s.successes, s.fails, s.deaths], "one attempt, cleared after a death that respawned")
    t.check(near([report.session_s, s.active_s], [41.2, 38.018]), "seconds from t_ms: %s" % [[report.session_s, s.active_s]])
    t.equal(["after_success", "forest_1", []], [report.quit.state, report.quit.segment, report.problems], "quit after the clear")


func test_restart_hesitation_pause_and_survey_from_a_file(t) -> void:
    var report: Dictionary = load("res://px_report.gd").from_file("res://tests/telemetry_session.jsonl", {"forest_1": 94.0})
    t.equal([], report.problems, "a clean v1 file")
    var totals := [report.session_s, report.paused_s, report.idle_s, report.active_s, report.idle_ratio]
    t.check(near(totals, [75.0, 15.0, 6.0, 54.0, 0.1]), "session, paused, idle, active, idle ratio: %s" % [totals])
    var s: Dictionary = report.segments["forest_1"]
    t.equal([3, 1, 1, 1, 2, 1], [s.attempts, s.successes, s.fails, s.abandons, s.deaths, s.hints], "restart is abandon, fail is fail")
    t.equal([2, 0, 1, 0], [s.retries, s.replays, s.max_fail_streak, s.fail_streak], "after a restart and with data.retry: chosen")
    t.equal([3, 1], [s.attempts_to_first_success, s.fails_before_first_hint], "first clear, hint after one fail")
    var paces := [s.active_s, s.time_to_first_success_s, s.par_ratio]
    t.check(near(paces, [47.0, 47.0, 0.5]), "hesitation and pause left out of attempt time: %s" % [paces])
    t.equal(["after_success", "forest_1"], [report.quit.state, report.quit.segment], "quit after the clear")


func test_records_feed_clusters_and_survey(t) -> void:
    var records := PxMetrics.from_telemetry(lines("res://tests/telemetry_session.jsonl"))
    t.equal(["experience_idle_start", "experience_idle_end"], names(records.slice(3, 5)), "a hesitation becomes an idle pair")
    t.check(near([records[3].t, records[3].after_s], [15.31, 6.0]), "at the hesitation line, backdated by idle_ms")
    t.equal([1, 1], [names(records).count("experience_pause"), names(records).count("experience_resume")],
            "the pause menu and the app background inside it are one pause")
    var clusters := PxMetrics.death_clusters(records, 64.0, 2)
    t.equal(1, clusters.size(), "both deaths in one cell")
    t.equal(["forest_1", Vector2i(6, -2), 2], [clusters[0].segment, clusters[0].cell, clusters[0].deaths], "the cluster")
    var fair: Dictionary = PxMetrics.survey(records)["fair"]
    t.equal([1, 1, 4.0, "forest_1"], [fair.shown, fair.answered, fair.median, records[-2].segment],
            "survey lines read under their telemetry names, segment from their context")


func test_skips_unknown_lines_and_keeps_hesitation_beside_idle_watch(t) -> void:
    var problems := []
    var records := PxMetrics.from_telemetry([
        line("session_start", 0, null),
        null,
        line("level_start", 10, "a", {"attempt": 1}),
        line("death", 20, "a", {"cause": "fall", "pos": [1.0, 2.0]}, 2),
        line("experience_idle_start", 30000, "a", {"after_s": 30.0}),
        line("experience_idle_end", 31000, "a"),
        line("hesitation", 31000, "a", {"idle_ms": 31000}),
        line("level_end", 32000, "a", {"result": "won"}),
    ], problems)
    t.equal(2, problems.size(), "a torn line and a v2 line are skipped and reported: %s" % [problems])
    t.equal(["session_start", "attempt_start", "experience_idle_start", "experience_idle_end", "hesitation", "attempt_end"],
            names(records), "with IdleWatch lines, hesitation stays a plain record")
    var report := PxMetrics.session(records)
    t.check(is_equal_approx(report.idle_s, 31.0), "the same silence counted once: %s" % report.idle_s)
    t.equal([1, 1], [report.problems.size(), report.segments["a"].abandons], "an unknown result is reported, counted as abandon")
""",
}
TEST_COUNT = 19


def schema_example():
    """The example session in godot-telemetry's event schema: the contract from_telemetry reads."""
    section = SCHEMA.read_text(encoding="utf-8").split("## Example session", 1)[1]
    return re.search(r"```json\n(.*?)```", section, re.S).group(1)


# The schema's example session, longer: a hesitation, a restart, a fail, a chosen retry, a hint, a
# pause menu held through an app background and a survey answer. (event, t_ms, level, data)
SESSION = [
    ("level_start", 3, "forest_1", {"attempt": 1}),
    ("death", 7310, "forest_1", {"cause": "enemy:slime", "attempt": 1, "level_ms": 7300, "since_checkpoint_ms": 7300,
                                 "checkpoint": None, "pos": [412.3, -96.0]}),
    ("hesitation", 15310, "forest_1", {"idle_ms": 6000, "level_ms": 9300, "checkpoint": None}),
    ("level_end", 20003, "forest_1", {"result": "restart", "attempt": 1, "level_ms": 20000, "real_ms": 20000, "deaths": 1}),
    ("level_start", 20003, "forest_1", {"attempt": 2}),
    ("death", 30003, "forest_1", {"cause": "enemy:slime", "attempt": 2, "level_ms": 10000, "since_checkpoint_ms": 10000,
                                  "checkpoint": None, "pos": [430.0, -90.5]}),
    ("level_end", 30003, "forest_1", {"result": "fail", "attempt": 2, "level_ms": 10000, "real_ms": 10000, "deaths": 1}),
    ("level_start", 32003, "forest_1", {"attempt": 3, "retry": True}),
    ("experience_hint", 34003, "forest_1", {"kind": "arrow"}),
    ("experience_pause", 40003, "forest_1", {}),
    ("app_background", 42003, "forest_1", {}),
    ("app_foreground", 52003, "forest_1", {"background_ms": 10000}),
    ("experience_resume", 55003, "forest_1", {}),
    ("level_end", 70003, "forest_1", {"result": "complete", "attempt": 3, "level_ms": 23000, "real_ms": 38000, "deaths": 0}),
    ("experience_survey_shown", 70010, None, {"segment": "forest_1", "outcome": "complete", "item": "fair"}),
    ("experience_survey_answer", 72010, None, {"segment": "forest_1", "outcome": "complete", "value": 4, "scale": 5,
                                               "latency_s": 2.0, "item": "fair"}),
    ("session_end", 75000, None, {"reason": "quit", "events": 18, "dropped": 0, "errors": 0}),
]


def telemetry_files():
    """Fixture files for the adapter tests, written as godot-telemetry writes them."""
    first = json.loads(schema_example().splitlines()[0])      # session_start: the envelope template
    lines = [first]
    for event, t_ms, level, data in SESSION:
        paused = min(max(t_ms - 40003, 0), 15000)            # game time stops in the pause menu
        line = dict(first, event=event, seq=len(lines), t_ms=t_ms, game_ms=max(t_ms - 10, 0) - paused,
                    level=level, data=data)
        line["ts"] = "2026-12-19T13:%02d:%02dZ" % divmod(33 * 60 + 24 + t_ms // 1000, 60)
        lines.append(line)
    session = "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines)
    return {"tests/schema_example.jsonl": schema_example(), "tests/telemetry_session.jsonl": session}

PROJECT = """\
config_version=5
[application]
config/name="PX examples"
[autoload]
Px="*res://px_log.gd"
[rendering]
renderer/rendering_method="gl_compatibility"
"""

# Breaking the published code on purpose must fail the test that covers it: (file, old, new, filter).
MUTATIONS = [
    ("px/px_metrics.gd", "if s.successes > 0:", "if s.successes > 1:", "test_px_metrics"),
    ("px/px_metrics.gd", 't - float(e.get("after_s", 0.0))', "t", "test_px_metrics"),
    ("px/px_metrics.gd", "Vector2i((where / cell_size).floor())", "Vector2i(where / cell_size)", "test_px_metrics"),
    ("px/px_metrics.gd", "s.shown += 1", "s.shown += 2", "test_px_metrics"),
    ("px/micro_survey.gd", "\t_set_armed(false)\n\tshow()", "\t_set_armed(true)\n\tshow()", "test_micro_survey"),
    ("px/micro_survey.gd", "process_mode = Node.PROCESS_MODE_ALWAYS", "process_mode = Node.PROCESS_MODE_INHERIT",
     "test_micro_survey"),
    ("px/idle_watch.gd", "Input.is_anything_pressed() or ", "", "test_idle_watch"),
    ("px/idle_watch.gd", "if absf(event.axis_value) < stick_deadzone:", "if false:", "test_idle_watch"),
    ("level.gd", '"retry": chosen_retry', '"retry": true', "test_px_level"),
    ("results_screen.gd", "        await survey.closed\n", "        pass\n", "test_px_patterns"),
    ("game.gd", "    if paused == get_tree().paused:\n        return\n", "", "test_px_patterns"),
    ("px_log.gd", "/ 1_000_000.0", "/ 1_000.0", "test_px_patterns"),
    ("px/px_metrics.gd", '"restart": "abandon"', '"restart": "fail"', "test_px_telemetry"),
    ("px/px_metrics.gd", "if was_paused != holds.is_empty():", "if false:", "test_px_telemetry"),
    ("px/px_metrics.gd", "elif line.v != TELEMETRY_VERSION:", "elif false:", "test_px_telemetry"),
    ("px/px_metrics.gd", 'record["segment"] = line.level', "pass", "test_px_telemetry"),
    ("px/px_metrics.gd", "if not idle_watch:", "if true:", "test_px_telemetry"),
]


def project_files():
    files = {"project.godot": PROJECT, "tests/test_runner.gd": RUNNER.read_text(encoding="utf-8")}
    for target, name in ASSETS.items():
        files[target] = (SKILL / "assets" / name).read_text(encoding="utf-8")
    for target, (heading, index) in PATTERNS.items():
        files[target] = block(SKILL / "SKILL.md", heading, index)
    files.update(TESTS)
    files.update(telemetry_files())
    return files


def run_tests(files, *args):
    with tempfile.TemporaryDirectory() as directory:
        for name, content in files.items():
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run([ENGINE, "--headless", "--path", directory, "--import"], capture_output=True, timeout=180)
        done = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://tests/test_runner.gd",
                               "--", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=300)
        return done.returncode, done.stdout + done.stderr


def string_literals(text):
    return set(re.findall(r'"([a-z_]+)"', text))


class SharedNamesTests(unittest.TestCase):
    """No engine needed: the names in references/signals.md are the names the code uses."""

    def table_column(self, heading):
        section = (SKILL / "references/signals.md").read_text(encoding="utf-8").split(heading, 1)[1].split("\n## ", 1)[0]
        return [re.findall(r"`([^`]+)`", row.split("|")[1]) for row in section.splitlines()
                if row.startswith("| `")]

    def test_every_event_is_used_by_both_languages(self):
        events = [names[0] for names in self.table_column("## Events")]
        self.assertGreaterEqual(len(events), 14)
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        gdscript = "".join((SKILL / "assets" / name).read_text(encoding="utf-8") for name in ASSETS.values()) + skill
        csharp = "".join((SKILL / "assets" / name).read_text(encoding="utf-8")
                         for name in ("PxMetrics.cs", "MicroSurvey.cs", "IdleWatch.cs"))
        csharp += (SKILL / "references/csharp.md").read_text(encoding="utf-8")
        for event in events:
            with self.subTest(event=event):
                self.assertIn(event, string_literals(gdscript))
                self.assertIn(event, string_literals(csharp))

    def test_owned_events_use_the_telemetry_prefix(self):
        schema = SCHEMA.read_text(encoding="utf-8")
        for event in (names[0] for names in self.table_column("## Events")):
            with self.subTest(event=event):
                if event in ("attempt_start", "attempt_end"):   # records made from level_start/level_end
                    continue
                self.assertTrue(f"| `{event}` |" in schema or event.startswith("experience_"), event)

    def test_adapter_reads_what_the_telemetry_schema_defines(self):
        schema = SCHEMA.read_text(encoding="utf-8")
        read = [name for names in self.table_column("## Reading godot-telemetry logs") for name in names[:2]
                if not name.startswith("experience_") and name not in ("attempt_start", "attempt_end")]
        self.assertGreaterEqual(len(set(read)), 7)
        adapters = [string_literals((SKILL / "assets" / name).read_text(encoding="utf-8"))
                    for name in ("px_metrics.gd", "PxMetrics.cs")]
        for name in set(read) | {"complete", "fail", "quit", "restart"}:
            with self.subTest(name=name):
                self.assertIn(f"| `{name}` |", schema)           # a core event or a level_end result
                for literals in adapters:
                    self.assertIn(name, literals)

    def test_every_result_key_exists_in_both_languages(self):
        gdscript = (SKILL / "assets/px_metrics.gd").read_text(encoding="utf-8")
        csharp = (SKILL / "assets/PxMetrics.cs").read_text(encoding="utf-8")
        for heading in ("## Session results", "## Segment results"):
            section = (SKILL / "references/signals.md").read_text(encoding="utf-8").split(heading, 1)[1]
            section = section.split("\n## ", 1)[0]
            for row in section.splitlines():
                if not row.startswith("| `"):
                    continue
                cells = row.split("|")
                for key, member in zip(re.findall(r"`([^`]+)`", cells[1]), re.findall(r"`([^`]+)`", cells[2])):
                    with self.subTest(key=key):
                        self.assertIn(f'"{key}"', gdscript)
                        self.assertRegex(csharp, rf"\b{member}\b")

    def test_csharp_mirrors_every_pattern_heading_and_asset(self):
        csharp = (SKILL / "references/csharp.md").read_text(encoding="utf-8")
        headings = re.findall(r"^### (\d+\. .+)$", (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(5, len(headings))
        for heading in headings:
            self.assertIn(f"\n## {heading}\n", csharp)
        for name in ("PxMetrics.cs", "MicroSurvey.cs", "IdleWatch.cs"):
            self.assertTrue((SKILL / "assets" / name).is_file(), name)


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the GDScript examples")
class PlayerExperienceGdscriptTests(unittest.TestCase):
    def test_published_code_passes(self):
        code, log = run_tests(project_files())
        self.assertEqual(code, 0, log)
        self.assertIn(f"Results: {TEST_COUNT} passed, 0 failed", log)
        self.assertIn("PASS test_px_level::test_two_fails_then_a_clear", log)
        self.assertNotRegex(log, r"SCRIPT ERROR|Parse Error")

    def test_each_example_fails_when_broken(self):
        for target, old, new, filter_ in MUTATIONS:
            with self.subTest(target=target, old=old):
                files = project_files()
                self.assertIn(old, files[target])
                files[target] = files[target].replace(old, new, 1)
                code, log = run_tests(files, "--filter", filter_)
                self.assertEqual(code, 1, log)
                self.assertRegex(log, rf"FAIL {filter_}::")
                self.assertNotIn("Parse Error", log)    # broken behaviour, not broken syntax


if __name__ == "__main__":
    unittest.main()
