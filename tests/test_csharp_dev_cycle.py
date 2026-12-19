"""C# versions of godot-dev-cycle (references/csharp.md), and the gate on a C# project."""
import os
import subprocess
import sys
from pathlib import Path

from tests.csharp_harness import EDITOR, NUGET_CACHE, ROOT, DotnetExampleCase, csharp_snippet

CS = "skills/godot/godot-dev-cycle/references/csharp.md"
GATE = ROOT / "skills/godot/godot-dev-cycle/scripts/run_gate.py"

# The C# twin of tests/test_run_gate.py's GDScript game.
GAME = {
    "project.godot": ('config_version=5\n[application]\nconfig/name="Examples"\nrun/main_scene="res://main.tscn"\n'
                      '[autoload]\nGameState="*res://autoload/GameState.cs"\n'
                      '[dotnet]\nproject/assembly_name="Examples"\n'
                      '[input]\njump={"deadzone": 0.2, "events": []}\n'
                      '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'),
    "Main.cs": 'using Godot;\n\npublic partial class Main : Node\n{\n    public override void _Ready() => GD.Print("GAME_READY");\n}\n',
    "main.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://Main.cs" id="1"]\n'
                 '[node name="Main" type="Node"]\nscript = ExtResource("1")\n',
    "world/Door.cs": """using Godot;

public partial class Door : Node2D
{
    [Signal] public delegate void OpenedEventHandler();

    public bool IsOpen { get; private set; }

    public void UseKey(bool hasKey)
    {
        if (!hasKey || IsOpen)
            return;
        IsOpen = true;
        EmitSignal(SignalName.Opened);
    }
}
""",
    "world/door.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://world/Door.cs" id="1"]\n'
                       '[node name="Door" type="Node2D"]\nscript = ExtResource("1")\n',
    "tests/levels/Jumper.cs": """using Godot;

public partial class Jumper : CharacterBody2D
{
    public override void _PhysicsProcess(double delta)
    {
        Velocity += GetGravity() * (float)delta;
        if (Input.IsActionJustPressed("jump") && IsOnFloor())
            Velocity = Velocity with { Y = -400f };
        MoveAndSlide();
    }
}
""",
    "tests/levels/crate_gap.tscn": """[gd_scene format=3]
[ext_resource type="Script" path="res://tests/levels/Jumper.cs" id="1"]
[sub_resource type="RectangleShape2D" id="floor"]
size = Vector2(400, 20)
[sub_resource type="RectangleShape2D" id="body"]
size = Vector2(16, 16)
[node name="CrateGap" type="Node2D"]
[node name="Floor" type="StaticBody2D" parent="."]
[node name="Shape" type="CollisionShape2D" parent="Floor"]
shape = SubResource("floor")
[node name="Player" type="CharacterBody2D" parent="."]
position = Vector2(0, -19)
script = ExtResource("1")
[node name="Shape" type="CollisionShape2D" parent="Player"]
shape = SubResource("body")
""",
    "enemies/EnemyStats.cs": """using Godot;

public partial class EnemyStats : Resource
{
    [Export] public int MaxHealth { get; set; } = 3;
    [Export] public float Speed { get; set; } = 60f;
}
""",
    "enemies/slime_stats.tres": ('[gd_resource type="Resource" format=3]\n'
                                 '[ext_resource type="Script" path="res://enemies/EnemyStats.cs" id="1"]\n'
                                 '[resource]\nscript = ExtResource("1")\nMaxHealth = 3\n'),
    "enemies/king_slime_stats.tres": ('[gd_resource type="Resource" format=3]\n'
                                      '[ext_resource type="Script" path="res://enemies/EnemyStats.cs" id="1"]\n'
                                      '[resource]\nscript = ExtResource("1")\nMaxHealth = 20\n'),
    "enemies/Slime.cs": """using Godot;

public partial class Slime : CharacterBody2D
{
    [Signal] public delegate void DiedEventHandler();

    [Export] public EnemyStats Stats { get; set; }
    public int Health { get; private set; }

    public override void _Ready() => Health = Stats.MaxHealth;

    public void TakeDamage(int amount)
    {
        if (Health <= 0)
            return;
        Health = Mathf.Max(Health - amount, 0);
        if (Health == 0)
            EmitSignal(SignalName.Died);
    }
}
""",
    "enemies/slime.tscn": """[gd_scene format=3]
[ext_resource type="Script" path="res://enemies/Slime.cs" id="1"]
[ext_resource type="Resource" path="res://enemies/slime_stats.tres" id="2"]
[sub_resource type="CircleShape2D" id="shape"]
[node name="Slime" type="CharacterBody2D"]
script = ExtResource("1")
Stats = ExtResource("2")
[node name="CollisionShape2D" type="CollisionShape2D" parent="."]
shape = SubResource("shape")
[node name="Hurtbox" type="Area2D" parent="."]
""",
    "rules/Combat.cs": ("public static class Combat\n{\n"
                        "    public static int Damage(int attack, int defense) => System.Math.Max(attack - defense, 1);\n}\n"),
    "ui/MainMenu.cs": ('using Godot;\n\npublic partial class MainMenu : Control\n{\n'
                       '    public override void _Ready() => GetNode<Button>("Buttons/Play").GrabFocus();\n}\n'),
    "ui/main_menu.tscn": """[gd_scene format=3]
[ext_resource type="Script" path="res://ui/MainMenu.cs" id="1"]
[node name="MainMenu" type="Control"]
layout_mode = 3
anchors_preset = 15
anchor_right = 1.0
anchor_bottom = 1.0
grow_horizontal = 2
grow_vertical = 2
script = ExtResource("1")
[node name="Buttons" type="VBoxContainer" parent="."]
layout_mode = 1
anchors_preset = 8
anchor_left = 0.5
anchor_top = 0.5
anchor_right = 0.5
anchor_bottom = 0.5
offset_left = -60.0
offset_top = -40.0
offset_right = 60.0
offset_bottom = 40.0
[node name="Play" type="Button" parent="Buttons"]
layout_mode = 2
text = "Play"
[node name="Quit" type="Button" parent="Buttons"]
layout_mode = 2
text = "Quit"
""",
    "player/player.tscn": """[gd_scene format=3]
[sub_resource type="Animation" id="idle"]
resource_name = "idle"
length = 0.5
loop_mode = 1
[sub_resource type="Animation" id="run"]
resource_name = "run"
length = 0.5
loop_mode = 1
[sub_resource type="Animation" id="attack"]
resource_name = "attack"
length = 0.3
[sub_resource type="AnimationLibrary" id="lib"]
_data = {
&"attack": SubResource("attack"),
&"idle": SubResource("idle"),
&"run": SubResource("run")
}
[node name="Player" type="CharacterBody2D"]
[node name="AnimationPlayer" type="AnimationPlayer" parent="."]
libraries = {
&"": SubResource("lib")
}
""",
    "autoload/GameState.cs": """using Godot;

public partial class GameState : Node
{
    [Signal] public delegate void ScoreChangedEventHandler(int value);

    public int Score { get; private set; }

    public void AddScore(int points)
    {
        Score += points;
        EmitSignal(SignalName.ScoreChanged, Score);
    }

    public void Reset() => Score = 0;
}
""",
    "save/SaveGame.cs": """using Godot;

public record SaveData(int Coins, int Level);

public static class SaveGame
{
    public static void Write(string path, SaveData data)
    {
        var file = new ConfigFile();
        file.SetValue("player", "coins", data.Coins);
        file.SetValue("player", "level", data.Level);
        file.Save(path);
    }

    public static SaveData Read(string path)
    {
        var file = new ConfigFile();
        file.Load(path);                             // a missing file leaves it empty, so the defaults apply
        return new SaveData((int)file.GetValue("player", "coins", 0), (int)file.GetValue("player", "level", 1));
    }
}
""",
}

