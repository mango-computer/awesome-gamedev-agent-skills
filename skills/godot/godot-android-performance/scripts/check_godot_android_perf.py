#!/usr/bin/env python3
"""Find Godot 4 project settings that make an Android build slow, large or stall.

Reads project.godot, export_presets.cfg, texture .import files and the text files
that use those textures. Nothing is written.

ERRORS (the Android export fails)
  etc2-astc-disabled       An Android export preset exists but
                           rendering/textures/vram_compression/import_etc2_astc is not
                           true, so textures have no format Android GPUs can sample.

WARNINGS (probably costing frame time, memory or size; might still be intended)
  texture-3d-not-vram      A texture used by a 3D material or model is imported
                           Lossless, Lossy or VRAM Uncompressed. On the GPU it is a full
                           RGBA8 image. The importer's "Detect 3D" step only fixes this
                           when the editor sees the texture used in 3D, so scenes built by
                           script or imported in bulk keep the 2D defaults.
  texture-3d-no-mipmaps    A texture used in 3D has mipmaps/generate=false. Minified
                           sampling reads the full-size image: shimmering and wasted
                           bandwidth, which a phone GPU feels first.
  android-x86-architecture An Android preset also builds x86_64 or x86 native libraries.
                           Only emulators and a few x86 devices use them, and each one
                           adds a full copy of the engine (and .NET runtime) to the APK.
  fsr-without-forward-plus 3D scaling is set to FSR or FSR2 while Android renders with the
                           Mobile or Compatibility renderer, which only scale bilinearly.
                           Also reported for GDScript that sets SCALING_3D_MODE_FSR(2)
                           and C# that sets Scaling3DModeEnum.Fsr(2).

NOTES (informational, never affect the exit status)
  texture-3d-large         A 3D texture over --max-texture-size px with no
                           process/size_limit; phones rarely need more than 1024.
  pipeline-cache-chunk     Godot saves its Vulkan pipeline cache as it grows, by default
                           every 3 MB (save_chunk_size_mb). A game that crashes or is
                           killed before a save compiles its pipelines again on every
                           launch.

Which textures count as "used in 3D": images referenced by .gltf/.glb files, and
Texture2D resources referenced by .tscn/.tres files that define a StandardMaterial3D or
ORMMaterial3D. Textures assigned only from code are not seen; FBX and .blend files
are not read.

Standard library only. Read-only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

TOOL = "check_godot_android_perf"
SCHEMA = 1
DEFAULT_MAX_TEXTURE_SIZE = 1024

# ResourceImporterTexture compress/mode values.
COMPRESS_NAMES = {0: "Lossless", 1: "Lossy", 2: "VRAM Compressed", 3: "VRAM Uncompressed", 4: "Basis Universal"}
GPU_COMPRESSED = {2, 4}
# Viewport.Scaling3DMode values.
FSR_MODES = {1: "FSR 1.0", 2: "FSR 2.2"}
FSR_IN_CODE_RE = re.compile(r"SCALING_3D_MODE_FSR2?\b|Scaling3DModeEnum\.Fsr2?\b")
EXT_RESOURCE_RE = re.compile(r'^\[ext_resource\b[^\]]*\]', re.M)
ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
MATERIAL_3D_RE = re.compile(r'type="(?:StandardMaterial3D|ORMMaterial3D)"')
SKIP_DIRS = {".godot", ".git", ".import", "android", "build", "node_modules"}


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
class Scan:
    root: Path
    max_texture_size: int
    files_checked: int = 0
    issues: list[Issue] = field(default_factory=list)

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def add(self, level: str, code: str, path: Path, line: int | None, message: str, fix: str) -> None:
        self.issues.append(Issue(level, code, self.rel(path), line, message, fix))


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def parse_cfg(text: str) -> dict[str, dict[str, tuple[str, int]]]:
    """Godot's ConfigFile text: [section] then key=value. Values keep their raw text."""
    sections: dict[str, dict[str, tuple[str, int]]] = {}
    current = sections.setdefault("", {})
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1], {})
        elif "=" in line:
            key, value = line.split("=", 1)
            current[key.strip()] = (value.strip(), number)
    return sections


