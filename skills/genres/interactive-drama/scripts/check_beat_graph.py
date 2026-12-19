#!/usr/bin/env python3
"""Walk every branch of an interactive-drama beat graph (*.beats.json) and report broken flow.

The beat graph is the JSON format from the interactive-drama skill: "start", "vars" (the story
state with its starting values), optional "endings", and "beats", where each beat leaves by
exactly one of "next", "choices" (optionally timed, with a "default"), "qte" (a "success" and a
"fail" edge), "branch" (the first edge whose "if" holds) or "ending". Edges carry "if"
conditions ([var, op, value] triples, all must hold) and "set"/"add" consequences.

The checker plays the story the way the game does: from the start state it follows every
available edge, applying each consequence, and remembers each (beat, state) pair it has seen.
That finds what a read of the file cannot:

  errors    a target or variable that does not exist; a state where no choice is offered, no
            branch matches or a timer's default is not on offer (the player is stuck); a state
            from which no ending can be reached; a declared ending that no play reaches.
  warnings  beats no play reaches; choices never offered and branch edges never taken; flags
            that are written but never read (a consequence that never shows up) or read but
            never written; a QTE whose failure changes nothing; the state limit being hit.
  notes     per file: beats and endings covered, and per ending the number of distinct routes
            and the shortest one (the choices to make), for route tests and QA.

Exit codes: 0 = no errors (and no warnings with --strict), 1 = errors, or warnings with
--strict, 2 = target missing or no *.beats.json in it. Standard library only; no network.
"""
from __future__ import annotations

import argparse
import json
import math
import operator
import re
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path

TOOL = "check_beat_graph"
SCHEMA = 1
EXITS = ("next", "choices", "qte", "branch", "ending")
OPS = {"==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le,
       ">": operator.gt, ">=": operator.ge}
DEFAULT_MAX_STATES = 100_000


@dataclass
class Issue:
    severity: str  # "error", "warning" or "note"
    code: str
    file: str
    line: int | None
    message: str
    fix: str

    def as_dict(self) -> dict:
        return {"code": self.code, "file": self.file, "line": self.line,
                "message": self.message, "fix": self.fix}


