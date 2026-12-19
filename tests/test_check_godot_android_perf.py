"""End-to-end godot-android-performance project checker."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "skills" / "godot" / "godot-android-performance" / "scripts" / "check_godot_android_perf.py"


def png(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    chunk = b"IHDR" + ihdr
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + chunk + struct.pack(">I", zlib.crc32(chunk))


def texture_import(mode: int = 0, mipmaps: bool = False, size_limit: int = 0, importer: str = "texture") -> str:
    return (
        f'[remap]\n\nimporter="{importer}"\ntype="CompressedTexture2D"\n\n'
        "[params]\n\n"
        f"compress/mode={mode}\n"
        "compress/normal_map=0\n"
        f"mipmaps/generate={'true' if mipmaps else 'false'}\n"
        f"process/size_limit={size_limit}\n"
        "detect_3d/compress_to=1\n"
    )


ANDROID_PRESET = """[preset.0]

name="Android"
platform="Android"
runnable=true

[preset.0.options]

architectures/arm64-v8a=true
architectures/x86_64={x86_64}
"""

PROJECT = """config_version=5

[application]

config/name="Fixture"

[rendering]

{rendering}
"""


class CheckGodotAndroidPerfTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, content: str | bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def project(self, rendering: str = "textures/vram_compression/import_etc2_astc=true", x86_64: bool | None = False) -> None:
        self.write("project.godot", PROJECT.format(rendering=rendering))
        if x86_64 is not None:
            self.write("export_presets.cfg", ANDROID_PRESET.format(x86_64="true" if x86_64 else "false"))

    def run_checker(self, *args: str, target: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CHECKER), str(target or self.root), *args],
            capture_output=True, text=True, timeout=60,
        )

    def json_report(self, *args: str) -> dict:
        result = self.run_checker("--json", *args)
        return json.loads(result.stdout)

    def test_help_and_usage_errors(self) -> None:
        result = subprocess.run([sys.executable, str(CHECKER), "--help"], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertIn("exit codes", result.stdout)
        self.assertEqual(self.run_checker(target=self.root / "missing").returncode, 2)
        self.assertEqual(self.run_checker().returncode, 2)  # no project.godot
        self.project()
        self.assertEqual(self.run_checker("--max-issues", "-1").returncode, 2)

    def test_clean_project_passes_strict(self) -> None:
        self.project(rendering="textures/vram_compression/import_etc2_astc=true\n"
                               "rendering_device/pipeline_cache/save_chunk_size_mb=0.25")
        self.write("models/kit.gltf", json.dumps({"asset": {"version": "2.0"}, "images": [{"uri": "wall.png"}]}))
        self.write("models/wall.png", png(1024, 1024))
        self.write("models/wall.png.import", texture_import(mode=2, mipmaps=True))
        result = self.run_checker("--strict")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Summary: 0 errors, 0 warnings, 0 notes", result.stdout)

    def test_gltf_texture_left_lossless_without_mipmaps(self) -> None:
        self.project()
        self.write("kit/house.gltf", json.dumps({"images": [{"uri": "T_Brick%20Base.png"}, {"uri": "data:image/png;base64,AAAA"}]}))
        self.write("kit/T_Brick Base.png", png(2048, 2048))
        self.write("kit/T_Brick Base.png.import", texture_import(mode=0, mipmaps=False))
        self.write("ui/icon.png", png(2048, 2048))  # 2D only: never reported
        self.write("ui/icon.png.import", texture_import(mode=0, mipmaps=False))
        report = self.json_report()
        codes = sorted(i["code"] for i in report["warnings"])
        self.assertEqual(codes, ["texture-3d-no-mipmaps", "texture-3d-not-vram"])
        self.assertTrue(all(i["file"] == "kit/T_Brick Base.png.import" for i in report["warnings"]))
        self.assertEqual([n["code"] for n in report["notes"]], ["texture-3d-large", "pipeline-cache-chunk"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(self.run_checker().returncode, 0)  # warnings only
        self.assertEqual(self.run_checker("--strict").returncode, 1)

    def test_scene_with_3d_material_marks_its_textures(self) -> None:
        self.project()
        self.write("ground.png", png(512, 512))
        self.write("ground.png.import", texture_import(mode=1, mipmaps=True))
        self.write("logo.png", png(512, 512))
        self.write("logo.png.import", texture_import(mode=0))
        self.write("level.tscn", '[gd_scene format=3]\n\n'
                   '[ext_resource type="Texture2D" path="res://ground.png" id="1"]\n\n'
                   '[sub_resource type="StandardMaterial3D" id="m"]\nalbedo_texture = ExtResource("1")\n')
        self.write("menu.tscn", '[gd_scene format=3]\n\n[ext_resource type="Texture2D" path="res://logo.png" id="1"]\n')
        report = self.json_report()
        self.assertEqual([(i["code"], i["file"]) for i in report["warnings"]], [("texture-3d-not-vram", "ground.png.import")])
        self.assertEqual(report["warnings"][0]["line"], 8)

    def test_android_preset_problems(self) -> None:
        self.project(rendering="scaling_3d/mode=1", x86_64=True)
        self.write("game/quality.gd", "extends Node\nfunc _ready():\n\tget_viewport().scaling_3d_mode = Viewport.SCALING_3D_MODE_FSR2\n")
        report = self.json_report()
        self.assertEqual([e["code"] for e in report["errors"]], ["etc2-astc-disabled"])
        warnings = {(w["code"], w["file"], w["line"]) for w in report["warnings"]}
        self.assertIn(("android-x86-architecture", "export_presets.cfg", 10), warnings)
        self.assertIn(("fsr-without-forward-plus", "project.godot", 9), warnings)
        self.assertIn(("fsr-without-forward-plus", "game/quality.gd", 3), warnings)
        self.assertEqual(self.run_checker().returncode, 1)

    def test_csharp_scripts_that_pick_fsr(self) -> None:
        self.project()
        self.write("Game/Upscale.cs", "using Godot;\n\npublic partial class Upscale : Node\n{\n"
                   "    public override void _Ready() =>\n"
                   "        GetViewport().Scaling3DMode = Viewport.Scaling3DModeEnum.Fsr2;\n}\n")
        self.write("Game/Sharpen.cs", "using Godot;\n\npublic static class Sharpen\n{\n"
                   "    public static void Set(Viewport vp) => vp.Scaling3DMode = Viewport.Scaling3DModeEnum.Fsr;\n}\n")
        self.write("Game/Bilinear.cs", "using Godot;\n\npublic static class Bilinear\n{\n"
                   "    public static void Set(Viewport vp) => vp.Scaling3DMode = Viewport.Scaling3DModeEnum.Bilinear;\n}\n")
        # Build output of a .NET project lives under .godot/mono and is never read.
        self.write(".godot/mono/temp/obj/Debug/Generated.cs", "// Viewport.Scaling3DModeEnum.Fsr2\n")
        report = self.json_report()
        warnings = sorted((w["code"], w["file"], w["line"]) for w in report["warnings"])
        self.assertEqual(warnings, [("fsr-without-forward-plus", "Game/Sharpen.cs", 5),
                                    ("fsr-without-forward-plus", "Game/Upscale.cs", 6)])
        self.assertTrue(all("RenderingServer.GetCurrentRenderingMethod()" in w["fix"] for w in report["warnings"]))
        self.assertTrue(any(w["message"].startswith("sets Scaling3DModeEnum.Fsr2,") for w in report["warnings"]))

    def test_published_csharp_code_passes(self) -> None:
        """The C# quality preset and PerfProbe.cs, as a C# project copies them, raise nothing."""
        self.project(rendering="textures/vram_compression/import_etc2_astc=true\n"
                               "rendering_device/pipeline_cache/save_chunk_size_mb=0.25")
        skill = CHECKER.parents[1]
        section = (skill / "references" / "csharp.md").read_text(encoding="utf-8").split("## 1. One quality preset", 1)[1]
        self.write("Quality.cs", section.split("```csharp\n", 1)[1].split("```", 1)[0])
        self.write("PerfProbe.cs", (skill / "assets" / "PerfProbe.cs").read_text(encoding="utf-8"))
        result = self.run_checker("--strict")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Summary: 0 errors, 0 warnings, 0 notes", result.stdout)

    def test_forward_plus_on_mobile_allows_fsr_and_skips_cache_note(self) -> None:
        self.project(rendering='renderer/rendering_method.mobile="forward_plus"\n'
                               "textures/vram_compression/import_etc2_astc=true\nscaling_3d/mode=1")
        report = self.json_report()
        self.assertEqual(report["warning_count"], 0, report)
        self.assertEqual(report["note_count"], 0, report)

    def test_without_android_preset_only_textures_are_checked(self) -> None:
        self.project(rendering="scaling_3d/mode=1", x86_64=None)
        report = self.json_report()
        self.assertEqual((report["error_count"], report["warning_count"], report["note_count"]), (0, 0, 0))

    def test_text_output_and_truncation(self) -> None:
        self.project(x86_64=True)
        for name in ("a", "b", "c"):
            self.write(f"m/{name}.gltf", json.dumps({"images": [{"uri": f"{name}.png"}]}))
            self.write(f"m/{name}.png", png(64, 64))
            self.write(f"m/{name}.png.import", texture_import())
        result = self.run_checker("--max-issues", "2")
        self.assertRegex(result.stdout, r"(?m)^WARNING export_presets\.cfg:10: ")
        self.assertIn("  fix: ", result.stdout)
        self.assertIn("... and ", result.stdout)
        report = self.json_report("--max-issues", "2")
        self.assertTrue(report["truncated"])
        self.assertEqual(report["warning_count"], 7)
        self.assertEqual(report["tool"], "check_godot_android_perf")
        self.assertGreater(report["files_checked"], 6)

    def test_glb_external_image_and_subfolder_start(self) -> None:
        self.project()
        doc = json.dumps({"images": [{"uri": "skin.png"}]}).encode()
        doc += b" " * (-len(doc) % 4)
        self.write("chars/hero.glb", b"glTF" + struct.pack("<II", 2, 20 + len(doc))
                   + struct.pack("<II", len(doc), 0x4E4F534A) + doc)
        self.write("chars/skin.png", png(256, 256))
        self.write("chars/skin.png.import", texture_import(mode=3, mipmaps=True))
        result = self.run_checker("--json", target=self.root / "chars")
        report = json.loads(result.stdout)
        self.assertEqual([w["code"] for w in report["warnings"]], ["texture-3d-not-vram"])
        self.assertIn("VRAM Uncompressed", report["warnings"][0]["message"])


if __name__ == "__main__":
    unittest.main()
