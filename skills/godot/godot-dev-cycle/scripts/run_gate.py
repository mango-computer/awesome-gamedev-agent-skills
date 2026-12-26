#!/usr/bin/env python3
"""Iteration gate for a Godot 4 project (GDScript, C# or both).

Runs the checks every iteration must pass, in order, and stops at the first failure:

  static    godot-nodes-scenes' check_godot_project.py (broken res:// paths, uids, nodes)
  build     dotnet build, when the project has a .csproj
  import    godot --headless --import (class_name cache, imported assets)
  compile   godot-gdscript's check_scripts_compile.gd, when the project has .gd files
  gd-tests  res://tests/test_runner.gd, when it exists
  cs-tests  res://tests/GodotTestRunner.cs, when it exists, in game time (--fixed-fps 60)
  unit      dotnet test, for each xUnit project (a .csproj that references Microsoft.NET.Test.Sdk)
  smoke     the main scene (or --scene) for --frames frames, with the log scanned for errors

The two checkers are looked up next to this script first (tools/ in a game repository, as the
CI template copies them), then in the sibling skills of the Godot bundle.

A stage whose input is missing is SKIP, not FAIL. Exit 0 when nothing failed, 1 when a stage
failed, 2 for bad arguments, a folder without project.godot, or a missing Godot or dotnet.
Python 3.10+ standard library. Read-only apart from what Godot and dotnet write to .godot/
and the build folders. No network.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STAGES = ("static", "build", "import", "compile", "gd-tests", "cs-tests", "unit", "smoke")
ERROR_LINE = re.compile(r"^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:|Unhandled exception)", re.M)
# Error lines the engine prints in a healthy headless run; --allow-error adds project-specific ones.
BENIGN_ERRORS = (
    # Headless import of a project with an Android export preset (Godot 4.8).
    r"EditorSettings not instantiated yet when getting setting",
)
SKILLS_DIR = Path(__file__).resolve().parents[2]   # .../skills/godot when installed as a bundle
SKIP_DIRS = {".godot", ".git", ".import", "bin", "obj", "addons"}
# Known failures and what to do about them, matched against a failing stage's output.
HINTS = (
    ("Failed to load compatible .NET runtime",
     "Godot found no .NET runtime for this project: set DOTNET_ROOT to the folder of the .NET SDK "
     "that builds it (the gate does this from the dotnet on PATH unless DOTNET_ROOT is already set)"),
    ("NETSDK1045",
     "the dotnet on PATH is older than the project's TargetFramework: put the .NET 10 SDK first on PATH "
     "(Godot 4.8 targets net10.0)"),
)


def dotnet_env(environ: dict) -> dict:
    """Point Godot at the same .NET as the build.

    The .NET editor looks for its runtime through DOTNET_ROOT or the system install, not PATH,
    so an SDK unpacked in a user folder builds fine and then fails to load in Godot.
    """
    env = dict(environ)
    if not env.get("DOTNET_ROOT"):
        dotnet = shutil.which("dotnet", path=env.get("PATH"))
        if dotnet:
            env["DOTNET_ROOT"] = str(Path(dotnet).resolve().parent)
    return env


def hint_for(log: str) -> str:
    return next((hint for marker, hint in HINTS if marker in log), "")


class Stage:
    def __init__(self, name: str):
        self.name = name
        self.status = "not-run"
        self.detail = ""
        self.seconds = 0.0
        self.command: list[str] = []

    def as_dict(self) -> dict:
        return {"name": self.name, "status": self.status, "detail": self.detail,
                "seconds": round(self.seconds, 2), "command": self.command}


def project_files(root: Path, suffix: str) -> list[Path]:
    found = []
    for path in root.rglob("*" + suffix):
        if not any(part in SKIP_DIRS for part in path.relative_to(root).parts[:-1]):
            found.append(path)
    return sorted(found)


def main_scene(root: Path) -> str | None:
    text = (root / "project.godot").read_text(encoding="utf-8", errors="replace")
    match = re.search(r'^run/main_scene\s*=\s*"([^"]+)"', text, re.M)
    return match.group(1) if match else None


def find_godot(explicit: str | None) -> str | None:
    for candidate in (explicit, os.environ.get("GODOT_BIN"), shutil.which("godot"), shutil.which("godot4")):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def run(command: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=dotnet_env(os.environ))
    except subprocess.TimeoutExpired as error:
        out = (error.stdout or "") + (error.stderr or "")
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return 124, out + f"\n(timed out after {timeout:.0f} s)"
    return done.returncode, done.stdout + done.stderr


def first_errors(log: str, allowed: list[str] | tuple[str, ...] = (), limit: int = 5) -> str:
    patterns = [re.compile(p) for p in (*BENIGN_ERRORS, *allowed)]
    lines = [line.strip() for line in log.splitlines()
             if ERROR_LINE.match(line) and not any(p.search(line) for p in patterns)]
    return " | ".join(lines[:limit])


def helper(name: str, skill_folder: str) -> Path | None:
    """A checker copied next to this script, else the one in its Godot skill."""
    for candidate in (Path(__file__).resolve().parent / name, SKILLS_DIR / skill_folder / name):
        if candidate.is_file():
            return candidate
    return None


def plan(root: Path, args) -> list[tuple[str, str]]:
    """Each stage with what it will run, or 'skip: reason'."""
    has_gd = bool(project_files(root, ".gd"))
    csprojs = [p for p in project_files(root, ".csproj")]
    unit = [p for p in csprojs if "Microsoft.NET.Test.Sdk" in p.read_text(encoding="utf-8", errors="replace")]
    game_csproj = [p for p in csprojs if p not in unit]
    checker = helper("check_godot_project.py", "godot-nodes-scenes/scripts")
    compile_check = helper("check_scripts_compile.gd", "godot-gdscript/assets")
    scene = args.scene or main_scene(root)
    steps = {
        "static": str(checker) if checker else "skip: no check_godot_project.py next to this script or in godot-nodes-scenes",
        "build": str(game_csproj[0]) if game_csproj else "skip: no .csproj",
        "import": "godot --import",
        "compile": (str(compile_check) if compile_check else "skip: no check_scripts_compile.gd next to this script or in godot-gdscript")
                   if has_gd else "skip: no .gd files",
        "gd-tests": "res://tests/test_runner.gd" if (root / "tests/test_runner.gd").is_file() else "skip: no res://tests/test_runner.gd",
        "cs-tests": "res://tests/GodotTestRunner.cs" if (root / "tests/GodotTestRunner.cs").is_file() else "skip: no res://tests/GodotTestRunner.cs",
        "unit": " ".join(str(p.relative_to(root)) for p in unit) if unit else "skip: no xUnit project",
        "smoke": scene if scene else "skip: no run/main_scene in project.godot and no --scene",
    }
    return [(name, "skip: --skip" if name in args.skip else steps[name]) for name in STAGES]


def execute(root: Path, args, godot: str | None) -> list[Stage]:
    stages = []
    failed = False
    for name, what in plan(root, args):
        stage = Stage(name)
        stages.append(stage)
        if failed:
            continue
        if what.startswith("skip:"):
            stage.status, stage.detail = "skip", what[5:].strip()
            continue
        start = time.monotonic()
        code, log, command = 0, "", []
        if name == "static":
            command = [sys.executable, what, str(root)]
            code, log = run(command, root, args.timeout)
        elif name == "build":
            command = ["dotnet", "build", what, "--nologo", "-v", "q"]
            code, log = run(command, root, args.timeout)
        elif name == "import":
            command = [godot, "--headless", "--path", str(root), "--import"]
            code, log = run(command, root, args.timeout)   # exits 0 after errors too: the scan below decides
        elif name == "compile":
            command = [godot, "--headless", "--path", str(root), "--script", what]
            code, log = run(command, root, args.timeout)
        elif name in ("gd-tests", "cs-tests"):
            # The C# runner waits in game time (frames, and timers for its time limit), so it need
            # not wait for the clock: 47 engine tests went from 89 s to 3 s. The GDScript runner
            # times out on the wall clock, so it keeps real time.
            clock = ["--fixed-fps", "60"] if name == "cs-tests" else []
            command = [godot, "--headless", "--path", str(root), *clock, "--script", what]
            code, log = run(command, root, args.timeout)
            if code == 0 and not re.search(r"Results: [1-9]\d* passed, 0 failed", log):
                code = 1
                log += "\n(no 'Results: N passed, 0 failed' line: did any test run?)"
        elif name == "unit":
            for project in what.split():
                command = ["dotnet", "test", project, "--nologo"]
                code, log = run(command, root, args.timeout)
                if code != 0:
                    break
        elif name == "smoke":
            command = [godot, "--headless", "--path", str(root), "--fixed-fps", "60",
                       "--quit-after", str(args.frames), "--scene", what]
            code, log = run(command, root, args.timeout)
            if args.marker and args.marker not in log:
                code = code or 1
                log += f"\n(the marker {args.marker!r} never appeared in the log)"
        stage.seconds = time.monotonic() - start
        stage.command = [str(part) for part in command]
        # The GDScript runner fails tests on logged errors itself and lets t.expect_error() ones through,
        # so only its exit code and Results line count. The C# runner does not watch the engine log.
        errors = first_errors(log, args.allow_error) if name in ("import", "compile", "cs-tests", "smoke") else ""
        if code != 0 or errors:
            stage.status = "fail"
            tail = " | ".join(line.strip() for line in log.strip().splitlines()[-5:])
            stage.detail = errors or tail or f"exit code {code}"
            hint = hint_for(log)
            if hint:
                stage.detail = f"{stage.detail} || hint: {hint}"
            failed = not args.keep_going
        else:
            stage.status = "pass"
            result = re.findall(r"Results: .*", log)
            stage.detail = result[-1] if result else ""
    return stages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", help="folder that holds project.godot")
    parser.add_argument("--godot", help="Godot 4 editor binary (default: $GODOT_BIN, then godot or godot4 on PATH); "
                                         "C# projects need the .NET (mono) editor")
    parser.add_argument("--scene", help="scene for the smoke stage (default: run/main_scene)")
    parser.add_argument("--frames", type=int, default=300, help="frames the smoke stage runs (default 300)")
    parser.add_argument("--marker", help="text the smoke run must print, such as a 'LEVEL_READY' line from _ready()")
    parser.add_argument("--skip", action="append", default=[], choices=STAGES, help="skip a stage (repeatable)")
    parser.add_argument("--keep-going", action="store_true", help="run every stage even after a failure")
    parser.add_argument("--allow-error", action="append", default=[], metavar="REGEX",
                        help="an engine ERROR line matching REGEX does not fail import, compile or smoke "
                             "(repeatable; for known harmless lines in this project)")
    parser.add_argument("--timeout", type=float, default=300, help="seconds per command (default 300)")
    parser.add_argument("--list", action="store_true", help="print what each stage would run, run nothing")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    args = parser.parse_args(argv)

    root = Path(args.project).resolve()
    if not (root / "project.godot").is_file():
        print(f"error: {root} has no project.godot", file=sys.stderr)
        return 2
    if args.frames <= 0 or args.timeout <= 0:
        print("error: --frames and --timeout must be positive", file=sys.stderr)
        return 2
    steps = plan(root, args)
    if args.list:
        for name, what in steps:
            print(f"{name:9} {what}")
        return 0
    godot = find_godot(args.godot)
    if godot is None:
        print("error: no Godot binary; pass --godot or set GODOT_BIN", file=sys.stderr)
        return 2
    needs_dotnet = any(name in ("build", "unit") and not what.startswith("skip:") for name, what in steps)
    if needs_dotnet:
        if shutil.which("dotnet") is None:
            print("error: the project has C#, but dotnet is not on PATH", file=sys.stderr)
            return 2
        code, version = run([godot, "--version"], root, 30)
        if ".mono." not in version:
            print(f"error: {godot} is not a .NET (mono) editor, so it cannot run C# scripts", file=sys.stderr)
            return 2

    stages = execute(root, args, godot)
    ok = not any(stage.status == "fail" for stage in stages)
    if args.json:
        print(json.dumps({"tool": "run_gate", "schema": 1, "project": str(root), "passed": ok,
                          "stages": [stage.as_dict() for stage in stages]}, indent=2))
    else:
        for stage in stages:
            timing = f"{stage.seconds:5.1f}s" if stage.status in ("pass", "fail") else "      "
            print(f"{stage.status.upper():7} {stage.name:9} {timing}  {stage.detail}".rstrip())
        counts = {status: sum(s.status == status for s in stages) for status in ("pass", "fail", "skip", "not-run")}
        print(f"Gate: {'PASS' if ok else 'FAIL'} ({counts['pass']} passed, {counts['fail']} failed, "
              f"{counts['skip']} skipped, {counts['not-run']} not run)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
