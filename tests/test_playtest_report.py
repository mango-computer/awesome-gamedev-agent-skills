"""godot-agent-playtest's scripts/playtest_report.py on hand-made run logs (no engine needed)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "skills/godot/godot-agent-playtest/scripts/playtest_report.py"


def line(event, frame, data, run="random-1"):
    return {"v": 1, "event": event, "seq": 0, "run": run, "frame": frame, "game_ms": int(frame * 1000 / 60), "data": data}


def run_log(body, reason="time_limit", probe=True, policy="random", end=True, wall_ms=50):
    """run_start, the given events, one playtest_frames line per second with 60 calm frames unless given, run_end."""
    start = line("run_start", 0, {"schema": "godot-agent-playtest", "policy": policy, "seed": 1, "ticks": 60,
                                  "headless": True, "probe": probe, "cell": 32.0})
    lines = [start, *body]
    if not any(e["event"] == "playtest_frames" for e in body):
        last = max([e["frame"] for e in body] + [600])
        lines += [line("playtest_frames", f, {"frame_ms": [0.5] * 60, "objects": 100, "nodes": 10, "orphans": 0,
                                              "mem_static": 1000}) for f in range(60, last + 1, 60)]
    lines.sort(key=lambda e: e["frame"])
    if end:
        final = lines[-1]["frame"]
        result = {"won": "win", "lost": "lose"}.get(reason, "abandon")
        lines.append(line("run_end", final, {"result": result, "run_ms": int(final * 1000 / 60), "reason": reason,
                                             "frames": final, "cells": 9, "wall_ms": wall_ms}))
    for seq, entry in enumerate(lines):
        entry["seq"] = seq
    return "\n".join(json.dumps(e) for e in lines) + "\n"


class PlaytestReportTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def report(self, *args):
        done = subprocess.run([sys.executable, str(REPORT), *map(str, args)], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=60)
        return done.returncode, done.stdout + done.stderr

    def as_json(self, *args):
        code, out = self.report(*args, "--json")
        return code, json.loads(out)

    def test_help_and_unreadable_input_exit_2(self):
        code, out = self.report("--help")
        self.assertEqual(code, 0, out)
        self.assertIn("--expect-seconds", out)
        self.assertEqual(self.report(self.dir / "missing.jsonl")[0], 2)
        self.assertEqual(self.report(self.dir)[0], 2, "a folder without logs")
        code, out = self.report(self.write("notjson.jsonl", "hello\n{}\n"))
        self.assertEqual(code, 2, out)
        self.assertIn("notjson.jsonl:1: not JSON", out)
        code, out = self.report(self.write("nostart.jsonl", json.dumps(line("playtest_sample", 0, {})) + "\n"))
        self.assertEqual(code, 2, out)
        self.assertIn("does not start with run_start", out)
        newer = run_log([]).replace('"v": 1', '"v": 2', 1)
        code, out = self.report(self.write("v2.jsonl", newer))
        self.assertEqual(code, 2, out)
        self.assertIn("log version 2", out)
        code, out = self.report(self.write("ok.jsonl", run_log([])), "--log", self.dir / "none.log")
        self.assertEqual(code, 2, out)

    def test_a_clean_run_passes_and_reads_a_folder(self):
        self.write("a.jsonl", run_log([]))
        self.write("b.jsonl", run_log([], reason="won", policy="seek"))
        code, data = self.as_json(self.dir)
        self.assertEqual(code, 0, data)
        self.assertEqual([(r["result"], r["reason"]) for r in data["runs"]], [("abandon", "time_limit"), ("win", "won")])
        self.assertIn("(random-1 abandon (time_limit), random-1 win)", self.report(self.dir)[1])
        perf = data["verdicts"]["performance"]
        self.assertEqual((perf["status"], perf["frames"], perf["p95_ms"]), ("pass", 1080, 0.5),
                         "the first second of each run is warm-up")
        self.assertTrue(perf["fast_forward"])
        self.assertEqual(data["verdicts"]["functionality"]["status"], "pass")
        self.assertEqual(data["verdicts"]["experience"], {"status": "ok", "proxy": True, "deaths": 0, "near_misses": 0})
        for key in ("tool", "schema", "root", "files_checked", "error_count", "warning_count", "errors",
                    "warnings", "notes", "note_count", "truncated"):
            self.assertIn(key, data)

    def test_frame_time_percentiles_slow_and_frozen_frames(self):
        slow = [line("playtest_frames", 60 * s, {"frame_ms": [1.0] * 56 + [20.0] * 4}) for s in range(1, 11)]
        code, data = self.as_json(self.write("slow.jsonl", run_log(slow)))
        perf = data["verdicts"]["performance"]
        self.assertEqual((perf["p50_ms"], perf["p95_ms"], perf["p99_ms"], perf["slow_frames"]), (1.0, 20.0, 20.0, 36))
        self.assertEqual(code, 1, "p95 over the 16.7 ms budget")
        self.assertIn("p95 20.00 ms is over the 16.7 ms budget", data["errors"][0]["message"])
        ramp = [line("playtest_frames", 60, {"frame_ms": [500.0] * 60}), line("playtest_frames", 120, {"frame_ms": [float(v) for v in range(100, 0, -1)]})]
        perf = self.as_json(self.write("ramp.jsonl", run_log(ramp)))[1]["verdicts"]["performance"]
        self.assertEqual((perf["frames"], perf["p50_ms"], perf["p95_ms"], perf["p99_ms"], perf["max_ms"]),
                         (100, 50.0, 95.0, 99.0, 100.0), "nearest-rank percentiles, warm-up second left out")
        rare = [line("playtest_frames", 60 * s, {"frame_ms": [1.0] * 59 + ([30.0] if s == 5 else [1.0])}) for s in range(1, 11)]
        rare.append(line("hitch", 290, {"ms": 30.0, "pos": [100.0, 50.0]}))
        code, out = self.report(self.write("rare.jsonl", run_log(rare)))
        self.assertEqual(code, 0, out)
        self.assertIn("1 frame(s) over the 16.7 ms budget; worst 30.00 ms at (100, 50)", out)
        self.assertEqual(self.report(self.dir / "rare.jsonl", "--fps", "30")[1].count("over the 33.3 ms budget"), 0)
        frozen = [line("playtest_frames", 60 * s, {"frame_ms": [1.0] * 59 + ([900.0] if s == 3 else [1.0])}) for s in range(1, 11)]
        code, out = self.report(self.write("frozen.jsonl", run_log(frozen)))
        self.assertEqual(code, 1, out)
        self.assertIn("frozen frame of 900 ms", out)

    def test_growing_memory_and_orphans_warn(self):
        windows = [line("playtest_frames", 60 * s, {"frame_ms": [1.0] * 60, "objects": 1000 + 300 * s, "nodes": 50,
                                         "orphans": 3 * s, "mem_static": 5_000_000}) for s in range(1, 11)]
        code, out = self.report(self.write("leak.jsonl", run_log(windows)))
        self.assertEqual(code, 0, out)
        self.assertIn("orphan nodes grew from 6 to 30", out)
        self.assertIn("objects kept growing through the second half", out)
        self.assertNotIn("mem_static kept growing", out)

    def test_functionality_errors_softlocks_and_snags(self):
        error = {"kind": "script", "message": "Cannot call method 'x' on a null value.", "source": "res://a.gd:7",
                 "function": "f"}
        body = [line("error", 100, error), line("error", 200, error),
                line("playtest_stuck", 300, {"pos": [10.0, 20.0], "actions": ["move_up"], "seconds": 3.0}),
                line("playtest_unstuck", 320, {"pos": [40.0, 20.0], "seconds": 0.3}),
                line("playtest_stuck", 400, {"pos": [64.0, 64.0], "actions": ["move_up"], "seconds": 3.0}),
                line("playtest_softlock", 500, {"pos": [64.0, 64.0], "seconds": 2.0})]
        log = self.write("godot.log", "Godot Engine v4.8\nSCRIPT ERROR: Cannot call method 'x' on a null value.\n"
                         "   at: f (res://a.gd:7)\nERROR: Something else broke.\n   at: g (res://b.gd:3)\n")
        code, data = self.as_json(self.write("bad.jsonl", run_log(body, reason="softlock")), "--log", log)
        self.assertEqual(code, 1)
        messages = [e["message"] for e in data["errors"]]
        self.assertIn("script error x2: Cannot call method 'x' on a null value. (res://a.gd:7)", messages)
        self.assertIn("softlock at (64, 64): no direction got the player out in 2.0 s", messages)
        self.assertIn("error in the log: Something else broke. at: g (res://b.gd:3)", messages)
        self.assertEqual(sum("null value" in m for m in messages), 1, "the log repeats an error the run logged")
        self.assertIn("snag at (10, 20): held move_up for 3.0 s without getting anywhere", data["warnings"][0]["message"])
        self.assertEqual(len(data["warnings"]), 1, "a stuck that ends in the softlock is not a snag too")
        first_error = next(n for n, text in enumerate((self.dir / "bad.jsonl").read_text().splitlines(), 1)
                           if '"event": "error"' in text)
        grouped = next(e for e in data["errors"] if e["message"].startswith("script error x2"))
        self.assertEqual((grouped["line"], grouped["frame"]), (first_error, 100), "points at the run log line")
        self.assertEqual(data["verdicts"]["functionality"]["status"], "fail")

    def test_an_error_cut_to_200_characters_matches_its_log_line(self):
        message = "Invalid access to property " + "x" * 250 + "."
        body = [line("error", 100, {"kind": "error", "message": message[:200], "source": "res://a.gd:3"})]
        log = self.write("long.log", f"ERROR: {message}\n   at: g (res://a.gd:3)\nERROR: Another one.\n")
        code, data = self.as_json(self.write("long.jsonl", run_log(body)), "--log", log)
        messages = [e["message"] for e in data["errors"]]
        self.assertEqual(len(messages), 2, messages)
        self.assertIn(f"error error x1: {message[:200]} (res://a.gd:3)", messages)
        self.assertIn("error in the log: Another one.", messages)

    def test_telemetry_events_without_frame_times_are_not_read_as_frames(self):
        perf = line("perf", 120, {"window_ms": 1000, "frames": 60, "fps": 60.0, "ft_p50": 900.0, "ft_p95": 900.0,
                                  "ft_p99": 900.0, "ft_max": 900.0, "ft_worst1": 900.0, "hitches": 60, "hist": [0] * 12})
        code, data = self.as_json(self.write("p.jsonl", run_log([perf])))
        self.assertEqual(code, 0, data)
        self.assertEqual(data["verdicts"]["performance"]["frames"], 540, "only playtest_frames carry frame times")

    def test_unreachable_missing_goal_and_seek_timeouts(self):
        body = [line("playtest_unreachable", 54, {"kind": "unreachable", "from": [48.0, 128.0], "to": [336.0, 176.0],
                                         "path_end": [277.0, 176.0]})]
        code, out = self.report(self.write("u.jsonl", run_log(body, reason="unreachable", policy="seek")))
        self.assertEqual(code, 1, out)
        self.assertIn("goal at (336, 176) is unreachable from (48, 128); the closest the navigation gets is (277, 176)", out)
        body = [line("playtest_no_goal", 0, {"kind": "no_goal", "message": "seek needs observe() to return 2D 'player' and 'goal'"})]
        self.assertEqual(self.report(self.write("n.jsonl", run_log(body, reason="no_goal", policy="seek")))[0], 1)
        code, out = self.report(self.write("t.jsonl", run_log([], reason="time_limit", policy="seek")))
        self.assertEqual(code, 0, out)
        self.assertIn("did not reach the goal before the time limit", out)
        self.assertEqual(self.report(self.dir / "t.jsonl", "--strict")[0], 1)

    def test_a_crash_without_run_end(self):
        text = run_log([line("checkpoint", 100, {"id": "a", "level_ms": 1666})], end=False) + '{"v": 1, "event": "pla'
        log = self.write("crash.log", "ERROR: boom\n   at: crash (core/core_bind.cpp:354)\n"
                         "================================================================\n"
                         "handle_crash: Program crashed with signal 4\n")
        code, out = self.report(self.write("c.jsonl", text), "--log", log)
        self.assertEqual(code, 1, out)
        self.assertIn("the run has no run_end: the game crashed, hung or was killed (last line cut short)", out)
        self.assertIn("crash.log:4: [functionality] crash: handle_crash: Program crashed with signal 4", out)

    def test_experience_proxies_are_warnings_never_errors(self):
        deaths = [line("death", 100 + 40 * i, {"cause": "spikes", "pos": [218.0, 176.0]}) for i in range(4)]
        deaths.append(line("death", 400, {"cause": "lava", "pos": [900.0, 900.0]}))
        body = [line("checkpoint", 60, {"id": "a", "pos": [144.0, 176.0]}), *deaths,
                line("playtest_near_miss", 420, {"pos": [300.0, 176.0]}),
                line("level_end", 3000, {"result": "complete"}),
                line("playtest_sample", 30, {"pos": [0.0, 0.0], "cells": 2}),
                line("playtest_sample", 2400, {"pos": [0.0, 0.0], "cells": 3})]
        code, data = self.as_json(self.write("e.jsonl", run_log(body, reason="won")), "--expect-seconds", "20")
        self.assertEqual(code, 0, data)
        warnings = [w["message"] for w in data["warnings"] if w["area"] == "experience"]
        self.assertTrue(any(m.startswith("4 deaths near (218, 176) (spikes) within 2 s: a difficulty spike") for m in warnings),
                        warnings)
        self.assertTrue(all("proxy" in m for m in warnings), warnings)
        self.assertTrue(any("completed in 50.0 s against 20 s expected" in m for m in warnings), warnings)
        self.assertTrue(any(m.startswith("33 s from 7 s with no new place and no game event") for m in warnings), warnings)
        notes = [n["message"] for n in data["notes"]]
        self.assertIn("segments between checkpoints: #1 1.0 s, 0 death(s); #2 49.0 s, 5 death(s)", notes)
        self.assertIn("1 near miss(es) and 5 death(s) (proxy for tension)", notes)
        self.assertEqual(data["verdicts"]["experience"]["status"], "warn")
        code, data = self.as_json(self.dir / "e.jsonl", "--death-cluster", "5", "--quiet-seconds", "60",
                                  "--expect-seconds", "200")
        self.assertEqual([w for w in data["warnings"] if w["area"] == "experience"], [])
        self.assertTrue(any("completed in 50.0 s against 200 s expected (proxy: too easy" in n["message"]
                            for n in data["notes"]))

    def test_a_lost_run_is_a_note(self):
        code, data = self.as_json(self.write("l.jsonl", run_log([], reason="lost")))
        self.assertEqual(code, 0, data)
        self.assertEqual(data["runs"][0]["result"], "lose")
        self.assertIn("the bot lost the game", [n["message"] for n in data["notes"]])

    def test_input_only_runs_have_no_experience_verdict(self):
        code, out = self.report(self.write("i.jsonl", run_log([], probe=False)))
        self.assertEqual(code, 0, out)
        self.assertIn("Experience:    N/A", out)
        self.assertIn("no playtest_probe", out)

    def test_max_issues_truncates_but_keeps_totals(self):
        body = [line("error", 10 * i, {"kind": "error", "message": f"boom {i}", "source": f"res://a.gd:{i}"})
                for i in range(1, 6)]
        code, data = self.as_json(self.write("m.jsonl", run_log(body)), "--max-issues", "2")
        self.assertEqual(code, 1)
        self.assertEqual((data["error_count"], len(data["errors"]), data["truncated"]), (5, 2, True))
        code, out = self.report(self.dir / "m.jsonl", "--max-issues", "2")
        self.assertIn("Summary: 5 error(s)", out)
        self.assertIn("(list truncated)", out)


if __name__ == "__main__":
    unittest.main()
