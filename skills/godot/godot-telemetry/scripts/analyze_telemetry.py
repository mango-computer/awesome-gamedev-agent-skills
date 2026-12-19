#!/usr/bin/env python3
"""Summarise godot-telemetry JSON Lines logs into metrics and findings an agent can act on.

Reads one or more session files (or folders of them) written by the godot-telemetry autoload
(schema version 1, see references/event-schema.md) and reports, per level in funnel order:
starts, completions, completion rate, time to complete, deaths by cause and place, quits and
quits soon after a death, hesitations, frame-time percentiles and hitches, plus game errors,
crashes, economy flows and data problems. Each finding names its evidence.

Exit codes: 0 no errors (warnings allowed unless --strict), 1 errors (malformed or invalid
lines, unsupported schema versions, game errors, crashes) or warnings with --strict, 2 no input
(a path is missing, or no .jsonl file or valid event was found).

Python 3.10+ standard library only; reads files, writes only to stdout.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOOL = "analyze_telemetry"
SCHEMA = 1
FT_EDGES = [8.4, 11.2, 16.8, 20.0, 25.0, 33.4, 50.0, 66.8, 100.0, 250.0, 1000.0]
ENVELOPE = {"v": int, "event": str, "seq": int, "session": str, "run": (str, type(None)), "build": str,
            "ts": str, "t_ms": int, "game_ms": int, "level": (str, type(None)), "data": dict}
# Required data fields of the core events (assets/event-schema.json holds the same list).
REQUIRED = {
    "session_start": ["writer", "platform", "engine", "debug", "locale", "sample_rate", "detail"],
    "session_end": ["reason", "events", "dropped", "errors"],
    "app_foreground": ["background_ms"],
    "run_end": ["result", "run_ms"],
    "level_start": ["attempt"],
    "level_end": ["result", "attempt", "level_ms", "real_ms", "deaths"],
    "checkpoint": ["id", "level_ms"],
    "death": ["cause", "attempt", "level_ms", "since_checkpoint_ms", "checkpoint"],
    "progress": ["step"],
    "economy": ["currency", "delta", "balance", "reason"],
    "hesitation": ["idle_ms", "level_ms", "checkpoint"],
    "setting": ["key", "value"],
    "perf": ["window_ms", "frames", "fps", "ft_p50", "ft_p95", "ft_p99", "ft_max", "ft_worst1", "hitches", "hist"],
    "hitch": ["ms"],
    "error": ["kind", "message", "source"],
}
LEVEL_RESULTS = {"complete", "fail", "quit", "restart"}


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="analyze_telemetry.py",
        description="Summarise godot-telemetry JSONL session logs (schema 1) into per-level funnel, "
                    "death, time, quit, hesitation and frame-time metrics, errors and ranked findings.",
        epilog="Exit codes: 0 no errors, 1 errors (or warnings with --strict), 2 no input.")
    parser.add_argument("paths", nargs="+", metavar="PATH",
                        help="session .jsonl files or folders searched recursively for *.jsonl")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    parser.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    parser.add_argument("--max-findings", type=int, default=50, metavar="N",
                        help="list at most N findings (totals are unchanged; default 50)")
    parser.add_argument("--frame-budget-ms", type=float, default=16.7, metavar="MS",
                        help="frame-time budget for the p95 check (default 16.7 = 60 FPS)")
    parser.add_argument("--min-completion", type=float, default=0.5, metavar="RATE",
                        help="warn when fewer sessions than this finish a level (default 0.5)")
    parser.add_argument("--min-sessions", type=int, default=3, metavar="N",
                        help="sessions a level needs before rate findings apply (default 3)")
    parser.add_argument("--cause-share", type=float, default=0.5, metavar="RATE",
                        help="warn when one cause makes this share of a level's deaths (default 0.5)")
    parser.add_argument("--min-deaths", type=int, default=5, metavar="N",
                        help="deaths a level needs before cause and hotspot findings (default 5)")
    parser.add_argument("--cell", type=float, default=64.0, metavar="UNITS",
                        help="grid cell for death hotspots in world units (default 64; try 2 for 3D metres)")
    parser.add_argument("--checkpoint-gap-s", type=float, default=60.0, metavar="S",
                        help="warn when the median death comes this long after a checkpoint (default 60)")
    parser.add_argument("--quit-after-death-s", type=float, default=30.0, metavar="S",
                        help="a quit this soon after a death counts as a quit after death (default 30)")
    parser.add_argument("--max-hitches-per-min", type=float, default=1.0, metavar="N",
                        help="warn when a level has more hitches per minute of play (default 1)")
    args = parser.parse_args(argv)
    if args.max_findings < 0 or args.cell <= 0:
        parser.error("--max-findings must be >= 0 and --cell > 0")
    return args


def find_files(paths):
    files, missing = [], []
    for raw in paths:
        path = Path(raw)
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(path.rglob("*.jsonl")))
        else:
            missing.append(raw)
    return files, missing


def check_line(record):
    """Return a list of schema problems in one decoded line (empty when it is valid)."""
    if not isinstance(record, dict):
        return ["not a JSON object"]
    problems = []
    for key, kind in ENVELOPE.items():
        if key not in record:
            problems.append(f"missing '{key}'")
        elif not isinstance(record[key], kind) or (kind is int and isinstance(record[key], bool)):
            problems.append(f"'{key}' has the wrong type")
    if problems:
        return problems
    for field in REQUIRED.get(record["event"], []):
        if field not in record["data"]:
            problems.append(f"{record['event']} has no data.{field}")
    if record["event"] == "level_end" and record["data"].get("result") not in LEVEL_RESULTS:
        problems.append(f"level_end result {record['data'].get('result')!r} is not one of {sorted(LEVEL_RESULTS)}")
    if record["event"] == "perf" and len(record["data"].get("hist") or []) != len(FT_EDGES) + 1:
        problems.append(f"perf hist must have {len(FT_EDGES) + 1} buckets")
    return problems


def load(files):
    sessions = defaultdict(dict)        # session -> seq -> record
    problems = {"malformed": [], "invalid": [], "unsupported": [], "duplicates": 0, "lines": 0}
    for path in files:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for number, text in enumerate(handle, 1):
                if not text.strip():
                    continue
                problems["lines"] += 1
                where = f"{path}:{number}"
                try:
                    record = json.loads(text)
                except json.JSONDecodeError as error:
                    problems["malformed"].append(f"{where}: {error.msg}")
                    continue
                if isinstance(record, dict) and isinstance(record.get("v"), int) and record["v"] > SCHEMA:
                    problems["unsupported"].append(f"{where}: schema v{record['v']}")
                    continue
                issues = check_line(record)
                if issues:
                    problems["invalid"].append(f"{where}: {'; '.join(issues)}")
                    continue
                if record["seq"] in sessions[record["session"]]:
                    problems["duplicates"] += 1
                    continue
                sessions[record["session"]][record["seq"]] = record
    return {sid: [events[seq] for seq in sorted(events)] for sid, events in sessions.items()}, problems


def hist_percentile(hist, p, overflow):
    total = sum(hist)
    if not total:
        return None
    rank, seen = math.ceil(p / 100 * total), 0
    for index, count in enumerate(hist):
        seen += count
        if seen >= rank:
            return FT_EDGES[index] if index < len(FT_EDGES) else overflow
    return overflow


def bucket_edge(ms):
    for edge in FT_EDGES:
        if ms <= edge:
            return edge
    return math.inf


def median(values):
    return statistics.median(values) if values else None


def new_level():
    return {"starts": 0, "results": Counter(), "sessions_started": set(), "sessions_completed": set(),
            "first_complete_attempts": [], "complete_ms": [], "deaths": 0, "causes": Counter(),
            "cells": Counter(), "positioned": 0, "since_checkpoint": [], "abandoned": 0,
            "quits_after_death": 0, "hesitations": 0, "idle_ms": [], "hesitation_checkpoints": Counter(),
            "errors": 0, "hist": [0] * (len(FT_EDGES) + 1), "frames": 0, "window_ms": 0, "hitches": 0,
            "ft_max": 0.0, "hitch_compiles": 0, "hitch_events": 0, "first_rank": []}


def analyse(sessions, args):
    levels = defaultdict(new_level)
    steps = defaultdict(lambda: {"sessions": set(), "first_rank": []})
    economy = defaultdict(lambda: {"sources": 0.0, "sinks": 0.0, "reasons": Counter(), "final": []})
    errors = {}
    meta = {"builds": Counter(), "platforms": Counter(), "writers": Counter(), "end_reasons": Counter(),
            "estimated_sessions": 0.0, "play_ms": 0, "dropped": 0, "seq_gaps": 0, "unclean": [],
            "background_end": 0, "crashes": [], "errors_total": 0}
    for sid, events in sessions.items():
        start = next((e for e in events if e["event"] == "session_start"), None)
        rate = (start or {}).get("data", {}).get("sample_rate") or 1.0
        meta["estimated_sessions"] += 1.0 / rate if rate > 0 else 1.0
        meta["builds"][events[0]["build"]] += 1
        if start:
            meta["platforms"][start["data"].get("platform", "?")] += 1
            meta["writers"][start["data"].get("writer", "?")] += 1
        meta["play_ms"] += events[-1]["game_ms"]
        meta["seq_gaps"] += events[-1]["seq"] + 1 - len(events)
        level_rank, step_rank = {}, {}
        active = None                   # level id of the attempt in progress
        last_death_ms = None
        balances = {}
        for event in events:
            name, data, level = event["event"], event["data"], event["level"]
            stats = levels[level] if level else None
            if name == "level_start":
                active, last_death_ms = level, None
                stats["starts"] += 1
                stats["sessions_started"].add(sid)
                level_rank.setdefault(level, len(level_rank))
            elif name == "level_end" and stats is not None:
                result = data["result"]
                stats["results"][result] += 1
                if result == "complete":
                    stats["complete_ms"].append(data["level_ms"])
                    if sid not in stats["sessions_completed"]:
                        stats["first_complete_attempts"].append(data["attempt"])
                    stats["sessions_completed"].add(sid)
                if result == "quit" and last_death_ms is not None and \
                        event["game_ms"] - last_death_ms <= args.quit_after_death_s * 1000:
                    stats["quits_after_death"] += 1
                active = None
            elif name == "death" and stats is not None:
                stats["deaths"] += 1
                stats["causes"][data["cause"]] += 1
                stats["since_checkpoint"].append(data["since_checkpoint_ms"])
                last_death_ms = event["game_ms"]
                pos = data.get("pos")
                if isinstance(pos, list) and len(pos) >= 2 and all(isinstance(c, (int, float)) for c in pos):
                    stats["positioned"] += 1
                    stats["cells"][tuple(math.floor(c / args.cell) * args.cell for c in pos)] += 1
            elif name == "hesitation" and stats is not None:
                stats["hesitations"] += 1
                stats["idle_ms"].append(data["idle_ms"])
                stats["hesitation_checkpoints"][data.get("checkpoint") or "(level start)"] += 1
            elif name == "perf":
                target = stats if stats is not None else levels["(no level)"]
                target["hist"] = [a + b for a, b in zip(target["hist"], data["hist"])]
                target["frames"] += data["frames"]
                target["window_ms"] += data["window_ms"]
                target["hitches"] += data["hitches"]
                target["ft_max"] = max(target["ft_max"], data["ft_max"] or 0.0)
            elif name == "hitch":
                target = stats if stats is not None else levels["(no level)"]
                target["hitch_events"] += 1
                target["hitch_compiles"] += 1 if (data.get("compiles") or 0) > 0 else 0
            elif name == "progress":
                step_rank.setdefault(data["step"], len(step_rank))
                steps[data["step"]]["sessions"].add(sid)
            elif name == "economy":
                flow = economy[data["currency"]]
                delta = data["delta"] or 0.0
                flow["sources" if delta >= 0 else "sinks"] += abs(delta)
                flow["reasons"][data["reason"]] += delta
                balances[data["currency"]] = data["balance"]
            elif name == "error":
                key = (data["kind"], data["message"], data["source"])
                entry = errors.setdefault(key, {"kind": key[0], "message": key[1], "source": key[2],
                                                "count": 0, "sessions": set(), "builds": set(), "levels": set()})
                entry["count"] += 1
                entry["sessions"].add(sid)
                entry["builds"].add(event["build"])
                if level:
                    entry["levels"].add(level)
                    stats["errors"] += 1
            elif name == "session_end":
                meta["end_reasons"][data["reason"]] += 1
                meta["dropped"] += data["dropped"]
                meta["errors_total"] += data["errors"]
                if data["reason"] == "crash":
                    meta["crashes"].append(sid)
        last = events[-1]
        if last["event"] != "session_end":
            if last["event"] == "app_background":
                meta["background_end"] += 1
            else:
                meta["unclean"].append(sid)
        if active is not None:          # the session ended inside a level
            levels[active]["abandoned"] += 1
            if last_death_ms is not None and last["game_ms"] - last_death_ms <= args.quit_after_death_s * 1000:
                levels[active]["quits_after_death"] += 1
        for level, rank in level_rank.items():
            levels[level]["first_rank"].append(rank)
        for step, rank in step_rank.items():
            steps[step]["first_rank"].append(rank)
        for currency, balance in balances.items():
            economy[currency]["final"].append(balance)
    return levels, steps, economy, errors, meta


def level_report(name, stats):
    started, completed = len(stats["sessions_started"]), len(stats["sessions_completed"])
    quits = stats["results"]["quit"] + stats["abandoned"]
    overflow = stats["ft_max"] or None
    minutes = stats["window_ms"] / 60000
    return {
        "level": name,
        "sessions_started": started,
        "sessions_completed": completed,
        "completion_rate": round(completed / started, 3) if started else None,
        "starts": stats["starts"],
        "results": dict(stats["results"]),
        "ended_inside": stats["abandoned"],
        "quits": quits,
        "quits_after_death": stats["quits_after_death"],
        "median_attempts_to_complete": median(stats["first_complete_attempts"]),
        "median_complete_ms": median(stats["complete_ms"]),
        "p90_complete_ms": sorted(stats["complete_ms"])[math.ceil(0.9 * len(stats["complete_ms"])) - 1]
        if stats["complete_ms"] else None,
        "deaths": stats["deaths"],
        "deaths_per_start": round(stats["deaths"] / stats["starts"], 2) if stats["starts"] else None,
        "death_causes": [{"cause": c, "count": n, "share": round(n / stats["deaths"], 3)}
                         for c, n in stats["causes"].most_common(5)],
        "death_hotspots": [{"cell": list(cell), "count": n, "share": round(n / stats["positioned"], 3)}
                           for cell, n in stats["cells"].most_common(3)],
        "median_since_checkpoint_ms": median(stats["since_checkpoint"]),
        "hesitations": stats["hesitations"],
        "median_idle_ms": median(stats["idle_ms"]),
        "hesitation_checkpoints": dict(stats["hesitation_checkpoints"].most_common(3)),
        "errors": stats["errors"],
        "perf": {
            "frames": stats["frames"],
            "play_s": round(stats["window_ms"] / 1000, 1),
            "ft_p50_ms": hist_percentile(stats["hist"], 50, overflow),
            "ft_p95_ms": hist_percentile(stats["hist"], 95, overflow),
            "ft_p99_ms": hist_percentile(stats["hist"], 99, overflow),
            "ft_max_ms": stats["ft_max"] if stats["frames"] else None,
            "hitches": stats["hitches"],
            "hitches_per_min": round(stats["hitches"] / minutes, 2) if minutes else None,
            "hitches_with_compiles": stats["hitch_compiles"],
            "hist": stats["hist"],
        },
    }


def finding(severity, code, level, message, evidence, hint):
    return {"severity": severity, "code": code, "level": level, "message": message,
            "evidence": evidence, "hint": hint}


def level_findings(report, args):
    found, name = [], report["level"]
    started = report["sessions_started"]
    if started >= args.min_sessions and report["completion_rate"] is not None \
            and report["completion_rate"] < args.min_completion:
        found.append(finding("warning", "low_completion", name,
                             f"{report['sessions_completed']} of {started} sessions completed {name} "
                             f"({report['completion_rate']:.0%})",
                             {"sessions_started": started, "sessions_completed": report["sessions_completed"],
                              "deaths_per_start": report["deaths_per_start"]},
                             "look at the top death cause and hotspot; ease that section or add a checkpoint"))
    if report["deaths"] >= args.min_deaths and report["death_causes"]:
        top = report["death_causes"][0]
        if top["share"] >= args.cause_share:
            found.append(finding("warning", "dominant_death_cause", name,
                                 f"{top['cause']} causes {top['share']:.0%} of {report['deaths']} deaths in {name}",
                                 {"causes": report["death_causes"]},
                                 "tune that hazard or enemy (damage, telegraphing, placement) before anything else"))
        if report["death_hotspots"] and report["death_hotspots"][0]["share"] >= 0.25:
            spot = report["death_hotspots"][0]
            found.append(finding("warning", "death_hotspot", name,
                                 f"{spot['share']:.0%} of positioned deaths in {name} happen in the "
                                 f"{args.cell:g}-unit cell at {spot['cell']}",
                                 {"hotspots": report["death_hotspots"]},
                                 "open the level at that position; check readability, spacing and difficulty spike"))
    gap = report["median_since_checkpoint_ms"]
    if report["deaths"] >= args.min_deaths and gap is not None and gap > args.checkpoint_gap_s * 1000:
        found.append(finding("warning", "long_checkpoint_gap", name,
                             f"the median death in {name} comes {gap / 1000:.0f} s after the last checkpoint",
                             {"median_since_checkpoint_ms": gap},
                             "add a checkpoint before the hard part so a retry does not replay a long stretch"))
    if report["quits"] >= 2 and report["quits_after_death"] / report["quits"] >= 0.3:
        found.append(finding("warning", "quit_after_death", name,
                             f"{report['quits_after_death']} of {report['quits']} quits in {name} came within "
                             f"{args.quit_after_death_s:g} s of a death",
                             {"quits": report["quits"], "quits_after_death": report["quits_after_death"],
                              "death_causes": report["death_causes"][:3]},
                             "the death that precedes the quit feels unfair or costly; check its cause and the respawn cost"))
    if report["starts"] >= args.min_sessions and report["hesitations"] / report["starts"] >= 0.5:
        found.append(finding("warning", "hesitation", name,
                             f"{report['hesitations']} hesitations in {report['starts']} attempts of {name}",
                             {"median_idle_ms": report["median_idle_ms"],
                              "after_checkpoint": report["hesitation_checkpoints"]},
                             "players stop with no input there: check signposting, goals and UI prompts"))
    perf = report["perf"]
    p95 = perf["ft_p95_ms"]
    if p95 is not None and p95 > bucket_edge(args.frame_budget_ms):
        found.append(finding("warning", "frame_budget", name,
                             f"p95 frame time in {name} is up to {p95:g} ms, over the {args.frame_budget_ms:g} ms budget",
                             {k: perf[k] for k in ("frames", "ft_p50_ms", "ft_p95_ms", "ft_p99_ms", "ft_max_ms")},
                             "profile this level (performance-optimization; godot-android-performance on phones)"))
    if perf["hitches_per_min"] is not None and perf["hitches_per_min"] > args.max_hitches_per_min:
        found.append(finding("warning", "hitches", name,
                             f"{perf['hitches']} hitches in {perf['play_s']:g} s of {name} "
                             f"({perf['hitches_per_min']:g}/min)",
                             {k: perf[k] for k in ("hitches", "hitches_per_min", "hitches_with_compiles", "ft_max_ms")},
                             "hitches with compiles > 0 point at shader/pipeline compilation; others at loading or GC"))
    return found


def build_report(files, sessions, problems, args):
    levels, steps, economy, errors, meta = analyse(sessions, args)
    order = sorted((name for name in levels if name != "(no level)"),
                   key=lambda name: (median(levels[name]["first_rank"]) if levels[name]["first_rank"] else math.inf, name))
    if "(no level)" in levels and levels["(no level)"]["frames"]:
        order.append("(no level)")
    reports = [level_report(name, levels[name]) for name in order]
    findings = []
    for message, code in ((problems["malformed"], "malformed_lines"), (problems["invalid"], "invalid_events"),
                          (problems["unsupported"], "unsupported_version")):
        if message:
            findings.append(finding("error", code, None, f"{len(message)} line(s): {message[0]}",
                                    {"lines": message[:10]},
                                    "fix the writer or update this reader; skipped lines are not in the metrics"))
    for entry in sorted(errors.values(), key=lambda e: -e["count"])[:10]:
        findings.append(finding("error", "game_error", sorted(entry["levels"])[0] if entry["levels"] else None,
                                f"{entry['kind']} at {entry['source']}: {entry['message']} "
                                f"(x{entry['count']} in {len(entry['sessions'])} session(s))",
                                {"count": entry["count"], "sessions": len(entry["sessions"]),
                                 "builds": sorted(entry["builds"]), "levels": sorted(entry["levels"])},
                                "reproduce it with a test (godot-dev-cycle) and fix the script"))
    if meta["crashes"]:
        findings.append(finding("error", "crash", None, f"{len(meta['crashes'])} session(s) ended in the crash handler",
                                {"sessions": meta["crashes"][:10]}, "read the engine log of that build"))
    if meta["unclean"]:
        findings.append(finding("warning", "unclean_end", None,
                                f"{len(meta['unclean'])} session(s) have no session_end: crash, kill or editor stop",
                                {"sessions": meta["unclean"][:10]},
                                "if these are players, look for a crash; stops from the editor also end this way"))
    if meta["dropped"]:
        findings.append(finding("warning", "dropped_events", None,
                                f"{meta['dropped']} event(s) were refused by the session size cap",
                                {"dropped": meta["dropped"]}, "record less (detail level, sampling) or raise the cap"))
    if meta["seq_gaps"]:
        findings.append(finding("warning", "lost_lines", None, f"{meta['seq_gaps']} line(s) missing from seq order (lost, or skipped as bad lines)",
                                {"missing": meta["seq_gaps"]}, "lines were lost after a crash or a partial copy"))
    for report in reports:
        findings.extend(level_findings(report, args))
    rank = {"error": 0, "warning": 1}
    findings.sort(key=lambda f: rank[f["severity"]])
    all_frames = [0] * (len(FT_EDGES) + 1)
    frames = 0
    for stats in levels.values():
        all_frames = [a + b for a, b in zip(all_frames, stats["hist"])]
        frames += stats["frames"]
    overflow = max((s["ft_max"] for s in levels.values()), default=None) or None
    funnel, previous = [], None
    for report in reports:
        if report["level"] == "(no level)":
            continue
        reached = report["sessions_started"]
        funnel.append({"level": report["level"], "sessions_started": reached,
                       "sessions_completed": report["sessions_completed"],
                       "kept_from_previous": round(reached / previous, 3) if previous else None})
        previous = report["sessions_completed"] or None
    step_list = sorted(steps, key=lambda s: (median(steps[s]["first_rank"]), s))
    error_count = sum(1 for f in findings if f["severity"] == "error")
    warning_count = len(findings) - error_count
    return {
        "tool": TOOL,
        "schema": SCHEMA,
        "files": len(files),
        "lines": problems["lines"],
        "events": sum(len(events) for events in sessions.values()),
        "malformed": len(problems["malformed"]),
        "invalid": len(problems["invalid"]),
        "unsupported": len(problems["unsupported"]),
        "duplicates": problems["duplicates"],
        "sessions": {
            "count": len(sessions),
            "estimated": round(meta["estimated_sessions"], 1),
            "builds": dict(meta["builds"]),
            "platforms": dict(meta["platforms"]),
            "writers": dict(meta["writers"]),
            "end_reasons": dict(meta["end_reasons"]),
            "ended_in_background": meta["background_end"],
            "unclean": len(meta["unclean"]),
            "play_s": round(meta["play_ms"] / 1000, 1),
        },
        "funnel": funnel,
        "progress": [{"step": s, "sessions": len(steps[s]["sessions"])} for s in step_list],
        "levels": reports,
        "economy": {c: {"sources": round(f["sources"], 2), "sinks": round(f["sinks"], 2),
                        "net_by_reason": {r: round(v, 2) for r, v in f["reasons"].most_common()},
                        "median_final_balance": median(f["final"])} for c, f in sorted(economy.items())},
        "errors": {"total": max(meta["errors_total"], sum(e["count"] for e in errors.values())),
                   "unique": [{"kind": e["kind"], "message": e["message"], "source": e["source"],
                               "count": e["count"], "sessions": len(e["sessions"])}
                              for e in sorted(errors.values(), key=lambda e: -e["count"])]},
        "perf": {"frames": frames,
                 "ft_p50_ms": hist_percentile(all_frames, 50, overflow),
                 "ft_p95_ms": hist_percentile(all_frames, 95, overflow),
                 "ft_p99_ms": hist_percentile(all_frames, 99, overflow),
                 "hitches": sum(s["hitches"] for s in levels.values())},
        "error_count": error_count,
        "warning_count": warning_count,
        "findings": findings[:args.max_findings],
        "truncated": len(findings) > args.max_findings,
    }


def fmt_ms(value):
    if value is None:
        return "-"
    seconds = value / 1000
    return f"{int(seconds // 60)}m{seconds % 60:04.1f}s" if seconds >= 60 else f"{seconds:.1f}s"


def print_text(report):
    s = report["sessions"]
    print(f"Telemetry: {s['count']} session(s) (estimated {s['estimated']:g}), {report['events']} events "
          f"in {report['files']} file(s), {s['play_s']:g} s of play; builds {s['builds']}; platforms {s['platforms']}")
    print(f"Ends: {s['end_reasons']}, in background {s['ended_in_background']}, unclean {s['unclean']}")
    if report["levels"]:
        print("Levels (funnel order):")
    for lv in report["levels"]:
        if lv["level"] == "(no level)":
            continue
        rate = f"{lv['completion_rate']:.0%}" if lv["completion_rate"] is not None else "-"
        cause = lv["death_causes"][0] if lv["death_causes"] else None
        top = f" top {cause['cause']} {cause['share']:.0%}" if cause else ""
        p95 = lv["perf"]["ft_p95_ms"]
        print(f"  {lv['level']}: completed {lv['sessions_completed']}/{lv['sessions_started']} ({rate}), "
              f"median {fmt_ms(lv['median_complete_ms'])}, deaths {lv['deaths']}{top}, quits {lv['quits']} "
              f"({lv['quits_after_death']} after death), hesitations {lv['hesitations']}, "
              f"p95 {'-' if p95 is None else f'<= {p95:g} ms'}, hitches {lv['perf']['hitches']}")
    if report["progress"]:
        print("Progress: " + ", ".join(f"{p['step']} {p['sessions']}" for p in report["progress"]))
    for currency, flow in report["economy"].items():
        print(f"Economy {currency}: sources {flow['sources']:g}, sinks {flow['sinks']:g}, "
              f"median final balance {flow['median_final_balance']}")
    perf = report["perf"]
    if perf["frames"]:
        print(f"Performance: {perf['frames']} frames, p50 <= {perf['ft_p50_ms']:g} ms, p95 <= {perf['ft_p95_ms']:g} ms, "
              f"p99 <= {perf['ft_p99_ms']:g} ms, hitches {perf['hitches']}")
    print(f"Errors: {report['errors']['total']} total, {len(report['errors']['unique'])} unique logged")
    for f in report["findings"]:
        print(f"{f['severity'].upper()} {f['level'] or '-'}: {f['code']}: {f['message']}")
        print(f"  fix: {f['hint']}")
    if report["truncated"]:
        print("(more findings not shown; raise --max-findings)")
    print(f"Summary: {report['error_count']} error(s), {report['warning_count']} warning(s), "
          f"{report['malformed']} malformed, {report['invalid']} invalid, {report['unsupported']} unsupported line(s)")


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    files, missing = find_files(args.paths)
    if missing or not files:
        reason = f"path not found: {', '.join(missing)}" if missing else "no .jsonl files found"
        if args.json:
            print(json.dumps({"tool": TOOL, "schema": SCHEMA, "error": reason}))
        else:
            print(f"ERROR: {reason}", file=sys.stderr)
        return 2
    sessions, problems = load(files)
    if not sessions:
        reason = f"no valid schema-{SCHEMA} events in {len(files)} file(s)"
        if args.json:
            print(json.dumps({"tool": TOOL, "schema": SCHEMA, "error": reason, "malformed": problems["malformed"][:10],
                              "invalid": problems["invalid"][:10], "unsupported": problems["unsupported"][:10]}))
        else:
            print(f"ERROR: {reason}", file=sys.stderr)
            for line in (problems["malformed"] + problems["invalid"] + problems["unsupported"])[:10]:
                print(f"  {line}", file=sys.stderr)
        return 2
    report = build_report(files, sessions, problems, args)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_text(report)
    if report["error_count"] or (args.strict and report["warning_count"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