TESTS = {
    "tests/DoorTests.cs": "## 1. A test for one element",
    "tests/PlayerJumpTests.cs": "## 2. Input and physics in a test",
    "tests/SlimeTests.cs": "## Scene",
    "tests/CombatTests.cs": "## Rules with no nodes",
    "tests/EnemyStatsTests.cs": "## Resource",
    "tests/MainMenuTests.cs": "## UI screen",
    "tests/PlayerAnimationTests.cs": "## Animation",
    "tests/GameStateTests.cs": "## Autoload",
    "tests/SaveGameTests.cs": "## Save data",
}
TEST_COUNT = 14


def game_files():
    files = dict(GAME)
    for name, heading in TESTS.items():
        files[name] = csharp_snippet(CS, heading)
    return files


class DevCycleCSharpExamples(DotnetExampleCase):
    def test_published_csharp_patterns_and_recipes_pass(self):
        self.run_csharp(game_files(), expect_passed=TEST_COUNT)

    def test_gate_on_a_csharp_project(self):
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", NUGET_PACKAGES=str(NUGET_CACHE))

        def gate(project, *args):
            done = subprocess.run([sys.executable, str(GATE), str(project), "--godot", str(Path(EDITOR).resolve()), *args],
                                  capture_output=True, encoding="utf-8", errors="replace", timeout=600, env=env)
            return done.returncode, done.stdout + done.stderr

        with self.dotnet_project(game_files()) as project:
            code, out = gate(project.path, "--marker", "GAME_READY")
            self.assertEqual(code, 0, out)
            self.assertRegex(out, r"PASS\s+build")
            self.assertRegex(out, rf"PASS\s+cs-tests\s+\S+\s+Results: {TEST_COUNT} passed, 0 failed")
            self.assertRegex(out, r"PASS\s+smoke")
            # The C# runner passes a test that logs an engine error; the gate reads the log and fails it.
            noisy = project.path / "tests/NoisyTests.cs"
            noisy.write_text("using Godot;\n\npublic class NoisyTests\n{\n    [GodotTest]\n"
                             "    public static void LogsAnError(TestContext t)\n    {\n"
                             "        GD.PushError(\"inventory slot out of range\");\n"
                             "        t.Check(true, \"still checks\");\n    }\n}\n", encoding="utf-8")
            code, out = gate(project.path)
            self.assertEqual(code, 1, out)
            self.assertRegex(out, r"FAIL\s+cs-tests\s+\S+\s+ERROR: inventory slot out of range")
            code, out = gate(project.path, "--allow-error", "inventory slot out of range")
            self.assertEqual(code, 0, out)
            noisy.unlink()
            combat = project.path / "rules/Combat.cs"
            combat.write_text(combat.read_text(encoding="utf-8").replace("attack - defense, 1)", "attack - defense, 0)"),
                              encoding="utf-8")
            code, out = gate(project.path)
            self.assertEqual(code, 1, out)
            self.assertRegex(out, r"FAIL\s+cs-tests")
            combat.write_text("public static class Combat { broken }\n", encoding="utf-8")
            code, out = gate(project.path)
            self.assertEqual(code, 1, out)
            self.assertRegex(out, r"FAIL\s+build")