def unquote_value(value: str) -> str:
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] == '"' else value


def res_to_path(root: Path, res: str) -> Path | None:
    if not res.startswith("res://"):
        return None
    return root / res[len("res://"):]


def image_size(path: Path) -> tuple[int, int] | None:
    """Width and height from a PNG, JPEG or WebP header; None if unknown."""
    try:
        with path.open("rb") as handle:
            head = handle.read(64 * 1024)
    except OSError:
        return None
    if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
        return struct.unpack(">II", head[16:24])
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP" and len(head) >= 30:
        chunk = head[12:16]
        if chunk == b"VP8X":
            return 1 + int.from_bytes(head[24:27], "little"), 1 + int.from_bytes(head[27:30], "little")
        if chunk == b"VP8L":
            bits = int.from_bytes(head[21:25], "little")
            return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF)
        if chunk == b"VP8 ":
            w, h = struct.unpack("<HH", head[26:30])
            return w & 0x3FFF, h & 0x3FFF
    if head.startswith(b"\xff\xd8"):
        i = 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                i += 1
                continue
            marker = head[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", head[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", head[i + 5:i + 9])
                return w, h
            i += 2 + length
    return None


def gltf_json(path: Path) -> dict | None:
    try:
        if path.suffix.lower() == ".glb":
            data = path.read_bytes()
            if len(data) < 20 or data[:4] != b"glTF":
                return None
            length, kind = struct.unpack("<II", data[12:20])
            if kind != 0x4E4F534A:  # "JSON"
                return None
            return json.loads(data[20:20 + length].decode("utf-8"))
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, struct.error):
        return None


def textures_used_in_3d(scan: Scan, files: list[Path]) -> dict[Path, Path]:
    """Map each texture used in 3D to the first file that uses it."""
    used: dict[Path, Path] = {}
    for path in files:
        suffix = path.suffix.lower()
        if suffix in (".gltf", ".glb"):
            doc = gltf_json(path)
            scan.files_checked += 1
            for image in (doc or {}).get("images", []) if isinstance(doc, dict) else []:
                uri = image.get("uri") if isinstance(image, dict) else None
                if isinstance(uri, str) and uri and not uri.startswith("data:"):
                    used.setdefault((path.parent / unquote(uri)).resolve(), path)
        elif suffix in (".tscn", ".tres"):
            text = read_text(path)
            scan.files_checked += 1
            if not MATERIAL_3D_RE.search(text):
                continue
            for match in EXT_RESOURCE_RE.finditer(text):
                attrs = dict(ATTR_RE.findall(match.group(0)))
                if attrs.get("type") in ("Texture2D", "CompressedTexture2D"):
                    target = res_to_path(scan.root, attrs.get("path", ""))
                    if target is not None:
                        used.setdefault(target.resolve(), path)
    return used


