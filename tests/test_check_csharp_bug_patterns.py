"""End-to-end godot-csharp-bug-patterns checker: every rule on fixtures, and on the catalog's own code."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "godot" / "godot-csharp-bug-patterns"
CHECKER = SKILL / "scripts" / "check_csharp_bug_patterns.py"
CATALOG = SKILL / "references" / "catalog.md"

PROJECT = 'config_version=5\n\n[application]\n\nconfig/name="Fixture"\n'


def catalog_block(heading: str, index: int) -> str:
    section = CATALOG.read_text(encoding="utf-8").split(heading, 1)[1]
    return re.findall(r"```csharp\n(.*?)```", section, re.S)[index]


class CheckCSharpBugPatternsTests(unittest.TestCase):
    def check(self, files: dict[str, str], *args: str, project: str = PROJECT) -> tuple[int, dict]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if project is not None:
                (root / "project.godot").write_text(project, encoding="utf-8")
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(textwrap.dedent(content), encoding="utf-8")
            done = subprocess.run([sys.executable, str(CHECKER), str(root), "--json", "--max-issues", "0", *args],
                                  capture_output=True, text=True)
        report = json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}
        return done.returncode, report

    def codes(self, files: dict[str, str], **kwargs) -> list[tuple[str, str, int]]:
        code, report = self.check(files, **kwargs)
        self.assertEqual(code, 0, report)
        return [(i["code"], i["file"], i["line"]) for i in report["warnings"] + report["notes"]]

    def test_help_and_bad_targets(self):
        done = subprocess.run([sys.executable, str(CHECKER), "--help"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        self.assertIn("timer-process-always", CHECKER.read_text(encoding="utf-8"))
        self.assertIn("exit codes", done.stdout)
        code, _ = self.check({"Main.cs": "class Main {}"}, project=None)
        self.assertEqual(code, 2)
        code, _ = self.check({"main.gd": "extends Node\n"})
        self.assertEqual(code, 2, "a project with no .cs files is the wrong kind of project")

    def test_timer_rule(self):
        found = self.codes({"Boss.cs": """\
            using Godot;
            public partial class Boss : Node
            {
                // GetTree().CreateTimer(9) in a comment is ignored
                public void A() => GetTree().CreateTimer(1.6).Timeout += () => GD.Print("CreateTimer(");
                public void B() => GetTree().CreateTimer(1.6, false).Timeout += Done;
                public void C() => GetTree().CreateTimer(1.6, processAlways: false).Timeout += Done;
                public void D() => GetTree().CreateTimer(
                    1.6,
                    processInPhysics: true).Timeout += Done;
                private void Done() { }
            }
        """})
        self.assertEqual([(c, line) for c, _, line in found], [("timer-process-always", 5), ("timer-process-always", 8)])

    def test_tool_scripts_are_skipped_for_timers_and_subscriptions(self):
        found = self.codes({"tools/Bot.cs": """\
            using Godot;
            public partial class Bot : SceneTree
            {
                public override void _Initialize()
                {
                    CreateTimer(2.0).Timeout += () => Quit();
                    GameFlow.Instance.FlowChanged += s => GD.Print(s);
                }
            }
        """})
        self.assertEqual(found, [])

    def test_level_scaled_formula(self):
        found = self.codes({"Weapon.cs": """\
            using Godot;
            public partial class Weapon : Node
            {
                public float A => 0.18f * (1.0f - 0.15f * GameState.Instance.UpgradeLevel("blaster"));
                public float B(int level) => 0.18f * (1 - level * Step);
                public float C(int level) { int clamped = Mathf.Clamp(level, 0, 3); return 0.18f * (1f - 0.15f * clamped); }
                public float D(int level) { level = Mathf.Clamp(level, 0, 3); return 0.18f * (1f - 0.15f * level); }
                public float E(float t) => 1.0f - t * t;                       // an easing curve, not a level
                public float F(int waveCount) => 1.0f - 0.1f * Mathf.Clamp(waveCount, 0, 5);
                const float Step = 0.15f;
            }
        """})
        self.assertEqual([(c, line) for c, _, line in found], [("level-scaled-formula", 4), ("level-scaled-formula", 5)])
        code, report = self.check({"Weapon.cs": "class W { float A => 1.0f - 0.15f * UpgradeLevel(\"blaster\"); }"})
        self.assertIn('UpgradeLevel("blaster")', report["warnings"][0]["message"], "messages quote the code as written")

    def test_parse_rule(self):
        found = self.codes({"Expr.cs": """\
            using System.Globalization;
            class Expr
            {
                double A(string s) => double.Parse(s, CultureInfo.InvariantCulture);
                bool B(string s, out double v) => double.TryParse(s, out v);
                int C(string s) => int.Parse(s);
                string D => "double.Parse(x)";
            }
        """})
        self.assertEqual([(c, line) for c, _, line in found], [("parse-throws", 4), ("parse-throws", 6)])

    def test_joypad_device_rule(self):
        found = self.codes({"Bindings.cs": """\
            using Godot;
            static class Bindings
            {
                static void Add(string a, InputEvent e) => InputMap.ActionAddEvent(a, e);
                static InputEventJoypadButton Button(JoyButton b) => new() { ButtonIndex = b };
                static InputEventJoypadMotion Axis(JoyAxis a, float v) => new() { Axis = a, AxisValue = v, Device = -1 };
                static void Jump() => Add("jump", new InputEventJoypadButton { ButtonIndex = JoyButton.A });
            }
        """, "Probe.cs": """\
            using Godot;
            static class Probe { static bool Pressed() => new InputEventJoypadButton { ButtonIndex = JoyButton.A }.IsAction("jump"); }
        """})
        self.assertEqual([(c, f, line) for c, f, line in found],
                         [("joypad-device-default", "Bindings.cs", 5), ("joypad-device-default", "Bindings.cs", 7)])

    def test_slide_collision_count(self):
        found = self.codes({"Golem.cs": """\
            using Godot;
            public partial class Golem : CharacterBody3D
            {
                bool A() => GetSlideCollisionCount() > 0;
                bool B() => GetSlideCollisionCount() > 2;
            }
        """})
        self.assertEqual([(c, line) for c, _, line in found], [("slide-collision-count", 4)])

    def test_position_after_add_child(self):
        found = self.codes({"Beam.cs": """\
            using Godot;
            public partial class Beam : Node3D
            {
                public override void _Ready() => Events.Sound("teleport", GlobalPosition);
            }
        """, "Quiet.cs": """\
            using Godot;
            public partial class Quiet : Node3D
            {
                public override void _Ready() { Name = "quiet"; }
            }
        """, "Spawner.cs": """\
            using Godot;
            static class Spawner
            {
                static void A(Node parent, Vector3 at)
                {
                    var beam = new Beam();
                    parent.AddChild(beam);
                    beam.GlobalPosition = at;
                }
                static void B(Node3D parent, Vector3 at)
                {
                    var beam = new Beam { Position = parent.ToLocal(at) };
                    parent.AddChild(beam);
                }
                static void C(Node parent, Vector3 at)
                {
                    var quiet = new Quiet();
                    parent.AddChild(quiet);
                    quiet.GlobalPosition = at;
                }
            }
        """})
        self.assertEqual([(c, f, line) for c, f, line in found], [("position-after-add-child", "Spawner.cs", 7)])

    def test_subscriptions(self):
        files = {
            "project.godot": "",
            "core/Events.cs": "using Godot; public partial class Events : Node { public static Events Bus; }",
            "core/InputDevice.cs": "using System; public static class InputDevice { public static event Action<int> Changed; }",
            "core/Flow.cs": """\
                using Godot;
                public partial class Flow : Node
                {
                    public static Flow Instance;
                    public override void _Ready() => Events.Bus.PlayerDied += () => GD.Print("dead");
                }
            """,
            "ui/Hud.cs": """\
                using Godot;
                public partial class Hud : Node
                {
                    public override void _Ready()
                    {
                        Events.Bus.PlayerDied += OnDied;
                        Flow.Instance.Changed += OnFlow;
                        InputDevice.Changed += OnDevice;
                    }
                    public override void _ExitTree()
                    {
                        Events.Bus.PlayerDied -= OnDied;
                        InputDevice.Changed -= OnDevice;
                    }
                    void OnDied() { }
                    void OnFlow(string s) { }
                    void OnDevice(int d) { }
                }
            """,
        }
        project = PROJECT + '\n[autoload]\n\nEvents="*res://core/Events.cs"\nFlow="*res://core/Flow.cs"\n'
        files.pop("project.godot")
        found = self.codes(files, project=project)
        self.assertEqual([(c, f, line) for c, f, line in found], [("bus-subscription-leak", "ui/Hud.cs", 7)],
                         "Flow is an autoload (skipped); Hud removes PlayerDied and Changed, not Flow.Changed")
        found = self.codes({"ui/Pad.cs": """\
            using Godot;
            public partial class Pad : Node
            {
                public override void _Ready() => InputDevice.Changed += d => GD.Print(d);
            }
        """, "core/InputDevice.cs": "using System; public static class InputDevice { public static event Action<int> Changed; }"})
        self.assertEqual([(c, line) for c, _, line in found], [("bus-subscription-leak", 4)])

    def test_vector_zero_note_and_exit_codes(self):
        files = {"Audio.cs": """\
            using Godot;
            class Audio
            {
                void Play(Vector3 at) { if (at == Vector3.Zero) { } }
                float Ui() => GetTree().CreateTimer(1.0).TimeLeft;
            }
        """}
        code, report = self.check(files)
        self.assertEqual(code, 0)
        self.assertEqual(report["tool"], "check_csharp_bug_patterns")
        self.assertEqual((report["warning_count"], report["note_count"]), (1, 1))
        self.assertEqual(report["notes"][0]["code"], "vector-zero-sentinel")
        for key in ("schema", "root", "files_checked", "error_count", "errors", "warnings", "truncated"):
            self.assertIn(key, report)
        code, _ = self.check(files, "--strict")
        self.assertEqual(code, 1, "--strict fails on warnings")
        code, report = self.check(files, "--max-issues", "1")
        self.assertTrue(report["truncated"])
        self.assertEqual(report["warning_count"], 1, "totals do not change with --max-issues")

    def test_catalog_bad_blocks_are_found_and_fixed_blocks_are_clean(self):
        cases = [
            ("## 1. Values outside their range", "FireRate.cs", "level-scaled-formula"),
            ("## 4. Delayed work that outlives its context", "Mortar.cs", "timer-process-always"),
            ("## 8. Engine defaults that are not neutral", "Bindings.cs", "joypad-device-default"),
            ("## 9. What _Ready sees", "SpawnFlash.cs", "position-after-add-child"),
        ]
        for heading, name, rule in cases:
            with self.subTest(heading):
                bad = self.codes({name: catalog_block(heading, 0)})
                fixed = self.codes({name: catalog_block(heading, 1)})
                self.assertEqual([c for c, _, _ in bad], [rule])
                self.assertEqual(fixed, [], "the Fixed block raises nothing")


if __name__ == "__main__":
    unittest.main()
