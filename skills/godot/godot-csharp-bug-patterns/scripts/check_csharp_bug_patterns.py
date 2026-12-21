#!/usr/bin/env python3
"""Find C# shapes in a Godot 4 project that match bug patterns from real game reviews.

Reads every .cs file under the project (skipping .godot, addons and build folders) and
project.godot's [autoload] section. Nothing is written. Each finding is a lead: confirm it
with the category's test in references/catalog.md before calling it a bug.

WARNINGS (a known bug shape; might still be intended)
  timer-process-always      SceneTree.CreateTimer() without processAlways. It defaults to
                            true, so the delay keeps counting while the game is paused, and a
                            lambda attached to Timeout still runs after its node is freed.
  level-scaled-formula      1 - step * level: a value that falls as a level, count or tier
                            grows, and crosses zero past 1/step. Safe only while every writer
                            of the level respects a cap kept somewhere else.
  parse-throws              int/float/double.Parse on text: malformed data throws instead of
                            being reported, and leaves the caller half-way through its work.
  joypad-device-default     An InputEventJoypadButton/Motion built for an action without
                            Device. Device starts at 0, and an action event with device 0
                            answers the first pad only (the Input Map editor saves -1).
  slide-collision-count     GetSlideCollisionCount() > 0 used as "hit a wall". It counts every
                            body in the collision mask: the player, enemies, props.
  position-after-add-child  A node is placed after AddChild, but its class reads its position
                            in _Ready, which runs inside AddChild: it sees the parent's origin.
  bus-subscription-leak     A handler added with += to an event of a singleton (X.Instance.E,
                            X.Bus.E) or a static event, with no -= in the same file. The
                            publisher outlives the node. Files of autoloads are skipped.

Classes that extend SceneTree (tool scripts, test runners) live as long as the process: the
timer and subscription rules skip their files.

NOTES (informational, never affect the exit status)
  vector-zero-sentinel      == Vector3.Zero (or Vector2.Zero) used as "no value". The origin is
                            a real position; a nullable or a flag says "none" without a clash.

Standard library only. Read-only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

TOOL = "check_csharp_bug_patterns"
SCHEMA = 1
SKIP_DIRS = {".godot", ".git", ".import", "addons", "android", "bin", "build", "obj", "node_modules"}

CREATE_TIMER_RE = re.compile(r"\bCreateTimer\s*\(")
PARSE_RE = re.compile(r"\b(?:int|long|short|byte|float|double|decimal)\.Parse\s*\(")
TERM = r"[A-Za-z_][\w.]*(?:\([^()]*\))?"
NUMBER = r"\d*\.?\d+[fFdDmM]?"
SCALED_RE = re.compile(rf"\b1(?:\.0*)?[fFdD]?\s*-\s*({TERM}|{NUMBER})\s*\*\s*({TERM}|{NUMBER})")
COUNT_HINT_RE = re.compile(r"level|upgrade|tier|rank|stack|count|wave", re.I)
CLAMP_RE = re.compile(r"\bClamp\s*\(")
CONST_DECL_RE = re.compile(r"\bconst\s+\w+\s+(\w+)")
MEMBER_START_RE = re.compile(r"\n[ \t]*(?:(?:public|private|protected|internal|static|override|virtual|async)\s+)+")
JOYPAD_RE = re.compile(r"\bInputEventJoypad(?:Button|Motion)\b")
SLIDE_COUNT_RE = re.compile(r"\bGetSlideCollisionCount\s*\(\s*\)\s*(?:>\s*0|!=\s*0|>=\s*1)")
ADD_CHILD_RE = re.compile(r"\bAddChild\s*\(\s*(\w+)\s*[,)]")
SINGLETON_SUB_RE = re.compile(r"\b([A-Z]\w*)\.(Instance|Bus)\.(\w+)\s*\+=")
STATIC_EVENT_DECL_RE = re.compile(r"\bstatic\s+event\s+[\w<>,.\s?]+?\s(\w+)\s*[;={]")
CLASS_RE = re.compile(r"\bclass\s+(\w+)")
ZERO_SENTINEL_RE = re.compile(r"[=!]=\s*Vector[23]\.Zero\b|\bVector[23]\.Zero\s*[=!]=")
SCENE_TREE_CLASS_RE = re.compile(r"\bclass\s+\w+\s*:\s*(?:Godot\.)?SceneTree\b")
AUTOLOAD_RE = re.compile(r'^\s*\w+\s*=\s*"\*?(res://[^"]+\.cs)"', re.M)


@dataclass
class Issue:
    level: str  # "error", "warning" or "note"
    code: str
    file: str
    line: int | None
    message: str
    fix: str

    def as_json(self) -> dict:
        return {"code": self.code, "file": self.file, "line": self.line, "message": self.message, "fix": self.fix}


@dataclass
class Source:
    path: Path
    rel: str
    text: str  # the file as written
    code: str  # comments and string contents blanked, same offsets as text

    @property
    def is_tool(self) -> bool:
        return bool(SCENE_TREE_CLASS_RE.search(self.code))

    def line_of(self, offset: int) -> int:
        return self.code.count("\n", 0, offset) + 1


@dataclass
class Scan:
    root: Path
    files_checked: int = 0
    issues: list[Issue] = field(default_factory=list)

    def add(self, level: str, code: str, source: Source, offset: int, message: str, fix: str) -> None:
        self.issues.append(Issue(level, code, source.rel, source.line_of(offset), message, fix))


def blank_comments_and_strings(text: str) -> str:
    """Replace comments and string contents with spaces, keeping newlines and offsets."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            out.append(" " * (end - i))
            i = end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append(re.sub(r"[^\n]", " ", text[i:end]))
            i = end
        elif c == '"' or (c in "$@" and text.startswith('"', i + 1)):
            start = i
            verbatim = text[i:i + 3].replace("$", "").startswith('@"')
            i = text.index('"', i) + 1
            while i < n:
                if text[i] == "\\" and not verbatim:
                    i += 2
                    continue
                if text[i] == '"':
                    if verbatim and text.startswith('""', i):
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            chunk = text[start:i]
            out.append(chunk[:chunk.index('"') + 1] + re.sub(r"[^\n]", " ", chunk[chunk.index('"') + 1:-1]) + '"')
        elif c == "'" and i + 2 < n:
            end = text.find("'", i + 2 if text[i + 1] == "\\" else i + 1)
            end = i + 1 if end < 0 else end + 1
            out.append("'" + " " * (end - i - 2) + "'" if end - i >= 2 else text[i:end])
            i = end
        else:
            out.append(c)
            i += 1
    return "".join(out)