def check_textures(scan: Scan, imports: list[Path], used: dict[Path, Path]) -> None:
    for import_file in imports:
        cfg = parse_cfg(read_text(import_file))
        scan.files_checked += 1
        if unquote_value(cfg.get("remap", {}).get("importer", ("", 0))[0]) != "texture":
            continue
        source = import_file.with_suffix("")  # foo.png.import -> foo.png
        user = used.get(source.resolve())
        if user is None:
            continue
        params = cfg.get("params", {})
        mode = int(params.get("compress/mode", ("0", 0))[0] or 0)
        mode_line = params.get("compress/mode", ("", None))[1]
        mipmaps = params.get("mipmaps/generate", ("false", 0))[0] == "true"
        limit = int(params.get("process/size_limit", ("0", 0))[0] or 0)
        where = scan.rel(user)
        if mode not in GPU_COMPRESSED:
            scan.add(
                "warning", "texture-3d-not-vram", import_file, mode_line,
                f"used in 3D by {where} but imported as {COMPRESS_NAMES.get(mode, mode)}: a full RGBA8 image on the GPU",
                "set compress/mode=2 (VRAM Compressed), add compress/normal_map=1 for normal maps, then reimport",
            )
        if not mipmaps:
            scan.add(
                "warning", "texture-3d-no-mipmaps", import_file, params.get("mipmaps/generate", ("", None))[1],
                f"used in 3D by {where} without mipmaps",
                "set mipmaps/generate=true, then reimport",
            )
        size = image_size(source)
        if size and max(size) > scan.max_texture_size and (limit == 0 or limit > scan.max_texture_size):
            scan.add(
                "note", "texture-3d-large", import_file, None,
                f"{size[0]}x{size[1]} source used in 3D by {where}, no size limit at or below {scan.max_texture_size}",
                f"set process/size_limit={scan.max_texture_size} if the camera never shows it larger",
            )


def check_presets(scan: Scan, project: dict, presets_path: Path) -> bool:
    """Check Android presets; return True if one exists."""
    if not presets_path.is_file():
        return False
    presets = parse_cfg(read_text(presets_path))
    scan.files_checked += 1
    android = False
    for section, values in presets.items():
        if not re.fullmatch(r"preset\.\d+", section):
            continue
        if unquote_value(values.get("platform", ("", 0))[0]) != "Android":
            continue
        android = True
        name = unquote_value(values.get("name", ("Android", 0))[0])
        options = presets.get(section + ".options", {})
        extra = [arch for arch in ("x86_64", "x86") if options.get(f"architectures/{arch}", ("", 0))[0] == "true"]
        if extra:
            line = options[f"architectures/{extra[0]}"][1]
            scan.add(
                "warning", "android-x86-architecture", presets_path, line,
                f'preset "{name}" also builds {", ".join(extra)}: a second full copy of the engine in the APK',
                "keep only architectures/arm64-v8a=true unless you ship to x86 devices; use a separate preset for emulators",
            )
    if android:
        value = project.get("rendering", {}).get("textures/vram_compression/import_etc2_astc", ("false", 0))[0]
        if value != "true":
            scan.add(
                "error", "etc2-astc-disabled", scan.root / "project.godot", None,
                "an Android export preset exists but ETC2/ASTC texture import is off; the export refuses to run",
                "set rendering/textures/vram_compression/import_etc2_astc=true in [rendering], then reimport",
            )
    return android


def mobile_renderer(project: dict) -> str:
    rendering = project.get("rendering", {})
    for key in ("renderer/rendering_method.mobile", "renderer/rendering_method"):
        if key in rendering:
            method = unquote_value(rendering[key][0])
            if key.endswith(".mobile") or method != "forward_plus":
                return method
    return "mobile"  # Godot's default for mobile platforms when nothing is set


def check_scaling(scan: Scan, project: dict, code_files: list[Path], renderer: str) -> None:
    if renderer == "forward_plus":
        return
    rendering = project.get("rendering", {})
    for key in ("scaling_3d/mode.mobile", "scaling_3d/mode.android", "scaling_3d/mode"):
        if key in rendering:
            value, line = rendering[key]
            if value.isdigit() and int(value) in FSR_MODES:
                scan.add(
                    "warning", "fsr-without-forward-plus", scan.root / "project.godot", line,
                    f"{key} is {FSR_MODES[int(value)]} but Android uses the {renderer} renderer",
                    "use bilinear scaling (0) with a scale below 1.0 for mobile, e.g. scaling_3d/mode.mobile=0",
                )
            break
    for path in code_files:
        text = read_text(path)
        scan.files_checked += 1
        match = FSR_IN_CODE_RE.search(text)
        if match:
            line = text.count("\n", 0, match.start()) + 1
            query = "GetCurrentRenderingMethod" if path.suffix.lower() == ".cs" else "get_current_rendering_method"
            scan.add(
                "warning", "fsr-without-forward-plus", path, line,
                f"sets {match.group(0)}, which the {renderer} renderer on Android does not support",
                f'pick the mode per renderer: FSR only when RenderingServer.{query}() is "forward_plus"',
            )