class Story:
    """One beat graph file: schema checks, then the state walk."""

    def __init__(self, path: Path, rel: str, max_states: int) -> None:
        self.path = path
        self.rel = rel
        self.max_states = max_states
        self.issues: list[Issue] = []
        self.text = ""
        self.coverage: dict = {"file": rel}

    # ------------------------------------------------------------------ reporting
    def add(self, severity: str, code: str, message: str, fix: str, beat: str | None = None) -> None:
        self.issues.append(Issue(severity, code, self.rel, self.line_of(beat), message, fix))

    def line_of(self, beat: str | None) -> int | None:
        if not self.text:
            return None
        key = beat if beat is not None else "start"
        match = re.search(r'"' + re.escape(key) + r'"\s*:', self.text)
        return self.text.count("\n", 0, match.start()) + 1 if match else None

    # ------------------------------------------------------------------ schema
    def load(self) -> bool:
        try:
            self.text = self.path.read_text(encoding="utf-8")
            data = json.loads(self.text)
        except (OSError, UnicodeDecodeError) as error:
            self.add("error", "unreadable", f"cannot read the file: {error}", "save it as UTF-8 text")
            return False
        except json.JSONDecodeError as error:
            self.issues.append(Issue("error", "json", self.rel, error.lineno, f"invalid JSON: {error.msg}",
                                     "fix the syntax; a trailing comma is the usual cause"))
            return False
        if not isinstance(data, dict):
            self.add("error", "schema", "the file is not a JSON object", "start from the beat graph template")
            return False
        self.data = data
        ok = True
        vars_ = data.get("vars", {})
        if not isinstance(vars_, dict) or any(not is_value(v) for v in vars_.values()):
            self.add("error", "schema", "'vars' must map names to true/false or numbers",
                     'declare every flag and counter with its start value: "vars": {"trust": 0}', "vars")
            vars_, ok = {}, False
        self.vars: dict = vars_
        beats = data.get("beats")
        if not isinstance(beats, dict) or not beats or any(not isinstance(b, dict) for b in beats.values()):
            self.add("error", "schema", "'beats' must be a non-empty object of beat objects",
                     'add "beats": {"first_beat": {...}}', "beats")
            return False
        self.beats: dict = beats
        endings = data.get("endings")
        if endings is not None and (not isinstance(endings, list) or not all(isinstance(e, str) for e in endings)):
            self.add("error", "schema", "'endings' must be a list of ending ids", '"endings": ["escape", "caught"]',
                     "endings")
            endings, ok = None, False
        self.endings: list[str] | None = endings
        start = data.get("start")
        if not isinstance(start, str) or start not in beats:
            self.add("error", "missing-target", f"start beat {start!r} is not in 'beats'",
                     "set 'start' to the id of the first beat")
            ok = False
        self.start = start
        self.edges: dict[str, list[dict]] = {}
        self.reads: set[str] = set()
        self.writes: set[str] = set()
        for beat_id, beat in beats.items():
            edges = self.check_beat(beat_id, beat)
            if edges is None:
                ok = False
            else:
                self.edges[beat_id] = edges
        return ok

    def check_beat(self, beat_id: str, beat: dict) -> list[dict] | None:
        exits = [key for key in EXITS if key in beat]
        if len(exits) != 1:
            found = ", ".join(exits) if exits else "none"
            self.add("error", "schema", f"beat '{beat_id}' needs exactly one of {', '.join(EXITS)} (found {found})",
                     "give every beat one way out; an ending beat has \"ending\": \"id\"", beat_id)
            return None
        kind = exits[0]
        value = beat[kind]
        edges: list[dict] = []
        if kind == "ending":
            if not isinstance(value, str) or not value:
                self.add("error", "schema", f"beat '{beat_id}': 'ending' must be an ending id", '"ending": "escape"',
                         beat_id)
                return None
            if self.endings is not None and value not in self.endings:
                self.add("warning", "undeclared-ending", f"beat '{beat_id}' ends with '{value}', which is not in "
                         "'endings'", "add it to 'endings' so the checker can tell when it becomes unreachable",
                         beat_id)
            return edges
        if kind == "next":
            edges = [{"id": "next", "to": value}]
        elif kind in ("choices", "branch"):
            if not isinstance(value, list) or not value or not all(isinstance(e, dict) for e in value):
                self.add("error", "schema", f"beat '{beat_id}': '{kind}' must be a non-empty list of edges",
                         'each edge is {"id": "...", "to": "beat"}', beat_id)
                return None
            edges = value
        else:  # qte
            if not isinstance(value, dict) or not all(isinstance(value.get(k), dict) for k in ("success", "fail")):
                self.add("error", "schema", f"beat '{beat_id}': a QTE needs both a 'success' and a 'fail' edge",
                         "failing must move the story on: give 'fail' its own target or consequence", beat_id)
                return None
            edges = [dict(value["success"], id="success"), dict(value["fail"], id="fail")]
        seen_ids: set = set()
        ok = True
        for edge in edges:
            edge_id = edge.get("id")
            if not isinstance(edge_id, str) or not edge_id or edge_id in seen_ids:
                self.add("error", "schema", f"beat '{beat_id}': every edge needs an 'id' unique in its beat "
                         f"(got {edge_id!r})", "give each choice and branch edge a short id", beat_id)
                ok = False
            seen_ids.add(edge_id)
            to = edge.get("to")
            if not isinstance(to, str) or to not in self.beats:
                self.add("error", "missing-target", f"beat '{beat_id}', edge '{edge_id}' goes to {to!r}, which is "
                         "not a beat", "fix the id or add the beat", beat_id)
                ok = False
            ok = self.check_edge_logic(beat_id, edge) and ok
        if kind == "choices" and "timer" in beat:
            timer, default = beat.get("timer"), beat.get("default")
            if not is_number(timer) or timer <= 0:
                self.add("error", "schema", f"beat '{beat_id}': 'timer' must be a number of seconds above 0",
                         '"timer": 6', beat_id)
                ok = False
            if default not in seen_ids:
                self.add("error", "schema", f"beat '{beat_id}' is timed but its 'default' {default!r} is not one "
                         "of its choices", "name the choice taken when time runs out (often silence or "
                         "hesitation)", beat_id)
                ok = False
        if kind == "qte" and ok:
            success, fail = edges
            if fail["to"] == success["to"] and not fail.get("set") and not fail.get("add"):
                self.add("warning", "qte-no-consequence", f"beat '{beat_id}': failing the QTE changes nothing",
                         "give 'fail' a consequence (a flag, a counter, another beat) so the outcome matters",
                         beat_id)
        return edges if ok else None

    def check_edge_logic(self, beat_id: str, edge: dict) -> bool:
        ok = True
        where = f"beat '{beat_id}', edge '{edge.get('id')}'"
        conditions = edge.get("if", [])
        if not isinstance(conditions, list):
            conditions, ok = [], False
            self.add("error", "schema", f"{where}: 'if' must be a list of [var, op, value]",
                     '"if": [["trust", ">=", 2]]', beat_id)
        for condition in conditions:
            if not (isinstance(condition, list) and len(condition) == 3 and isinstance(condition[0], str)
                    and condition[1] in OPS and is_value(condition[2])):
                self.add("error", "schema", f"{where}: bad condition {condition!r}",
                         "use [var, op, value] with op one of " + " ".join(OPS), beat_id)
                ok = False
                continue
            name, op, value = condition
            self.reads.add(name)
            if not self.declared(name, where, beat_id):
                ok = False
            elif isinstance(self.vars[name], bool) != isinstance(value, bool) or (
                    isinstance(value, bool) and op not in ("==", "!=")):
                self.add("error", "schema", f"{where}: condition {condition!r} does not fit '{name}' "
                         f"(starts as {json.dumps(self.vars[name])})",
                         "compare flags with == or != true/false, and counters with numbers", beat_id)
                ok = False
        for key in ("set", "add"):
            effects = edge.get(key, {})
            if not isinstance(effects, dict):
                self.add("error", "schema", f"{where}: '{key}' must be an object", f'"{key}": {{"trust": 1}}', beat_id)
                ok = False
                continue
            for name, value in effects.items():
                self.writes.add(name)
                if not self.declared(name, where, beat_id):
                    ok = False
                elif key == "set" and (isinstance(self.vars[name], bool) != isinstance(value, bool)
                                       or not is_value(value)):
                    self.add("error", "schema", f"{where}: sets '{name}' to {json.dumps(value)}, another type than "
                             f"its start value {json.dumps(self.vars[name])}", "keep each variable one type",
                             beat_id)
                    ok = False
                elif key == "add" and (isinstance(self.vars[name], bool) or not is_number(value)):
                    self.add("error", "schema", f"{where}: 'add' needs a counter and a number, got '{name}' += "
                             f"{json.dumps(value)}", "use 'set' for flags", beat_id)
                    ok = False
        return ok

    def declared(self, name: str, where: str, beat_id: str) -> bool:
        if name in self.vars:
            return True
        self.add("error", "undeclared-var", f"{where} uses '{name}', which is not in 'vars'",
                 f'declare it with its start value in "vars" (a typo here would never match)', beat_id)
        return False

    # ------------------------------------------------------------------ walk
    def holds(self, state: dict, edge: dict) -> bool:
        return all(OPS[op](state[name], value) for name, op, value in edge.get("if", []))

    def follow(self, state: dict, edge: dict) -> dict:
        state = dict(state)
        state.update(edge.get("set", {}))
        for name, delta in edge.get("add", {}).items():
            state[name] = state[name] + delta
        return state

    def outgoing(self, beat_id: str, state: dict) -> list[dict]:
        beat = self.beats[beat_id]
        edges = self.edges[beat_id]
        if "branch" in beat:
            return next(([edge] for edge in edges if self.holds(state, edge)), [])
        return [edge for edge in edges if self.holds(state, edge)]

    def walk(self) -> None:
        names = sorted(self.vars)

        def key(beat_id: str, state: dict) -> tuple:
            return (beat_id, tuple(state[n] for n in names))

        start = key(self.start, dict(self.vars))
        states = {start: dict(self.vars)}
        parent: dict[tuple, tuple | None] = {start: None}
        succ: dict[tuple, list[tuple[str, tuple]]] = {}
        offered: set[tuple[str, str]] = set()
        visited_beats: set[str] = set()
        reached: dict[str, list[tuple]] = {}
        stuck: list[tuple[tuple, str]] = []
        queue = deque([start])
        hit_limit = False
        while queue:
            node = queue.popleft()
            beat_id = node[0]
            state = states[node]
            beat = self.beats[beat_id]
            visited_beats.add(beat_id)
            if "ending" in beat:
                reached.setdefault(beat["ending"], []).append(node)
                succ[node] = []
                continue
            edges = self.outgoing(beat_id, state)
            if "timer" in beat and not any(e["id"] == beat["default"] for e in edges):
                stuck.append((node, f"the timer of '{beat_id}' runs out but its default '{beat['default']}' is "
                                    "not offered here"))
            if not edges:
                what = "no branch edge matches" if "branch" in beat else "no choice is offered"
                stuck.append((node, f"'{beat_id}' is a dead end here: {what}"))
            succ[node] = []
            for edge in edges:
                offered.add((beat_id, edge["id"]))
                after = self.follow(state, edge)
                child = key(edge["to"], after)
                succ[node].append((edge["id"], child))
                if child not in states:
                    if len(states) >= self.max_states:
                        hit_limit = True
                        continue
                    states[child] = after
                    parent[child] = (node, edge["id"])
                    queue.append(child)

        def route(node: tuple) -> str:
            steps = []
            while parent[node] is not None:
                prev, edge_id = parent[node]
                if edge_id != "next" and "branch" not in self.beats[prev[0]]:
                    steps.append(f"{prev[0]}:{edge_id}")
                node = prev
            return " > ".join(reversed(steps)) or "(no choices)"

        for node, message in stuck:
            self.add("error", "stuck", f"{message} (route: {route(node)})",
                     "add an unconditional choice or a final branch edge without 'if'", node[0])
        self.coverage.update(states=len(states), beats=len(self.beats), beats_reached=len(visited_beats),
                             state_limit_hit=hit_limit)
        if hit_limit:
            self.add("warning", "state-limit", f"stopped after {self.max_states} states; reachability results "
                     "are left out", "raise --max-states, or cap the counter a loop keeps adding to")
            return
        # Which states can still finish? Walk backwards from every ending state.
        preds: dict[tuple, list[tuple]] = {}
        for node, children in succ.items():
            for _, child in children:
                preds.setdefault(child, []).append(node)
        can_finish = {n for nodes in reached.values() for n in nodes}
        frontier = deque(can_finish)
        while frontier:
            for prev in preds.get(frontier.popleft(), []):
                if prev not in can_finish:
                    can_finish.add(prev)
                    frontier.append(prev)
        stuck_nodes = {node for node, _ in stuck}
        trapped = [n for n in states if n not in can_finish and n not in stuck_nodes
                   and not any(c in stuck_nodes for _, c in succ.get(n, []))]
        if trapped:
            first = min(trapped, key=lambda n: len(route(n)))
            self.add("error", "no-way-out", f"{len(trapped)} state(s) can never reach an ending, e.g. at "
                     f"'{first[0]}' (route: {route(first)})", "give the loop an exit that its own choices unlock",
                     first[0])
        for beat_id in self.beats:
            if beat_id not in visited_beats:
                self.add("warning", "unreachable-beat", f"beat '{beat_id}' is never reached",
                         "link it from an edge, loosen the conditions in front of it, or delete it", beat_id)
                continue
            beat = self.beats[beat_id]
            for edge in self.edges[beat_id]:
                if (beat_id, edge["id"]) in offered:
                    continue
                if "branch" in beat:
                    self.add("warning", "dead-branch", f"beat '{beat_id}': branch edge '{edge['id']}' is never "
                             "taken", "an earlier edge always matches first, or its condition never holds", beat_id)
                elif "choices" in beat:
                    self.add("warning", "dead-choice", f"beat '{beat_id}': choice '{edge['id']}' is never offered",
                             "no play meets its condition; check the thresholds against what the story can give",
                             beat_id)
        for ending in self.endings or []:
            if ending not in reached:
                self.add("error", "ending-unreached", f"ending '{ending}' is never reached",
                         "check the conditions on the way to it against the values the choices can produce")
        for name in sorted(self.vars):
            if name in self.writes and name not in self.reads:
                self.add("warning", "unread-var", f"'{name}' is changed but no condition reads it: a consequence "
                         "that never shows up", "read it in a later branch, choice or line variant (or in game code "
                         "and ignore this)", "vars")
            elif name in self.reads and name not in self.writes:
                self.add("warning", "unwritten-var", f"'{name}' is read but never changed, so its conditions "
                         "never change", "set it on the edge that should cause it", "vars")
        self.coverage.update(endings_reached=sorted(reached), endings=sorted(set(self.endings or []) | set(reached)))
        counts = count_routes(start, succ, can_finish)
        self.coverage["routes"] = {}
        for ending, nodes in sorted(reached.items()):
            total = sum(counts.get(n, 0) for n in nodes) if counts is not None else None
            self.coverage["routes"][ending] = total
            shortest = min(nodes, key=lambda n: len(route(n)))
            amount = f"{total} route(s)" if total is not None else "unbounded routes (a loop changes nothing)"
            self.add("note", "ending", f"ending '{ending}': {amount}; shortest: {route(shortest)}",
                     "use the shortest route as a route test", self.beat_of_ending(ending))
        self.add("note", "coverage", f"{len(visited_beats)}/{len(self.beats)} beats and {len(reached)}/"
                 f"{len(self.coverage['endings'])} endings reached across {len(states)} states", "none needed")

    def beat_of_ending(self, ending: str) -> str | None:
        return next((b for b, beat in self.beats.items() if beat.get("ending") == ending), None)


