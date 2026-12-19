"""godot-telemetry: scripts/analyze_telemetry.py on generated session logs (no engine needed)."""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/godot/godot-telemetry"
SCRIPT = SKILL / "scripts/analyze_telemetry.py"
HIST_60 = [0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]       # one bucket per FT_EDGES entry, plus overflow


def load_analyzer():
    spec = importlib.util.spec_from_file_location("analyze_telemetry", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def analyze(*args):
    done = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True,
                          encoding="utf-8", timeout=60)
    return done.returncode, done.stdout + done.stderr


class Session:
    """Builds one session's lines with a valid envelope."""

    def __init__(self, sid, build="1.0.0", rate=1.0, platform="Linux"):
        self.sid = (sid * 32)[:32]
        self.build = build
        self.lines = []
        self.game_ms = 0
        self.level = None
        self.add("session_start", {"writer": "test/1", "platform": platform, "engine": "4.8", "debug": True,
                                   "locale": "en", "sample_rate": rate, "detail": 1})

    def add(self, event, data=None, advance=0):
        self.game_ms += advance
        self.lines.append({"v": 1, "event": event, "seq": len(self.lines), "session": self.sid, "run": None,
                           "build": self.build, "ts": "2026-12-19T10:00:00Z", "t_ms": self.game_ms,
                           "game_ms": self.game_ms, "level": self.level, "data": data or {}})
        return self

    def start(self, level, attempt=1):
        self.level = level
        return self.add("level_start", {"attempt": attempt})

    def end(self, result, level_ms, deaths=0, attempt=1):
        self.add("level_end", {"result": result, "attempt": attempt, "level_ms": level_ms, "real_ms": level_ms,
                               "deaths": deaths}, advance=level_ms)
        self.level = None
        return self

    def death(self, cause, pos=None, since=5000, advance=1000):
        data = {"cause": cause, "attempt": 1, "level_ms": 0, "since_checkpoint_ms": since, "checkpoint": None}
        if pos is not None:
            data["pos"] = pos
        return self.add("death", data, advance=advance)

    def perf(self, hist, frames=None, hitches=0, ft_max=16.0, window_ms=10000):
        return self.add("perf", {"window_ms": window_ms, "frames": frames or sum(hist), "fps": 60.0, "ft_p50": 16.0,
                                 "ft_p95": 16.0, "ft_p99": 16.0, "ft_max": ft_max, "ft_worst1": ft_max,
                                 "hitches": hitches, "hist": hist})

    def close(self, reason="quit"):
        return self.add("session_end", {"reason": reason, "events": len(self.lines) + 1, "dropped": 0, "errors": 0})

    def write(self, folder):
        path = Path(folder) / f"20261219T100000Z_{self.sid[:8]}.jsonl"
        path.write_text("".join(json.dumps(line) + "\n" for line in self.lines), encoding="utf-8")
        return path


def funnel_sessions():
    """Four players: forest_1 is fine, forest_2 kills on spikes in one place and makes them quit."""
    sessions = []
    for index, sid in enumerate("abcd"):
        s = Session(sid).start("forest_1").death("enemy:slime", [100.0, 50.0]).end("complete", 60000, deaths=1)
        s.start("forest_2")
        for _ in range(3):
            s.death("spikes", [1400.0, 130.0], since=90000)
        if index == 0:
            s.end("complete", 120000, deaths=3)
        else:
            s.end("quit", 30000, deaths=3, attempt=1)
        sessions.append(s.close())
    return sessions