def call_arguments(code: str, open_paren: int) -> tuple[list[str], int]:
    """Top-level arguments of the call whose '(' is at open_paren, and the offset after ')'."""
    depth, start, args = 0, open_paren + 1, []
    for i in range(open_paren, len(code)):
        ch = code[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                args.append(code[start:i])
                return [a.strip() for a in args if a.strip()], i + 1
        elif ch == "," and depth == 1:
            args.append(code[start:i])
            start = i + 1
    return [], len(code)


def method_body(code: str, name: str) -> str:
    """Body of the first method called `name` (expression-bodied or block), or ''."""
    match = re.search(rf"\b{name}\s*\([^)]*\)\s*(=>|\{{)", code)
    if not match:
        return ""
    if match.group(1) == "=>":
        end = code.find(";", match.end())
        return code[match.end():end if end >= 0 else len(code)]
    depth = 0
    for i in range(match.end() - 1, len(code)):
        if code[i] == "{":
            depth += 1
        elif code[i] == "}":
            depth -= 1
            if depth == 0:
                return code[match.end():i]
    return code[match.end():]


def check_timers(scan: Scan, src: Source) -> None:
    if src.is_tool:
        return
    for match in CREATE_TIMER_RE.finditer(src.code):
        args, _ = call_arguments(src.code, match.end() - 1)
        named = any(a.replace(" ", "").startswith("processAlways:") for a in args)
        positional = [a for a in args if not re.match(r"^\w+\s*:", a)]
        if named or len(positional) >= 2:
            continue
        scan.add("warning", "timer-process-always", src, match.start(),
                 "CreateTimer() without processAlways: it defaults to true, so this delay keeps counting "
                 "while the game is paused, and a Timeout lambda still runs after its node is freed",
                 "for gameplay delays pass processAlways: false, or use a child Timer node that pauses and "
                 "is freed with its owner; check the context again when the delay ends")


def check_formulas(scan: Scan, src: Source) -> None:
    constants = set(CONST_DECL_RE.findall(src.code))
    for match in SCALED_RE.finditer(src.code):
        factors = [f for f in match.groups() if not re.fullmatch(NUMBER, f)]
        names = [f.split("(")[0].split(".")[-1] for f in factors]
        variables = [f for f, name in zip(factors, names) if name not in constants]
        # Only a factor named like a level or count makes this a scaled level (not an easing curve).
        if not variables or not any(COUNT_HINT_RE.search(f) for f in factors):
            continue
        member = max((m.start() for m in MEMBER_START_RE.finditer(src.code, 0, match.start())), default=0)
        scope = src.code[member:match.start()]
        if any(CLAMP_RE.search(f) or re.search(rf"\b{re.escape(name)}\s*=\s*(?:Mathf|Math)\.Clamp\s*\(", scope)
               for f, name in zip(factors, names)):
            continue
        group = match.groups().index(variables[0]) + 1
        written = src.text[match.start():match.end()].strip()
        variable = src.text[match.start(group):match.end(group)]
        scan.add("warning", "level-scaled-formula", src, match.start(),
                 f"'{written}' falls as '{variable}' grows and crosses zero past 1/step; it is safe "
                 "only while every writer of that value respects a cap kept elsewhere",
                 "clamp the input to its domain inside the formula (Mathf.Clamp(level, 0, MaxLevel)) and add a "
                 "test that sweeps levels from below 0 to above the cap")


def check_parse(scan: Scan, src: Source) -> None:
    for match in PARSE_RE.finditer(src.code):
        scan.add("warning", "parse-throws", src, match.start(),
                 "Parse() throws on malformed text; on data from files or players the exception escapes "
                 "half-way through the caller's work",
                 "use TryParse with CultureInfo.InvariantCulture and report the bad value instead")


def check_joypad(scan: Scan, src: Source) -> None:
    if "ActionAddEvent" not in src.code:
        return
    for match in JOYPAD_RE.finditer(src.code):
        line_start = src.code.rfind("\n", 0, match.start()) + 1
        line_end = src.code.find("\n", match.end())
        line = src.code[line_start:line_end if line_end >= 0 else len(src.code)]
        if "new" not in line or "{" not in line[line.find("new"):] or "Device" in line:
            continue
        scan.add("warning", "joypad-device-default", src, match.start(),
                 "joypad event for the Input Map built without Device: it starts at 0, and an action event "
                 "with device 0 only answers the first pad",
                 "set Device = -1 (all devices, what the Input Map editor saves) unless the action is "
                 "meant for one pad")


def check_slide_count(scan: Scan, src: Source) -> None:
    for match in SLIDE_COUNT_RE.finditer(src.code):
        scan.add("warning", "slide-collision-count", src, match.start(),
                 "GetSlideCollisionCount() > 0 counts every body in the collision mask, not just walls",
                 "loop over GetSlideCollision(i) and react only to colliders of the layer you mean")


def check_add_child_order(scan: Scan, src: Source, ready_reads_position: dict[str, bool]) -> None:
    for match in ADD_CHILD_RE.finditer(src.code):
        var = match.group(1)
        after = src.code[match.end():match.end() + 400].split("\n")[:5]
        if not any(re.search(rf"\b{var}\.(?:GlobalPosition|GlobalTransform|Position|Transform)\s*=[^=]", line)
                   for line in after):
            continue
        decl = re.search(rf"\b(?:var|[A-Z]\w*)\s+{var}\s*=\s*new\s+(\w+)", src.code[:match.start()])
        if not decl or not ready_reads_position.get(decl.group(1)):
            continue
        scan.add("warning", "position-after-add-child", src, match.start(),
                 f"'{var}' ({decl.group(1)}) is placed after AddChild, but {decl.group(1)}._Ready reads its "
                 "position: _Ready runs inside AddChild and sees the parent's origin",
                 "set Position (parent.ToLocal(at)) before AddChild")


def check_subscriptions(scan: Scan, src: Source, static_events: set[tuple[str, str]], autoload: bool) -> None:
    if autoload or src.is_tool:
        return
    found = [(m, f"{m.group(1)}.{m.group(2)}.{m.group(3)}") for m in SINGLETON_SUB_RE.finditer(src.code)]
    for cls, event in static_events:
        for m in re.finditer(rf"\b{cls}\.{event}\s*\+=", src.code):
            found.append((m, f"{cls}.{event}"))
    for match, target in found:
        if re.search(re.escape(target).replace(r"\.", r"\s*\.\s*") + r"\s*-=", src.code):
            continue
        scan.add("warning", "bus-subscription-leak", src, match.start(),
                 f"'{target} +=' with no '-=' in this file: the publisher outlives this node and keeps "
                 "calling it after it is freed",
                 "subscribe a named method in _Ready (or _EnterTree) and remove it with -= in _ExitTree")


def check_sentinels(scan: Scan, src: Source) -> None:
    for match in ZERO_SENTINEL_RE.finditer(src.code):
        scan.add("note", "vector-zero-sentinel", src, match.start(),
                 "a comparison with Vector*.Zero; if it means 'no position', the origin is a real place",
                 "use Vector3? (null = none) or a separate flag")


def walk(root: Path) -> list[Path]:
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        found.extend(Path(folder) / name for name in sorted(files) if name.endswith(".cs"))
    return found


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def run(root: Path) -> Scan:
    scan = Scan(root=root)
    project = read_text(root / "project.godot")
    scan.files_checked += 1
    autoload_section = re.search(r"^\[autoload\]\s*$(.*?)(?=^\[|\Z)", project, re.M | re.S)
    autoload_files = {
        (root / res[len("res://"):]).resolve()
        for res in AUTOLOAD_RE.findall(autoload_section.group(1) if autoload_section else "")
    }
    sources = []
    for path in walk(root):
        text = read_text(path)
        sources.append(Source(path, path.relative_to(root).as_posix(), text, blank_comments_and_strings(text)))
    scan.files_checked += len(sources)

    static_events: set[tuple[str, str]] = set()
    ready_reads_position: dict[str, bool] = {}
    for src in sources:
        for cls in CLASS_RE.finditer(src.code):
            rest = src.code[cls.end():]
            ready = method_body(rest, "_Ready")
            if ready:
                ready_reads_position.setdefault(
                    cls.group(1), bool(re.search(r"\b(?:GlobalPosition|GlobalTransform|Position|Transform)\b", ready)))
        for decl in STATIC_EVENT_DECL_RE.finditer(src.code):
            owner = [c.group(1) for c in CLASS_RE.finditer(src.code[:decl.start()])]
            if owner:
                static_events.add((owner[-1], decl.group(1)))

    for src in sources:
        check_timers(scan, src)
        check_formulas(scan, src)
        check_parse(scan, src)
        check_joypad(scan, src)
        check_slide_count(scan, src)
        check_add_child_order(scan, src, ready_reads_position)
        check_subscriptions(scan, src, static_events, src.path.resolve() in autoload_files)
        check_sentinels(scan, src)
    return scan


def find_project_root(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if (folder / "project.godot").is_file():
            return folder
    return None


LEVEL_ORDER = {"error": 0, "warning": 1, "note": 2}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_csharp_bug_patterns.py",
        description=(
            "Read-only check of a Godot 4 C# project for code shapes behind real game bugs:\n"
            "timers that run while paused, level-scaled formulas without a clamp, Parse on data,\n"
            "joypad bindings for pad 0 only, slide-collision counts used as wall hits, nodes placed\n"
            "after AddChild, and singleton subscriptions with no -=."
        ),
        epilog=(
            "example:\n"
            "  python scripts/check_csharp_bug_patterns.py path/to/game\n"
            "  python scripts/check_csharp_bug_patterns.py . --json --max-issues 0\n\n"
            "exit codes: 0 no errors (warnings allowed), 1 errors found (or warnings with --strict),\n"
            "            2 usage problem, not a Godot project, or no .cs files"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("project_dir", nargs="?", default=".", metavar="PROJECT_DIR",
                        help="Godot project folder (holding project.godot) or any folder inside it. Default: .")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    parser.add_argument("--strict", action="store_true", help="exit 1 when there are warnings too")
    parser.add_argument("--max-issues", type=int, default=50, metavar="N",
                        help="print at most N issues, errors and warnings before notes (default: 50; 0 = no limit)")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.max_issues < 0:
        parser.error("--max-issues must be 0 or more")
    start = Path(args.project_dir).expanduser()
    if not start.is_dir():
        print(f"error: '{args.project_dir}' is not a folder", file=sys.stderr)
        return 2
    root = find_project_root(start.resolve())
    if root is None:
        print(f"error: '{args.project_dir}' is not inside a Godot project (no project.godot found)", file=sys.stderr)
        return 2
    if not walk(root):
        print(f"error: '{root}' has no .cs files to check (is this a C# project?)", file=sys.stderr)
        return 2

    scan = run(root)
    issues = sorted(scan.issues, key=lambda i: (LEVEL_ORDER[i.level], i.file, i.line or 0, i.code))
    errors = [i for i in issues if i.level == "error"]
    warnings = [i for i in issues if i.level == "warning"]
    notes = [i for i in issues if i.level == "note"]
    shown = issues[:args.max_issues or len(issues)]
    truncated = len(shown) < len(issues)

    if args.json:
        print(json.dumps({
            "tool": TOOL,
            "schema": SCHEMA,
            "root": root.as_posix(),
            "files_checked": scan.files_checked,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "note_count": len(notes),
            "errors": [i.as_json() for i in shown if i.level == "error"],
            "warnings": [i.as_json() for i in shown if i.level == "warning"],
            "notes": [i.as_json() for i in shown if i.level == "note"],
            "truncated": truncated,
        }, indent=2))
    else:
        for issue in shown:
            location = f"{issue.file}:{issue.line}" if issue.line else issue.file
            print(f"{issue.level.upper()} {location}: {issue.message}")
            print(f"  fix: {issue.fix}")
        if truncated:
            print(f"... and {len(issues) - len(shown)} more")
        print(f"Summary: {len(errors)} errors, {len(warnings)} warnings, {len(notes)} notes "
              f"in {scan.files_checked} files checked")
    return 1 if errors or (args.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
