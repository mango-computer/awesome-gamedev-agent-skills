#!/usr/bin/env python3
"""Judge bot playtest runs of a Godot game: performance, functionality and experience proxies.

Reads the JSONL logs that assets/playtest_run.gd (or PlaytestRun.cs) writes, plus optionally the
Godot output log, and prints one verdict per area followed by the evidence. The logs use
godot-telemetry's event names and fields; bot-only events start with playtest_
(references/run-events.md).

  ERROR    something is broken: a script error, a crash, a softlock, an unreachable goal,
           frames over budget most of the time, a frozen frame
  WARNING  worth a look: slow frames, a snag the bot escaped, growing memory, and every
           experience signal (repeated deaths in one spot, long quiet stretches, slow completion)
  NOTE     context: coverage, segments between checkpoints, how the numbers were measured

Experience lines are proxies read from bot play, never measured moods: a cluster of deaths may
be a frustrating spike or a challenge a player enjoys. Confirm them with people.

Exit codes: 0 no errors (warnings allowed unless --strict), 1 errors, 2 missing or unreadable
input. Standard library only; reads files, writes nothing.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

TOOL = "playtest_report"
SCHEMA = 1
LOG_VERSION = 1
HARNESS_EVENTS = {"run_start", "run_end", "hitch", "error", "playtest_input", "playtest_sample", "playtest_frames",
                  "playtest_stuck", "playtest_unstuck", "playtest_softlock", "playtest_unreachable",
                  "playtest_no_goal"}
MESSAGE_CHARS = 200                     # error.data.message is cut to this length, as in godot-telemetry
LOG_ERROR = re.compile(r"^\s*(SCRIPT ERROR|USER SCRIPT ERROR|USER ERROR|ERROR):\s*(.*)$")
CRASH = re.compile(r"handle_crash: Program crashed|Unhandled exception|CrashHandlerException")


class InputProblem(Exception):
    """The target is missing or is not a playtest run log (exit 2)."""


def load_run(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    events, truncated = [], False
    for number, text in enumerate(lines, 1):
        if not text.strip():
            continue
        try:
            entry = json.loads(text)
        except json.JSONDecodeError:
            if number == len(lines):
                truncated = True                # the process died while writing the last line
                continue
            raise InputProblem(f"{path}:{number}: not JSON")
        if not isinstance(entry, dict) or "event" not in entry:
            raise InputProblem(f"{path}:{number}: not a run event")
        entry["_line"] = number
        events.append(entry)
    if not events or events[0]["event"] != "run_start":
        raise InputProblem(f"{path}: does not start with run_start; is it a playtest run log?")
    if events[0].get("v") != LOG_VERSION:
        raise InputProblem(f"{path}: log version {events[0].get('v')!r}, this script reads {LOG_VERSION}")
    start = events[0].get("data", {})
    end = next((e for e in events if e["event"] == "run_end"), None)
    return {"id": events[0].get("run") or path.stem, "path": path, "start": start, "end": end,
            "events": events, "truncated": truncated}


def collect(targets: list[str]) -> list[dict]:
    files: list[Path] = []
    for target in targets:
        path = Path(target)
        if path.is_dir():
            files.extend(sorted(path.glob("*.jsonl")))
        elif path.is_file():
            files.append(path)
        else:
            raise InputProblem(f"{target}: no such file or folder")
    if not files:
        raise InputProblem("no .jsonl run logs found")
    return [load_run(path) for path in files]


def percentile(sorted_values: list[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    index = max(0, math.ceil(fraction * len(sorted_values)) - 1)   # nearest-rank
    return sorted_values[index]


def fmt_pos(pos) -> str:
    if not isinstance(pos, list):
        return "unknown position"
    return "(" + ", ".join(f"{v:g}" for v in pos) + ")"


class Report:
    def __init__(self, args):
        self.args = args
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.notes: list[dict] = []
        self.verdicts: dict = {}

    def add(self, level, area, run, event, message, fix=""):
        issue = {"area": area, "run": run["id"] if run else None,
                 "path": str(run["path"]) if run else None,
                 "line": event.get("_line") if event else None,
                 "frame": event.get("frame") if event else None, "message": message, "fix": fix}
        {"error": self.errors, "warning": self.warnings, "note": self.notes}[level].append(issue)

    def count(self, area, level):
        return sum(1 for i in {"error": self.errors, "warning": self.warnings, "note": self.notes}[level]
                   if i["area"] == area)

    def status(self, area, fail="fail", warn="warn", ok="pass"):
        if self.count(area, "error"):
            return fail
        return warn if self.count(area, "warning") else ok


def judge_performance(report: Report, runs: list[dict]) -> None:
    args = report.args
    budget = args.budget_ms or 1000.0 / args.fps
    frames: list[float] = []
    startup_peak = 0.0
    fast_forward = headless = False
    slow: list[tuple[float, dict, dict]] = []
    for run in runs:
        ticks = run["start"].get("ticks", 60)
        headless |= bool(run["start"].get("headless"))
        if run["end"] and run["end"]["data"].get("wall_ms", 0) * 1.5 < run["end"].get("game_ms", 0):
            fast_forward = True
        windows = [e for e in run["events"] if e["event"] == "playtest_frames"]
        startup = [w for w in windows if w.get("game_ms", 0) <= args.warmup * 1000]
        for window in startup:
            startup_peak = max([startup_peak, *(float(v) for v in window["data"].get("frame_ms") or [])])
        for window in windows:
            if window in startup:
                continue
            values = [float(v) for v in window["data"].get("frame_ms") or []]
            frames.extend(values)
            for value in values:
                if value >= args.freeze_ms:
                    report.add("error", "performance", run, window,
                               f"frozen frame of {value:.0f} ms (over {args.freeze_ms:g} ms) in the second "
                               f"ending at {window['game_ms'] / 1000:.1f} s",
                               "profile that moment: a synchronous load, a big allocation or a long loop")
                elif value > budget:
                    slow.append((value, run, window))
        judge_memory(report, run, [w for w in windows if w not in startup], ticks)
    stats = {"frames": len(frames), "budget_ms": round(budget, 3), "fast_forward": fast_forward,
             "headless": headless}
    if frames:
        ordered = sorted(frames)
        stats.update({"p50_ms": percentile(ordered, 0.50), "p95_ms": percentile(ordered, 0.95),
                      "p99_ms": percentile(ordered, 0.99), "max_ms": ordered[-1]})
        stats["slow_frames"] = len(slow)
        if stats["p95_ms"] > budget:
            report.add("error", "performance", None, None,
                       f"frame cost p95 {stats['p95_ms']:.2f} ms is over the {budget:.1f} ms budget: most "
                       "frames are too slow, not just a few", "profile a typical second of play first")
        elif stats["p99_ms"] > budget:
            report.add("warning", "performance", None, None,
                       f"frame cost p99 {stats['p99_ms']:.2f} ms is over the {budget:.1f} ms budget")
        if slow:
            value, run, window = max(slow, key=lambda item: item[0])
            near = [h for h in run["events"] if h["event"] == "hitch"
                    and window["frame"] - run["start"].get("ticks", 60) <= h["frame"] <= window["frame"]]
            where = f" at {fmt_pos(near[0]['data'].get('pos'))}" if near else ""
            report.add("warning", "performance", run, near[0] if near else window,
                       f"{len(slow)} frame(s) over the {budget:.1f} ms budget; worst {value:.2f} ms{where}",
                       "find what runs at that place and time: loading, spawning, path or physics queries")
    if startup_peak:
        report.add("note", "performance", None, None,
                   f"startup frames (first {args.warmup:g} s of each run, left out of the percentiles) "
                   f"peak at {startup_peak:.2f} ms")
    if fast_forward:
        report.add("note", "performance", None, None,
                   "runs went faster than real time (--fixed-fps): frame times are CPU cost per frame")
    if headless:
        report.add("note", "performance", None, None,
                   "headless runs render nothing: measure rendering and GPU cost in a windowed run or on the device")
    stats["status"] = report.status("performance") if frames else "n/a"
    report.verdicts["performance"] = stats


def judge_memory(report: Report, run: dict, windows: list[dict], ticks: int) -> None:
    if len(windows) < 4:
        return
    first, middle, last = windows[0]["data"], windows[len(windows) // 2]["data"], windows[-1]["data"]
    if last.get("orphans", 0) > first.get("orphans", 0) and last.get("orphans", 0) >= 10:
        report.add("warning", "performance", run, windows[-1],
                   f"orphan nodes grew from {first.get('orphans', 0)} to {last.get('orphans', 0)}",
                   "nodes removed from the tree are never freed: queue_free() them or keep them for reuse")
    for key, slack, unit in (("objects", 50, ""), ("mem_static", 1 << 20, " bytes")):
        start, mid, end = first.get(key, 0), middle.get(key, 0), last.get(key, 0)
        if start and end > start and end - mid > max(slack, 0.10 * mid):
            report.add("warning", "performance", run, windows[-1],
                       f"{key} kept growing through the second half: {start}{unit} at the start, {mid}{unit} "
                       f"midway, {end}{unit} at the end (leak suspect)",
                       "run longer to confirm, then look for objects created every frame or never freed")


def judge_functionality(report: Report, runs: list[dict], logs: list[Path]) -> None:
    logged = set()
    counts = defaultdict(int)
    for run in runs:
        seen: dict[str, list] = {}
        escapes = [e for e in run["events"] if e["event"] in ("playtest_unstuck", "playtest_softlock")]
        for event in run["events"]:
            kind, data = event["event"], event.get("data", {})
            if kind == "error":
                key = f"{data.get('message')} ({data.get('source')})"
                logged.add(str(data.get("message"))[:MESSAGE_CHARS])
                seen.setdefault(key, []).append(event)
            elif kind == "playtest_softlock":
                counts["softlocks"] += 1
                report.add("error", "functionality", run, event,
                           f"softlock at {fmt_pos(data.get('pos'))}: no direction got the player out in "
                           f"{data.get('seconds')} s", "check what closed around the player there; replay this run's log "
                           "with --policy route to reproduce it")
            elif kind == "playtest_unreachable":
                counts["unreachable"] += 1
                report.add("error", "functionality", run, event,
                           f"goal at {fmt_pos(data.get('to'))} is unreachable from {fmt_pos(data.get('from'))}; "
                           f"the closest the navigation gets is {fmt_pos(data.get('path_end'))}",
                           "open the path in the level or fix the navigation mesh around the goal")
            elif kind == "playtest_no_goal":
                report.add("error", "functionality", run, event, str(data.get("message")),
                           "return 'player' and 'goal' positions from the probe's observe()")
            elif kind == "playtest_stuck":
                outcome = next((e["event"] for e in escapes if e["seq"] > event["seq"]), "")
                if outcome == "playtest_softlock":
                    continue                    # reported with the softlock it led to
                counts["snags"] += 1
                report.add("warning", "functionality", run, event,
                           f"snag at {fmt_pos(data.get('pos'))}: held {', '.join(data.get('actions', []))} for "
                           f"{data.get('seconds')} s without getting anywhere",
                           "look for a collision corner or a gap narrower than the player's shape")
        for key, events in seen.items():
            counts["errors"] += len(events)
            report.add("error", "functionality", run, events[0],
                       f"{events[0]['data'].get('kind', 'error')} error x{len(events)}: {key}",
                       "fix the first error; later ones often follow from it")
        if run["end"] is None:
            counts["unfinished"] += 1
            report.add("error", "functionality", run, run["events"][-1],
                       "the run has no run_end: the game crashed, hung or was killed"
                       + (" (last line cut short)" if run["truncated"] else ""),
                       "read the Godot log (--log) for the crash; the last events show where it happened")
            continue
        reason = run["end"]["data"].get("reason")
        policy = run["start"].get("policy")
        if reason == "time_limit" and policy == "seek":
            report.add("warning", "functionality", run, run["end"],
                       "the goal seeker did not reach the goal before the time limit",
                       "raise --time-limit or look for doors, keys or enemies the bot cannot handle")
        elif reason == "route_end":
            report.add("note", "functionality", run, run["end"], "the route ended before the level did")
    for log in logs:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        for number, text in enumerate(lines, 1):
            match = LOG_ERROR.match(text)
            fake = {"path": log, "id": log.name}
            if CRASH.search(text):
                counts["crashes"] += 1
                report.add("error", "functionality", fake, {"_line": number}, f"crash: {text.strip()}",
                           "the lines above it in the log name the call that crashed")
            elif match and match.group(2).strip() and match.group(2).strip()[:MESSAGE_CHARS] not in logged:
                logged.add(match.group(2).strip()[:MESSAGE_CHARS])
                where = lines[number].strip() if number < len(lines) else ""
                report.add("error", "functionality", fake, {"_line": number},
                           f"{match.group(1).lower()} in the log: {match.group(2).strip()} {where}".strip(),
                           "fix the first error; later ones often follow from it")
    report.verdicts["functionality"] = {"status": report.status("functionality"), **dict(counts)}


def judge_experience(report: Report, runs: list[dict]) -> None:
    args = report.args
    deaths_by_cell: dict[tuple, list] = defaultdict(list)
    near_misses = deaths = 0
    probed = [run for run in runs if run["start"].get("probe")]
    for run in runs:
        if not run["start"].get("probe"):
            report.add("note", "experience", run, run["events"][0],
                       "no playtest_probe: deaths, checkpoints and goals were not reported (input-only run)")
            continue
        cell = float(run["start"].get("cell", 32)) * 2
        game_events = [e for e in run["events"] if e["event"] not in HARNESS_EVENTS]
        for event in game_events:
            if event["event"] == "death":
                deaths += 1
                pos = event["data"].get("pos")
                key = tuple(math.floor(v / cell) for v in pos) if isinstance(pos, list) else ("?",)
                deaths_by_cell[key].append((run, event))
            elif event["event"] == "playtest_near_miss":
                near_misses += 1
        judge_quiet(report, run, game_events)
        judge_segments(report, run, game_events)
        if run["end"] and run["end"]["data"].get("result") == "win" and args.expect_seconds:
            seconds = run["end"].get("game_ms", 0) / 1000
            if seconds > 1.5 * args.expect_seconds:
                report.add("warning", "experience", run, run["end"],
                           f"completed in {seconds:.1f} s against {args.expect_seconds:g} s expected (proxy: "
                           "the route may be confusing or hard; or the bot is slow)",
                           "watch a person play this stretch")
            elif seconds < 0.5 * args.expect_seconds:
                report.add("note", "experience", run, run["end"],
                           f"completed in {seconds:.1f} s against {args.expect_seconds:g} s expected "
                           "(proxy: too easy, or a shortcut)")
        if run["end"] and run["end"]["data"].get("result") == "lose":
            report.add("note", "experience", run, run["end"], "the bot lost the game")
    for key, items in sorted(deaths_by_cell.items(), key=lambda kv: -len(kv[1])):
        if len(items) < args.death_cluster:
            continue
        run, event = items[0]
        span = (items[-1][1].get("game_ms", 0) - items[0][1].get("game_ms", 0)) / 1000
        causes = sorted({str(e["data"].get("cause", "?")) for _, e in items})
        report.add("warning", "experience", run, event,
                   f"{len(items)} deaths near {fmt_pos(event['data'].get('pos'))} ({', '.join(causes)}) within "
                   f"{span:.0f} s: a difficulty spike (proxy: frustration risk if players hit it too; a "
                   "challenge-seeking player may enjoy it)",
                   "make the danger readable before it kills, or move the checkpoint closer")
    if near_misses:
        report.add("note", "experience", None, None,
                   f"{near_misses} near miss(es) and {deaths} death(s) (proxy for tension)")
    status = "n/a" if not probed else ("warn" if report.count("experience", "warning") else "ok")
    report.verdicts["experience"] = {"status": status, "proxy": True, "deaths": deaths,
                                     "near_misses": near_misses}


def judge_quiet(report: Report, run: dict, game_events: list[dict]) -> None:
    """Longest stretch with no game event and no newly visited cell."""
    moments = [e.get("game_ms", 0) for e in game_events]
    cells = 0
    samples = [e for e in run["events"] if e["event"] == "playtest_sample"]
    for sample in samples:
        if sample["data"].get("cells", 0) > cells:
            cells = sample["data"]["cells"]
            moments.append(sample.get("game_ms", 0))
    end_ms = run["end"].get("game_ms", 0) if run["end"] else run["events"][-1].get("game_ms", 0)
    moments = sorted(set(moments + [0, end_ms]))
    gap, at = max(((b - a, a) for a, b in zip(moments, moments[1:])), default=(0, 0))
    if gap / 1000 >= report.args.quiet_seconds:
        start = next((e for e in samples if e.get("game_ms", 0) >= at), None)
        report.add("warning", "experience", run, start,
                   f"{gap / 1000:.0f} s from {at / 1000:.0f} s with no new place and no game event (proxy: "
                   "boredom risk, or a stretch that only a thinking player would use)",
                   "give that stretch something to see or do, or shorten it")


def judge_segments(report: Report, run: dict, game_events: list[dict]) -> None:
    marks = [0] + [e.get("game_ms", 0) for e in game_events if e["event"] == "checkpoint"]
    if len(marks) < 2:
        return
    end_ms = run["end"].get("game_ms", 0) if run["end"] else run["events"][-1].get("game_ms", 0)
    marks.append(end_ms)
    parts = []
    for index, (a, b) in enumerate(zip(marks, marks[1:]), 1):
        died = sum(1 for e in game_events if e["event"] == "death" and a <= e.get("game_ms", 0) < b)
        parts.append(f"#{index} {(b - a) / 1000:.1f} s, {died} death(s)")
    report.add("note", "experience", run, None, "segments between checkpoints: " + "; ".join(parts))


def outcome(run: dict) -> str:
    """win, lose, or abandon with the reason the bot stopped: "abandon (softlock)"."""
    if run["end"] is None:
        return "no run_end"
    data = run["end"]["data"]
    return f"{data.get('result')} ({data.get('reason')})" if data.get("result") == "abandon" else str(data.get("result"))


def render_text(report: Report, runs: list[dict], issues: list[tuple[str, dict]], truncated: bool) -> str:
    game_s = sum((r["end"] or r["events"][-1]).get("game_ms", 0) for r in runs) / 1000
    summary = ", ".join(f"{r['id']} {outcome(r)}" for r in runs)
    perf, func, exp = (report.verdicts[k] for k in ("performance", "functionality", "experience"))
    out = [f"Playtest report: {len(runs)} run(s) ({summary}), {game_s:.1f} s of game time"]
    if perf.get("frames"):
        out.append(f"Performance:   {perf['status'].upper():5} {perf['frames']} frames, p50 {perf['p50_ms']:.2f} ms, "
                   f"p95 {perf['p95_ms']:.2f} ms, p99 {perf['p99_ms']:.2f} ms, max {perf['max_ms']:.2f} ms "
                   f"(budget {perf['budget_ms']:.1f} ms)")
    else:
        out.append("Performance:   N/A   no frame times after the warm-up")
    out.append(f"Functionality: {func['status'].upper():5} {report.count('functionality', 'error')} error(s), "
               f"{report.count('functionality', 'warning')} warning(s)")
    out.append(f"Experience:    {exp['status'].upper():5} proxies from bot play, not measured moods; "
               "confirm with people")
    for level, issue in issues:
        where = (f"{issue['path']}:{issue['line']}: " if issue["path"] and issue["line"]
                 else f"{issue['run']}: " if issue["run"] else "")
        out.append(f"{level.upper()} {where}[{issue['area']}] {issue['message']}")
        if issue["fix"]:
            out.append(f"  fix: {issue['fix']}")
    out.append(f"Summary: {len(report.errors)} error(s), {len(report.warnings)} warning(s), "
               f"{len(report.notes)} note(s)" + (" (list truncated)" if truncated else ""))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="playtest_report.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__.split("\n\n")[0],
        epilog=("Examples:\n  playtest_report.py user_runs/ --log godot.log\n"
                "  playtest_report.py route-1.jsonl random-7.jsonl --expect-seconds 40 --json\n\n"
                "Exit codes: 0 no errors, 1 errors (or warnings with --strict), 2 missing or unreadable input."))
    parser.add_argument("runs", nargs="+", help="run logs (.jsonl) or folders of them")
    parser.add_argument("--log", action="append", default=[], help="Godot output log to scan for errors and crashes")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    parser.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    parser.add_argument("--max-issues", type=int, default=0, help="list at most N issues (0 = all)")
    parser.add_argument("--fps", type=float, default=60.0, help="target frame rate for the budget [60]")
    parser.add_argument("--budget-ms", type=float, default=0.0, help="frame budget in ms [1000/fps]")
    parser.add_argument("--freeze-ms", type=float, default=700.0, help="a frame this long is frozen [700]")
    parser.add_argument("--warmup", type=float, default=1.0, help="game seconds left out of the percentiles [1]")
    parser.add_argument("--expect-seconds", type=float, default=0.0, help="expected time to complete a run")
    parser.add_argument("--death-cluster", type=int, default=3, help="deaths in one spot that make a spike [3]")
    parser.add_argument("--quiet-seconds", type=float, default=20.0,
                        help="longest stretch with nothing new before a warning [20]")
    args = parser.parse_args(argv)
    try:
        runs = collect(args.runs)
        logs = [Path(p) for p in args.log]
        for log in logs:
            if not log.is_file():
                raise InputProblem(f"{log}: no such log file")
    except InputProblem as problem:
        print(f"ERROR {problem}", file=sys.stderr)
        return 2
    report = Report(args)
    judge_performance(report, runs)
    judge_functionality(report, runs, logs)
    judge_experience(report, runs)
    issues = [("error", i) for i in report.errors] + [("warning", i) for i in report.warnings] + \
             [("note", i) for i in report.notes]
    truncated = bool(args.max_issues) and len(issues) > args.max_issues
    if truncated:
        issues = issues[:args.max_issues]
    if args.json:
        shown = lambda level: [i for lv, i in issues if lv == level]
        print(json.dumps({
            "tool": TOOL, "schema": SCHEMA, "root": args.runs[0], "files_checked": len(runs) + len(args.log),
            "runs": [{"id": r["id"], "file": str(r["path"]), "policy": r["start"].get("policy"),
                      "seed": r["start"].get("seed"), "result": r["end"]["data"].get("result") if r["end"] else None,
                      "reason": r["end"]["data"].get("reason") if r["end"] else None,
                      "game_s": ((r["end"] or r["events"][-1]).get("game_ms", 0)) / 1000,
                      "deaths": sum(1 for e in r["events"] if e["event"] == "death"),
                      "cells": r["end"]["data"].get("cells") if r["end"] else None} for r in runs],
            "verdicts": report.verdicts,
            "error_count": len(report.errors), "warning_count": len(report.warnings), "note_count": len(report.notes),
            "errors": shown("error"), "warnings": shown("warning"), "notes": shown("note"), "truncated": truncated,
        }, indent=2))
    else:
        print(render_text(report, runs, issues, truncated))
    if report.errors or (args.strict and report.warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