class AnalyzerCli(unittest.TestCase):
    def test_help_and_inputs_that_are_not_logs(self):
        code, out = analyze("--help")
        self.assertEqual(code, 0, out)
        self.assertIn("--frame-budget-ms", out)
        self.assertIn("Exit codes", out)
        with tempfile.TemporaryDirectory() as folder:
            code, out = analyze(Path(folder) / "missing")
            self.assertEqual(code, 2, out)
            self.assertIn("path not found", out)
            code, out = analyze(folder)
            self.assertEqual(code, 2, out)
            self.assertIn("no .jsonl files", out)
            (Path(folder) / "junk.jsonl").write_text("not json\n{\"v\": 1}\n", encoding="utf-8")
            code, out = analyze(folder, "--json")
            self.assertEqual(code, 2, out)
            self.assertIn("no valid schema-1 events", json.loads(out)["error"])

    def test_funnel_deaths_hotspots_and_quits_after_death(self):
        with tempfile.TemporaryDirectory() as folder:
            for session in funnel_sessions():
                session.write(folder)
            code, out = analyze(folder, "--json")
        report = json.loads(out)
        self.assertEqual(code, 0, out)                   # design warnings are not errors
        self.assertEqual(["forest_1", "forest_2"], [step["level"] for step in report["funnel"]])
        forest_1, forest_2 = report["levels"]
        self.assertEqual((4, 4, 1.0), (forest_1["sessions_started"], forest_1["sessions_completed"],
                                       forest_1["completion_rate"]))
        self.assertEqual(60000, forest_1["median_complete_ms"])
        self.assertEqual((4, 1, 0.25), (forest_2["sessions_started"], forest_2["sessions_completed"],
                                        forest_2["completion_rate"]))
        self.assertEqual({"complete": 1, "quit": 3}, forest_2["results"])
        self.assertEqual(3, forest_2["quits_after_death"])
        self.assertEqual({"cause": "spikes", "count": 12, "share": 1.0}, forest_2["death_causes"][0])
        self.assertEqual([1344.0, 128.0], forest_2["death_hotspots"][0]["cell"])
        self.assertEqual(90000, forest_2["median_since_checkpoint_ms"])
        codes = {(f["code"], f["level"]) for f in report["findings"]}
        for expected in ("low_completion", "dominant_death_cause", "death_hotspot", "quit_after_death",
                         "long_checkpoint_gap"):
            self.assertIn((expected, "forest_2"), codes)
        self.assertNotIn(("low_completion", "forest_1"), codes)
        self.assertEqual(report["warning_count"], len(report["findings"]))
        self.assertEqual(4, report["sessions"]["count"])

    def test_text_report_lists_levels_findings_and_fix_hints(self):
        with tempfile.TemporaryDirectory() as folder:
            for session in funnel_sessions():
                session.write(folder)
            code, out = analyze(folder)
            strict_code, _ = analyze(folder, "--strict")
            few_code, few = analyze(folder, "--max-findings", "1")
        self.assertEqual((code, strict_code), (0, 1), out)
        self.assertRegex(out, r"forest_2: completed 1/4 \(25%\).*top spikes 100%.*quits 3 \(3 after death\)")
        self.assertRegex(out, r"(?m)^WARNING forest_2: low_completion: 1 of 4 sessions completed forest_2 \(25%\)$")
        self.assertRegex(out, r"(?m)^  fix: ")
        self.assertRegex(out, r"(?m)^Summary: 0 error\(s\), \d+ warning\(s\), 0 malformed")
        self.assertEqual(0, few_code)
        self.assertEqual(1, len(re.findall(r"(?m)^WARNING ", few)))
        self.assertIn("more findings not shown", few)

    def test_frame_histograms_merge_into_percentiles_and_hitches(self):
        smooth = [0, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        heavy = [0, 0, 80, 0, 0, 20, 0, 0, 0, 0, 0, 0]  # 20% of frames at up to 33.4 ms
        a = Session("a").start("cave").perf(smooth).perf(heavy, hitches=4, ft_max=210.0, window_ms=60000)
        a.add("hitch", {"ms": 210.0, "compiles": 3}).end("complete", 70000).close()
        b = Session("b").start("cave").perf(smooth, window_ms=60000).end("complete", 60000).close()
        with tempfile.TemporaryDirectory() as folder:
            a.write(folder)
            b.write(folder)
            code, out = analyze(folder, "--json")
            _, relaxed = analyze(folder, "--json", "--frame-budget-ms", "33.4", "--max-hitches-per-min", "5")
        report = json.loads(out)
        perf = report["levels"][0]["perf"]
        self.assertEqual(300, perf["frames"])
        self.assertEqual(16.8, perf["ft_p50_ms"])
        self.assertEqual(33.4, perf["ft_p95_ms"])         # 20 of 300 frames: p95 is in the 33.4 bucket
        self.assertEqual(210.0, perf["ft_max_ms"])
        self.assertEqual(round(4 / (130000 / 60000), 2), perf["hitches_per_min"])   # 4 hitches in 130 s
        self.assertEqual(1, perf["hitches_with_compiles"])
        codes = {f["code"] for f in report["findings"]}
        self.assertTrue({"frame_budget", "hitches"} <= codes, report["findings"])
        self.assertFalse({"frame_budget", "hitches"} & {f["code"] for f in json.loads(relaxed)["findings"]})
        self.assertEqual(code, 0)

    def test_errors_crashes_and_unclean_ends(self):
        errored = Session("a").start("forest_1")
        errored.add("error", {"kind": "script", "message": "Invalid call", "source": "res://player.gd:12"}).close()
        crashed = Session("b").start("forest_1").close("crash")
        killed = Session("c").start("forest_1")                      # no session_end
        backgrounded = Session("d").start("forest_1").add("app_background")
        with tempfile.TemporaryDirectory() as folder:
            for session in (errored, crashed, killed, backgrounded):
                session.write(folder)
            code, out = analyze(folder, "--json")
        report = json.loads(out)
        self.assertEqual(1, code, out)
        findings = {f["code"]: f for f in report["findings"]}
        self.assertEqual("forest_1", findings["game_error"]["level"])
        self.assertIn("res://player.gd:12", findings["game_error"]["message"])
        self.assertEqual("error", findings["crash"]["severity"])
        self.assertEqual(["c" * 32], findings["unclean_end"]["evidence"]["sessions"])
        self.assertEqual(1, report["sessions"]["ended_in_background"])
        self.assertEqual(4, report["levels"][0]["ended_inside"])     # all four ended inside the level
        self.assertEqual("error", report["findings"][0]["severity"])  # errors are listed first

    def test_bad_lines_are_reported_and_skipped(self):
        good = Session("a").start("forest_1").end("complete", 1000).close()
        with tempfile.TemporaryDirectory() as folder:
            path = good.write(folder)
            lines = path.read_text(encoding="utf-8").splitlines()
            future = dict(json.loads(lines[1]), v=2, seq=90)
            no_level = {k: v for k, v in json.loads(lines[1]).items() if k != "level"}
            bad_end = json.loads(lines[2])
            bad_end["seq"], bad_end["data"]["result"] = 91, "won"
            extra = [lines[1], json.dumps(future), json.dumps(no_level), json.dumps(bad_end), '{"v":1,"event":"de']
            path.write_text("\n".join(lines + extra) + "\n", encoding="utf-8")
            code, out = analyze(folder, "--json")
        report = json.loads(out)
        self.assertEqual(1, code, out)
        self.assertEqual((1, 2, 1, 1), (report["malformed"], report["invalid"], report["unsupported"],
                                        report["duplicates"]))
        codes = {f["code"] for f in report["findings"]}
        self.assertEqual({"malformed_lines", "invalid_events", "unsupported_version"}, codes - {"lost_lines"})
        self.assertEqual(1, report["levels"][0]["sessions_completed"])  # the good lines still count

    def test_sample_rate_weights_estimated_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            Session("a", rate=0.25).close().write(folder)
            Session("b", rate=0.25, platform="Android").close().write(folder)
            code, out = analyze(folder, "--json")
        sessions = json.loads(out)["sessions"]
        self.assertEqual((0, 2, 8.0), (code, sessions["count"], sessions["estimated"]))
        self.assertEqual({"Linux": 1, "Android": 1}, sessions["platforms"])


class SchemaContract(unittest.TestCase):
    """The reader, the JSON Schema and the reference describe the same lines."""

    def test_json_schema_and_reader_require_the_same_fields(self):
        analyzer = load_analyzer()
        schema = json.loads((SKILL / "assets/event-schema.json").read_text(encoding="utf-8"))
        self.assertEqual(list(analyzer.ENVELOPE), schema["required"])
        required = {rule["if"]["properties"]["event"]["const"]: rule["then"]["properties"]["data"]["required"]
                    for rule in schema["allOf"]}
        self.assertEqual(analyzer.REQUIRED, required)
        doc = (SKILL / "references/event-schema.md").read_text(encoding="utf-8")
        for event in required:
            self.assertIn(f"| `{event}` |", doc)
        edges = re.search(r"Edges, in ms:\s*`(\[[^`]*\])`", doc).group(1)
        self.assertEqual(analyzer.FT_EDGES, json.loads(edges))

    def test_reference_example_session_is_valid(self):
        doc = (SKILL / "references/event-schema.md").read_text(encoding="utf-8")
        example = re.search(r"## Example session\s+```json\n(.*?)```", doc, re.S).group(1)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "example.jsonl").write_text(example, encoding="utf-8")
            code, out = analyze(folder, "--json")
        report = json.loads(out)
        self.assertEqual(0, code, out)
        self.assertEqual((5, 0, 0), (report["events"], report["invalid"], report["malformed"]))
        self.assertEqual("enemy:slime", report["levels"][0]["death_causes"][0]["cause"])


if __name__ == "__main__":
    unittest.main()