def count_routes(start: tuple, succ: dict, can_finish: set) -> dict | None:
    """Routes from the start to each state that can finish; None when a loop makes them unbounded."""
    indegree = {node: 0 for node in can_finish}
    for node in can_finish:
        for _, child in succ.get(node, []):
            if child in can_finish:
                indegree[child] += 1
    routes = {node: 0 for node in can_finish}
    if start in routes:
        routes[start] = 1
    ready = deque(node for node, degree in indegree.items() if degree == 0)
    done = 0
    while ready:
        node = ready.popleft()
        done += 1
        for _, child in succ.get(node, []):
            if child in can_finish:
                routes[child] += routes[node]
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
    return routes if done == len(can_finish) else None


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_value(value) -> bool:
    return isinstance(value, bool) or is_number(value)


def display_text(value: str) -> str:
    return value.encode("utf-8", "backslashreplace").decode("utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_beat_graph.py",
        description=("Read-only walk of every branch of an interactive-drama beat graph (*.beats.json): "
                     "dead ends, unreachable beats, endings never reached, loops with no way out, "
                     "flags never read, plus route counts and the shortest route to each ending."),
        epilog=("example:\n"
                "  python3 scripts/check_beat_graph.py story/night_ferry.beats.json\n"
                "  python3 scripts/check_beat_graph.py path/to/godot_project --json --max-issues 20\n\n"
                "exit codes: 0 no errors, 1 errors found (or warnings with --strict), "
                "2 target missing or no *.beats.json found"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("target", metavar="TARGET", help="a .beats.json file, or a folder searched for *.beats.json")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    parser.add_argument("--strict", action="store_true", help="exit 1 when there are warnings too")
    parser.add_argument("--max-issues", type=int, default=50, metavar="N",
                        help="print at most N issues, errors first, notes last (default: 50; 0 = no limit)")
    parser.add_argument("--max-states", type=int, default=DEFAULT_MAX_STATES, metavar="N",
                        help=f"stop the walk after N distinct (beat, state) pairs (default: {DEFAULT_MAX_STATES})")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.max_issues < 0 or args.max_states < 1:
        parser.error("--max-issues must be 0 or more and --max-states 1 or more")
    target = Path(args.target).expanduser()
    if target.is_file():
        root, files = target.parent.resolve(), [target.resolve()]
    elif target.is_dir():
        root = target.resolve()
        files = sorted(p for p in root.rglob("*.beats.json") if p.is_file())
        if not files:
            print(f"error: no *.beats.json file in {display_text(args.target)}", file=sys.stderr)
            return 2
    else:
        print(f"error: {display_text(args.target)} does not exist", file=sys.stderr)
        return 2

    issues: list[Issue] = []
    coverage = []
    for path in files:
        story = Story(path, path.relative_to(root).as_posix(), args.max_states)
        if story.load():
            story.walk()
        issues.extend(story.issues)
        coverage.append(story.coverage)

    def sort_key(issue: Issue) -> tuple:
        return (issue.file, issue.line or 0, issue.code, issue.message)

    errors = sorted((i for i in issues if i.severity == "error"), key=sort_key)
    warnings = sorted((i for i in issues if i.severity == "warning"), key=sort_key)
    notes = [i for i in issues if i.severity == "note"]
    ordered = errors + warnings + notes
    shown = ordered[: args.max_issues] if args.max_issues else ordered
    truncated = len(ordered) > len(shown)

    if args.json:
        payload = {
            "tool": TOOL, "schema": SCHEMA, "root": root.as_posix(), "files_checked": len(files),
            "error_count": len(errors), "warning_count": len(warnings), "note_count": len(notes),
            "errors": [i.as_dict() for i in shown if i.severity == "error"],
            "warnings": [i.as_dict() for i in shown if i.severity == "warning"],
            "notes": [i.as_dict() for i in shown if i.severity == "note"],
            "coverage": coverage, "truncated": truncated,
        }
        print(json.dumps(payload, indent=2))
    else:
        for issue in shown:
            where = f"{issue.file}:{issue.line}" if issue.line else issue.file
            print(f"{issue.severity.upper()} {display_text(where)}: {display_text(issue.message)}")
            if issue.severity != "note":
                print(f"  fix: {display_text(issue.fix)}")
        if truncated:
            print(f"... and {len(ordered) - len(shown)} more")
        print(f"Summary: {len(errors)} errors, {len(warnings)} warnings, {len(notes)} notes in "
              f"{len(files)} files checked")
    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
