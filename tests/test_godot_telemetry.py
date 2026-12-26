"""godot-telemetry: the GDScript autoload, the SKILL.md patterns, and logs read by the analyzer."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/godot/godot-telemetry"
AUTOLOAD = SKILL / "assets/telemetry.gd"
ANALYZER = SKILL / "scripts/analyze_telemetry.py"
RUNNER = ROOT / "skills/godot/godot-dev-cycle/assets/test_runner.gd"
ENGINE = os.environ.get("GODOT_BIN") or shutil.which("godot") or shutil.which("godot4")


def gdscript(heading, index=0):
    section = (SKILL / "SKILL.md").read_text(encoding="utf-8").split(heading, 1)[1]
    return re.findall(r"```gdscript\n(.*?)```", section, re.S)[index]


def project_godot(settings="require_consent.editor=false\nperf_window_s=0.5\nhesitation_s=0.2\n", main=""):
    return ('config_version=5\n[application]\nconfig/name="Telemetry tests"\nconfig/version="0.9.0+test"\n'
            + (f'run/main_scene="{main}"\n' if main else "")
            + '[autoload]\nTelemetry="*res://telemetry.gd"\n'
            + '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'
            + "[telemetry]\n" + settings)


# Behaviour of the autoload itself, run by godot-dev-cycle's runner next to the published test.
INTERNALS = r'''extends RefCounted

const TelemetryScript := preload("res://telemetry.gd")


func read_events() -> Array:
	Telemetry.flush()
	var events := []
	for line in FileAccess.get_file_as_string(Telemetry.file_path).split("\n", false):
		events.append(JSON.parse_string(line))
	return events


func last(name: String) -> Dictionary:
	var found := {}
	for event in read_events():
		if event.event == name:
			found = event
	return found


func jsonl_files() -> Array:
	return Array(DirAccess.get_files_at(Telemetry.directory)).filter(func(f: String) -> bool: return f.ends_with(".jsonl"))


func restart(settings := {}) -> Dictionary:
	Telemetry.end_session("test")
	var old := {}
	for key in settings:
		old[key] = Telemetry.get(key)
		Telemetry.set(key, settings[key])
	Telemetry.start_session()
	return old


func restore(old: Dictionary) -> void:
	restart(old)


func test_session_start_and_envelope(t) -> void:
	t.check(Telemetry.is_recording(), "require_consent.editor=false lets editor runs record")
	var start: Dictionary = read_events()[0]
	t.equal("session_start", start.event, "first line")
	t.equal(["v", "event", "seq", "session", "run", "build", "ts", "t_ms", "game_ms", "level", "data"], start.keys(), "envelope keys in order")
	t.equal(1, int(start.v), "schema version")
	t.equal(0, int(start.seq), "seq starts at 0")
	t.equal(Telemetry.session_id, start.session, "session id")
	t.check(Telemetry.session_id.is_valid_hex_number() and Telemetry.session_id.length() == 32, "32 hex characters")
	t.equal("0.9.0+test", start.build, "build from application/config/version")
	t.equal("telemetry.gd/1", start.data.writer, "writer")
	t.check(start.ts.ends_with("Z") and start.ts.length() == 20, "UTC timestamp")
	t.check(Telemetry.file_path.ends_with("_%s.jsonl" % Telemetry.session_id.left(8)), "file named after the session")


func test_values_become_json(t) -> void:
	Telemetry.track("custom_values", {"vec": Vector2(1.5, 2), "cell": Vector3i(1, 2, 3), "nan": NAN, "inf": INF,
		"name": &"slime", "packed": PackedInt32Array([1, 2]), "nested": {"v": Vector2(0, 1)}, "text": "é\"\n"})
	var data: Dictionary = last("custom_values").data
	t.equal([1.5, 2.0], data.vec, "Vector2 as an array")
	t.equal([1.0, 2.0, 3.0], data.cell, "Vector3i as an array")
	t.equal(null, data.nan, "NaN as null")
	t.equal(null, data.inf, "INF as null, not 1e99999")
	t.equal("slime", data.name, "StringName as a string")
	t.equal([1.0, 2.0], data.packed, "packed array as an array")
	t.equal([0.0, 1.0], data.nested.v, "nested values converted")
	t.equal("é\"\n", data.text, "text round-trips")


func test_detail_level_filters_events(t) -> void:
	var before := int(last("economy").get("seq", -1))
	Telemetry.detail = TelemetryScript.Detail.CORE
	t.check(not Telemetry.track("economy_probe"), "standard event refused at core detail")
	Telemetry.economy("coins", 1, 1, "probe")
	t.check(Telemetry.track("core_probe", {}, TelemetryScript.Detail.CORE), "core event recorded")
	Telemetry.detail = TelemetryScript.Detail.STANDARD
	t.equal(before, int(last("economy").get("seq", -1)), "no economy line at core detail")
	t.check(not Telemetry.track("verbose_probe", {}, TelemetryScript.Detail.VERBOSE), "verbose refused at standard")


func test_sampled_out_sessions_record_nothing(t) -> void:
	var files := jsonl_files().size()
	var old := restart({"sample_rate": 0.0})
	t.check(not Telemetry.is_recording(), "rate 0 keeps no session")
	t.check(not Telemetry.track("probe", {}, TelemetryScript.Detail.CORE), "track refuses")
	t.equal(files, jsonl_files().size(), "no new file")
	restore(old)
	t.check(Telemetry.is_recording(), "recording again")


func test_consent_toggle_opts_out_and_back_in(t) -> void:
	var toggle: CheckButton = load("res://consent_toggle.gd").new()
	t.scratch.add_child(toggle)
	t.check(not toggle.button_pressed, "unknown consent shows unticked")
	toggle.button_pressed = false
	toggle.button_pressed = true
	t.equal("granted", Telemetry.consent_state(), "ticking grants")
	toggle.button_pressed = false
	t.equal("denied", Telemetry.consent_state(), "unticking denies")
	t.check(not Telemetry.is_recording(), "opting out stops at once")
	t.equal(0, jsonl_files().size(), "opting out deletes the logs")
	Telemetry.start_session()
	t.check(not Telemetry.is_recording(), "a refusal wins over require_consent=false")
	var config := ConfigFile.new()
	config.load(Telemetry.directory.path_join("consent.cfg"))
	t.equal("denied", config.get_value("telemetry", "consent"), "choice is saved")
	toggle.button_pressed = true
	t.check(Telemetry.is_recording(), "opting back in starts a session")
	t.equal("session_start", read_events()[0].event, "fresh file")


func test_levels_count_attempts_restarts_and_quits(t) -> void:
	Telemetry.start_level("lv_a")
	Telemetry.start_level("lv_a")
	Telemetry.start_level("lv_b")
	Telemetry.end_level("complete", {"score": 7, "result": "hacked"})
	var ends := read_events().filter(func(e: Dictionary) -> bool: return e.event == "level_end" and e.level in ["lv_a", "lv_b"])
	t.equal(["restart", "quit", "complete"], ends.map(func(e: Dictionary) -> String: return e.data.result), "results")
	t.equal([1, 2, 1], ends.map(func(e: Dictionary) -> int: return int(e.data.attempt)), "attempts per level")
	t.equal(7, int(ends[2].data.score), "extra field kept")
	t.equal("", Telemetry.level_id, "no level after end_level")
	t.equal("lv_b", ends[2].level, "level_end carries the level it ends")


func test_death_has_checkpoint_context(t) -> void:
	Telemetry.start_level("lv_death")
	Telemetry.death("fall", null)
	Telemetry.death("grid", Vector2i(3, -4))
	await t.seconds(0.1)
	Telemetry.checkpoint("cp_1")
	Telemetry.death("enemy:bat", Vector3(1.04, 2.06, -3.0), {"cause": "overwritten?", "enemy_hp": 3})
	Telemetry.end_level("fail")
	var deaths := read_events().filter(func(e: Dictionary) -> bool: return e.event == "death" and e.level == "lv_death")
	t.equal(null, deaths[0].data.checkpoint, "no checkpoint yet")
	t.check(not deaths[0].data.has("pos"), "no position given")
	t.equal([3.0, -4.0], deaths[1].data.pos, "Vector2i position")
	t.equal("cp_1", deaths[2].data.checkpoint, "last checkpoint")
	t.equal("enemy:bat", deaths[2].data.cause, "game extras never replace core fields")
	t.equal([1.0, 2.1, -3.0], deaths[2].data.pos, "Vector3 rounded to 0.1")
	t.check(int(deaths[2].data.since_checkpoint_ms) < int(deaths[2].data.level_ms), "time since checkpoint")
	t.equal(3, int(last("level_end").data.deaths), "deaths counted in the attempt")


func test_frame_stats_percentiles_histogram_and_hitches(t) -> void:
	var stats = TelemetryScript.FrameStats.new()
	for ms in range(1, 101):
		stats.add(float(ms))
	var window: Dictionary = stats.take()
	t.equal(100, window.frames, "frames")
	t.equal(50.0, window.ft_p50, "p50 nearest rank")
	t.equal(95.0, window.ft_p95, "p95")
	t.equal(99.0, window.ft_p99, "p99")
	t.equal(100.0, window.ft_max, "max")
	t.equal(100.0, window.ft_worst1, "worst 1% of 100 frames is one frame")
	t.equal(51, window.hitches, "frames >= 50 ms")
	t.equal([8, 3, 5, 4, 5, 8, 17, 16, 34, 0, 0, 0], window.hist, "histogram on the fixed edges")
	t.equal(0, stats.count(), "take() resets")


func test_perf_windows_follow_the_level(t) -> void:
	Telemetry.start_level("lv_perf")
	await t.seconds(0.8)
	Telemetry.end_level("complete")
	var perf := read_events().filter(func(e: Dictionary) -> bool: return e.event == "perf" and e.level == "lv_perf")
	t.check(perf.size() >= 2, "a full window and the one closed by end_level")
	for event in perf:
		var hist: Array = event.data.hist
		t.equal(int(event.data.frames), int(hist.reduce(func(a, b): return a + b, 0)), "hist counts every frame")
		t.check(event.data.ft_p50 <= event.data.ft_p95 and event.data.ft_p95 <= event.data.ft_max, "ordered percentiles")


func test_errors_are_scrubbed_deduplicated_and_located(t) -> void:
	for i in 4:
		t.expect_error("save failed")
	for i in 4:
		push_error("save failed in " + OS.get_user_data_dir().path_join("slot1.cfg"))
	await t.process_frames(2)
	var errors := read_events().filter(func(e: Dictionary) -> bool: return e.event == "error")
	t.equal(3, errors.size(), "the same error is logged 3 times at most")
	t.equal("save failed in user://slot1.cfg", errors[0].data.message, "absolute path rewritten")
	t.check(str(errors[0].data.source).begins_with("res://tests/test_telemetry_internals.gd:"), "script location")
	t.equal("error", errors[0].data.kind, "kind")
	Telemetry.end_session("test")
	var end: Dictionary = last("session_end")
	t.equal(4, int(end.data.errors), "every error counted")
	t.equal("test", end.data.reason, "reason")
	Telemetry.start_session()


func test_rotation_keeps_the_newest_files(t) -> void:
	var old := restart({"keep_files": 2})
	await t.seconds(1.1)                        # file names have one-second resolution
	restart()
	var newest := Telemetry.file_path.get_file()
	var files := jsonl_files()
	t.equal(2, files.size(), "older sessions deleted")
	t.check(newest in files, "current file kept")
	restore(old)


func test_size_cap_drops_but_ends_cleanly(t) -> void:
	var old := restart({"max_session_bytes": 1500})
	for i in 40:
		Telemetry.track("spam", {"i": i})
	Telemetry.death("spikes")  # core: the last quarter is kept for it
	Telemetry.end_session("test")
	var events := read_events()
	t.equal("session_end", events[-1].event, "session_end passes the cap")
	t.check(int(events[-1].data.dropped) > 0, "dropped lines counted")
	t.check(events.any(func(e): return e.event == "death"), "a death after the spam is kept")
	restore(old)


func test_hesitation_needs_silence_during_play(t) -> void:
	Telemetry.start_level("lv_think")
	await t.seconds(0.45)
	var press := InputEventKey.new()
	press.keycode = KEY_SPACE
	press.pressed = true
	Input.parse_input_event(press)
	await t.process_frames(2)
	var release := press.duplicate()
	release.pressed = false
	Input.parse_input_event(release)
	Telemetry.expect_input = false              # a cutscene
	await t.seconds(0.45)
	Telemetry.expect_input = true
	Input.action_press("ui_right")              # running down a long corridor
	await t.seconds(0.45)
	Input.action_release("ui_right")
	Telemetry.end_level("complete")
	var pauses := read_events().filter(func(e: Dictionary) -> bool: return e.event == "hesitation" and e.level == "lv_think")
	t.equal(1, pauses.size(), "one hesitation, none during the cutscene or while a key is held")
	t.check(int(pauses[0].data.idle_ms) >= 400, "idle time measured")


func test_mobile_background_is_recorded_and_flushed(t) -> void:
	Telemetry.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
	var on_disk := FileAccess.get_file_as_string(Telemetry.file_path)
	t.check(on_disk.contains("\"event\":\"app_background\""), "written to disk at once")
	await t.seconds(0.1)
	Telemetry.notification(Node.NOTIFICATION_APPLICATION_RESUMED)
	t.check(int(last("app_foreground").data.background_ms) >= 90, "time away")
'''

# A short scripted session as a game would play it, then a real quit.
SCENARIO = r'''extends Node


func _ready() -> void:
	var close := OS.get_cmdline_user_args().has("--close")
	Telemetry.start_run({"mode": "story"})
	Telemetry.start_level("forest_1")
	Telemetry.death("enemy:slime", Vector2(100, 50))
	await get_tree().create_timer(0.3).timeout
	Telemetry.economy("coins", 5, 5, "pickup")
	Telemetry.end_level("complete")
	Telemetry.progress("forest_1_done")
	Telemetry.start_level("forest_2")
	for i in 3:
		Telemetry.death("spikes", Vector2(1400, 130))
	await get_tree().create_timer(0.2).timeout
	if close:
		get_tree().root.propagate_notification(NOTIFICATION_WM_CLOSE_REQUEST)
	get_tree().quit()                       # quits inside forest_2, right after dying
'''


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the GDScript telemetry tests")
class GodotTelemetryTests(unittest.TestCase):
    def write(self, directory, files):
        for name, content in files.items():
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        shutil.copyfile(AUTOLOAD, Path(directory) / "telemetry.gd")

    def godot(self, directory, *args, timeout=120):
        done = subprocess.run([ENGINE, "--headless", "--path", str(directory), *args], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
        return done.returncode, done.stdout + done.stderr

    def analyze(self, folder):
        done = subprocess.run([sys.executable, str(ANALYZER), str(folder), "--json"], capture_output=True,
                              encoding="utf-8", timeout=60)
        return done.returncode, json.loads(done.stdout)

    def test_patterns_and_autoload_behaviour_in_the_runner(self):
        files = {
            "project.godot": project_godot(),
            "level.gd": gdscript("### 1. Instrument a level"),
            "consent_toggle.gd": gdscript("### 2. Consent and opt-out"),
            "tests/test_level_telemetry.gd": gdscript("### 3. A test for the instrumentation"),
            "tests/test_telemetry_internals.gd": INTERNALS,
            "tests/test_runner.gd": RUNNER.read_text(encoding="utf-8"),
        }
        expected = 1 + INTERNALS.count("\nfunc test_")
        with tempfile.TemporaryDirectory() as directory:
            self.write(directory, files)
            self.godot(directory, "--import")
            logs = Path(directory) / "logs"
            code, log = self.godot(directory, "--script", "res://tests/test_runner.gd", "--",
                                   f"--telemetry-dir={logs}", "--timeout", "20")
            self.assertIn(f"Results: {expected} passed, 0 failed", log, log)
            self.assertEqual(code, 0, log)
            self.assertNotRegex(log, r"SCRIPT ERROR|Parse Error", log)
            status, report = self.analyze(logs)
        self.assertIn(status, (0, 1), report)
        self.assertEqual(0, report["malformed"] + report["invalid"] + report["unsupported"], report["findings"])

    def test_a_played_session_reaches_the_analyzer_after_quit_and_close(self):
        files = {"project.godot": project_godot(main="res://main.tscn"), "main.gd": SCENARIO,
                 "main.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://main.gd" id="1"]\n'
                              '[node name="Main" type="Node"]\nscript = ExtResource("1")\n'}
        with tempfile.TemporaryDirectory() as directory:
            self.write(directory, files)
            self.godot(directory, "--import")
            logs = Path(directory) / "logs"
            for extra in ([], ["--close"]):
                code, log = self.godot(directory, "--", f"--telemetry-dir={logs}", *extra, timeout=60)
                self.assertEqual(code, 0, log)
                self.assertRegex(log, r"TELEMETRY session=[0-9a-f]{32} file=.*\.jsonl", log)
                self.assertNotIn("ERROR", log)
            status, report = self.analyze(logs)
            last_lines = [json.loads(p.read_text(encoding="utf-8").splitlines()[-1]) for p in sorted(logs.glob("*.jsonl"))]
        self.assertEqual(0, status, report["findings"])
        self.assertEqual({"quit": 1, "window_closed": 1}, report["sessions"]["end_reasons"])
        self.assertEqual(["forest_2", "forest_2"], [line["level"] for line in last_lines])   # quit mid-level
        self.assertEqual(["forest_1", "forest_2"], [step["level"] for step in report["funnel"]])
        forest_1, forest_2 = report["levels"][:2]
        self.assertEqual((2, 2), (forest_1["sessions_started"], forest_1["sessions_completed"]))
        self.assertEqual((2, 0, 2, 2), (forest_2["sessions_started"], forest_2["sessions_completed"],
                                        forest_2["ended_inside"], forest_2["quits_after_death"]))
        self.assertEqual({"cause": "spikes", "count": 6, "share": 1.0}, forest_2["death_causes"][0])
        self.assertEqual([{"step": "forest_1_done", "sessions": 2}], report["progress"])
        self.assertEqual(10.0, report["economy"]["coins"]["sources"])
        self.assertGreater(report["perf"]["frames"], 0)
        self.assertEqual({"telemetry.gd/1": 2}, report["sessions"]["writers"])

    def test_public_builds_record_nothing_without_consent(self):
        files = {"project.godot": project_godot(settings="perf_window_s=0.5\n", main="res://main.tscn"),
                 "main.gd": SCENARIO,
                 "main.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://main.gd" id="1"]\n'
                              '[node name="Main" type="Node"]\nscript = ExtResource("1")\n'}
        with tempfile.TemporaryDirectory() as directory:
            self.write(directory, files)
            self.godot(directory, "--import")
            logs = Path(directory) / "logs"
            code, log = self.godot(directory, "--", f"--telemetry-dir={logs}", timeout=60)
            self.assertEqual(code, 0, log)
            self.assertNotIn("TELEMETRY", log)
            self.assertEqual([], list(logs.glob("*.jsonl")) if logs.exists() else [])


if __name__ == "__main__":
    unittest.main()