def check_pipeline_cache(scan: Scan, project: dict, renderer: str) -> None:
    if renderer != "mobile":
        return
    key = "rendering_device/pipeline_cache/save_chunk_size_mb"
    if key not in project.get("rendering", {}):
        scan.add(
            "note", "pipeline-cache-chunk", scan.root / "project.godot", None,
            "the Vulkan pipeline cache is saved as it grows, every 3 MB by default",
            f"if launches keep stalling while shaders compile, lower rendering/{key} (e.g. 0.25)",
        )


def walk(root: Path) -> tuple[list[Path], list[Path], list[Path]]:
    imports, users, code = [], [], []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            path = Path(folder) / name
            if name.endswith(".import"):
                imports.append(path)
            elif path.suffix.lower() in (".gltf", ".glb", ".tscn", ".tres"):
                users.append(path)
            elif path.suffix.lower() in (".gd", ".cs"):
                code.append(path)
    return imports, users, code


def run(root: Path, max_texture_size: int) -> Scan:
    scan = Scan(root=root, max_texture_size=max_texture_size)
    project = parse_cfg(read_text(root / "project.godot"))
    scan.files_checked += 1
    imports, users, code = walk(root)
    android = check_presets(scan, project, root / "export_presets.cfg")
    check_textures(scan, imports, textures_used_in_3d(scan, users))
    if android:
        renderer = mobile_renderer(project)
        check_scaling(scan, project, code, renderer)
        check_pipeline_cache(scan, project, renderer)
    return scan


def find_project_root(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if (folder / "project.godot").is_file():
            return folder
    return None


LEVEL_ORDER = {"error": 0, "warning": 1, "note": 2}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_godot_android_perf.py",
        description=(
            "Read-only check of a Godot 4 project for Android performance and size traps:\n"
            "3D textures without GPU compression or mipmaps, x86 libraries in the APK,\n"
            "FSR with a renderer that lacks it, ETC2/ASTC off, and the pipeline cache interval."
        ),
        epilog=(
            "example:\n"
            "  python scripts/check_godot_android_perf.py path/to/game\n"
            "  python scripts/check_godot_android_perf.py . --json --max-texture-size 2048\n\n"
            "exit codes: 0 no errors (warnings allowed), 1 errors found (or warnings with --strict),\n"
            "            2 usage problem or not a Godot project"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("project_dir", nargs="?", default=".", metavar="PROJECT_DIR",
                        help="Godot project folder (holding project.godot) or any folder inside it. Default: .")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    parser.add_argument("--strict", action="store_true", help="exit 1 when there are warnings too")
    parser.add_argument("--max-issues", type=int, default=50, metavar="N",
                        help="print at most N issues, errors and warnings before notes (default: 50; 0 = no limit)")
    parser.add_argument("--max-texture-size", type=int, default=DEFAULT_MAX_TEXTURE_SIZE, metavar="PX",
                        help=f"largest 3D texture edge you accept before a note (default: {DEFAULT_MAX_TEXTURE_SIZE})")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.max_issues < 0:
        parser.error("--max-issues must be 0 or more")
    if args.max_texture_size < 1:
        parser.error("--max-texture-size must be 1 or more")
    start = Path(args.project_dir).expanduser()
    if not start.is_dir():
        print(f"error: '{args.project_dir}' is not a folder", file=sys.stderr)
        return 2
    root = find_project_root(start.resolve())
    if root is None:
        print(f"error: '{args.project_dir}' is not inside a Godot project (no project.godot found)", file=sys.stderr)
        return 2

    scan = run(root, args.max_texture_size)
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
