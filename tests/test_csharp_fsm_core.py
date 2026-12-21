"""godot-csharp-state-machines: the engine-free core under xUnit (dotnet test, no Godot package),
the Godot layer under GodotTestRunner on the Godot 4.8 .NET editor, and every C# block of the
skill's SKILL.md and references compiled and run."""
import json
import os
import re
import subprocess
import tempfile
import textwrap
from pathlib import Path

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet, input_actions

SKILL = ROOT / "skills/godot/godot-csharp-state-machines"
ASSETS = SKILL / "assets"
MD = "skills/godot/godot-csharp-state-machines/SKILL.md"
LAYER = "skills/godot/godot-csharp-state-machines/references/godot-layer.md"
TESTING = "skills/godot/godot-csharp-state-machines/references/testing.md"
RULES = "skills/godot/godot-csharp-state-machines/references/design-rules.md"
MIGRATION = "skills/godot/godot-csharp-state-machines/references/migration.md"
TELEMETRY = ROOT / "skills/godot/godot-telemetry/assets"


def asset(path):
    return (ASSETS / path).read_text(encoding="utf-8")


def core_files(prefix="fsm/core/"):
    return {prefix + path.name: path.read_text(encoding="utf-8") for path in sorted((ASSETS / "core").glob("*.cs"))}


def godot_files(*names):
    return {f"fsm/godot/{name}": asset(f"godot/{name}") for name in names}


def count(pattern, *sources):
    return sum(len(re.findall(pattern, source, re.M)) for source in sources)


def player_logic():
    """SKILL.md Patterns 1 and 2: the engine-free player, as the files of actors/player/logic/."""
    return {
        "actors/player/logic/IPlayer.cs": csharp_snippet(MD, "### 1. The context and the player states", 0),
        "actors/player/logic/PlayerStates.cs": csharp_snippet(MD, "### 1. The context and the player states", 1),
        "actors/player/logic/PlayerBrain.cs": csharp_snippet(MD, "### 2. The director"),
    }


def player_tests():
    """SKILL.md Pattern 6 and references/testing.md: the player's unit tests and its fake."""
    return {
        "PlayerStatesTests.cs": csharp_snippet(MD, "### 6. Unit test of the player"),
        "FakePlayer.cs": csharp_snippet(TESTING, "## A fake actor"),
        "PlayerRulesTests.cs": csharp_snippet(TESTING, "## More player tests"),
    }


PLAYER_SCENE = """\
[gd_scene format=3]

[ext_resource type="Script" path="res://actors/player/Player.cs" id="1"]
[ext_resource type="Script" path="res://fsm/godot/StateMachineNode.cs" id="2"]
[ext_resource type="Script" path="res://actors/player/PlayerAnimation.cs" id="3"]

[sub_resource type="RectangleShape2D" id="shape"]
size = Vector2(16, 16)

[sub_resource type="PlaceholderTexture2D" id="tex"]

[sub_resource type="SpriteFrames" id="frames"]
animations = [{"frames": [{"duration": 1.0, "texture": SubResource("tex")}], "loop": true, "name": &"move", "speed": 5.0}, {"frames": [{"duration": 1.0, "texture": SubResource("tex")}], "loop": false, "name": &"attack", "speed": 5.0}]

[node name="Player" type="CharacterBody2D"]
motion_mode = 1
script = ExtResource("1")

[node name="CollisionShape2D" type="CollisionShape2D" parent="."]
shape = SubResource("shape")

[node name="AttackHitbox" type="Area2D" parent="."]
monitoring = false

[node name="Hurtbox" type="Area2D" parent="."]

[node name="StateMachine" type="Node" parent="."]
script = ExtResource("2")
Mode = 2

[node name="Sprite" type="AnimatedSprite2D" parent="." node_paths=PackedStringArray("Machine")]
sprite_frames = SubResource("frames")
script = ExtResource("3")
Machine = NodePath("../StateMachine")
"""

PLAYER_EXTRA_TESTS = """\
using System.Threading.Tasks;
using Fsm;
using Godot;

public class PlayerExtraTests
{
    private static async Task<(PlayerWiring Wiring, Player Player)> Spawn(TestContext t)
    {
        var wiring = new PlayerWiring();
        var player = t.Load<PackedScene>("res://actors/player/player.tscn").Instantiate<Player>();
        wiring.AddChild(player);
        t.Scratch.AddChild(wiring);
        await t.PhysicsFrames(2);
        return (wiring, player);
    }

    private static async Task Press(TestContext t, string action)
    {
        Input.ActionPress(action);
        await t.PhysicsFrames(2);
        Input.ActionRelease(action);
    }

    [GodotTest]
    public static async Task AnimationFollowsTheState(TestContext t)
    {
        var (_, player) = await Spawn(t);
        await Press(t, "attack");
        t.Equal("attack", player.GetNode<AnimatedSprite2D>("Sprite").Animation.ToString(), "clip");
    }

    [GodotTest]
    public static async Task ARefusedDashShowsOnTheLabel(TestContext t)
    {
        var (_, player) = await Spawn(t);
        var label = new DashNotReady { Machine = player.GetNode<StateMachineNode>("StateMachine") };
        t.Scratch.AddChild(label);
        await Press(t, "dash");
        t.Equal("dash", player.Brain.Current, "dashing");
        await t.PhysicsFrames(15);
        await Press(t, "dash");
        t.Equal("move", player.Brain.Current, "the second dash was refused");
        t.Equal("Dash not ready", label.Text, "label");
        label.QueueFree();
    }

    [GodotTest]
    public static async Task HurtboxHitsKillAndACommandRespawns(TestContext t)
    {
        var (wiring, player) = await Spawn(t);
        var hurtbox = player.GetNode<Area2D>("Hurtbox");
        var attacker = new Area2D();
        t.Scratch.AddChild(attacker);
        hurtbox.EmitSignal(Area2D.SignalName.AreaEntered, attacker);
        t.Equal(("move", 3), (player.Brain.Current, player.Health), "stored until the next tick");
        await t.PhysicsFrames(2);
        t.Equal(("hurt", 2), (player.Brain.Current, player.Health), "first hit");
        hurtbox.EmitSignal(Area2D.SignalName.AreaEntered, attacker);
        hurtbox.EmitSignal(Area2D.SignalName.AreaEntered, attacker);
        await t.PhysicsFrames(2);
        t.Equal("dead", player.Brain.Current, "three hits");
        t.Equal(SendResult.Transitioned, wiring.RunCommand("respawn"), "command");
        await t.PhysicsFrames(2);
        t.Equal(("move", 3), (player.Brain.Current, player.Health), "respawned");
        t.Equal(SendResult.Unhandled, wiring.RunCommand("respwan"), "typo");
    }

    [GodotTest]
    public static async Task DebugViews(TestContext t)
    {
        var (_, player) = await Spawn(t);
        var machine = player.GetNode<StateMachineNode>("StateMachine");
        var label = new StateDebugLabel { Machine = machine };
        t.Scratch.AddChild(label);
        await Press(t, "attack");
        t.Equal("attack\\nmove > attack  tick\\n > move  start", label.Text, "debug label");
        var dump = new MachineDump { Machine = machine };
        t.Scratch.AddChild(dump);
        dump._UnhandledInput(new InputEventKey { Pressed = true, Keycode = Key.F9 });
        t.Check(true, "printed");
    }
}
"""

TELEMETRY_TESTS = """\
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Fsm;
using Fsm.NodeTests;
using Godot;

public class FsmTelemetryTests
{
    [GodotTest]
    public static void WritesTransitionsAndASummary(TestContext t)
    {
        var node = new StateMachineNode { Mode = TickMode.Manual };
        node.AddChild(new FsmTelemetry { Transitions = true });
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampBrain.Define().Build(new Lamp());
        node.Run(machine);
        node.Fire("toggle");
        node.Tick(0.3);
        machine.Stop();
        Telemetry.Instance.Flush();
        var events = new List<JsonElement>();
        foreach (string line in System.IO.File.ReadAllLines(ProjectSettings.GlobalizePath(Telemetry.Instance.FilePath)))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            if (document.RootElement.GetProperty("event").GetString().StartsWith("fsm_"))
                events.Add(document.RootElement.Clone());
        }
        string Kinds(JsonElement e) => e.GetProperty("data").GetProperty("kind").GetString();
        var moves = events.Where(e => e.GetProperty("event").GetString() == "fsm_transition").ToList();
        t.Equal("start,change,change,stop", string.Join(",", moves.Select(Kinds)), "fsm_transition kinds");
        JsonElement off = moves[2].GetProperty("data");
        t.Equal("lamp glow off tick 300", $"{off.GetProperty("machine").GetString()} {off.GetProperty("from").GetString()} "
            + $"{off.GetProperty("to").GetString()} {off.GetProperty("cause").GetString()} {off.GetProperty("in_state_ms").GetInt32()}",
            "glow to off");
        JsonElement summary = events.Single(e => e.GetProperty("event").GetString() == "fsm_summary").GetProperty("data");
        t.Equal(300, summary.GetProperty("run_ms").GetInt32(), "run_ms");
        t.Equal(2, summary.GetProperty("transitions").GetInt32(), "transitions");
        t.Equal(300, summary.GetProperty("states").GetProperty("glow").GetProperty("ms").GetInt32(), "ms in glow");
        t.Equal(2, summary.GetProperty("states").GetProperty("off").GetProperty("entries").GetInt32(), "entries of off");
    }

    [GodotTest]
    public static void ALoopIsReportedAndTheMachineGoesOn(TestContext t)
    {
        var node = new StateMachineNode();
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampBrain.Define().Build(new Lamp());
        node.Run(machine);
        var reasons = new List<string>();
        node.Connect(StateMachineNode.SignalName.TransitionBlocked,
            Callable.From<StringName, StringName, StringName>((from, to, reason) => reasons.Add(reason)));
        void Bounce(TransitionRecord r)
        {
            if (r.Kind == TransitionKind.Change)
                machine.Fire("toggle");
        }
        machine.Transitioned += Bounce;
        node.Fire("toggle");
        machine.Transitioned -= Bounce;
        t.Equal("loop", string.Join(",", reasons), "TransitionBlocked reason");
        t.Equal(1, machine.Metrics.Loops, "loops");
        t.Equal(SendResult.Transitioned, node.Fire("toggle"), "still usable");
    }
}
"""


SWING_TESTS = """\
using Fsm;
using Xunit;

public sealed class ComboState : State<IPlayer> { }

public class SwingTests
{
    private const double Frame = 1.0 / 60.0;

    private static void Run(StateMachine<IPlayer> brain, double seconds)
    {
        for (int i = 0; i < (int)System.Math.Round(seconds / Frame); i++)
            brain.Tick(Frame);
    }

    private static StateMachine<IPlayer> Combo(FakePlayer player)
    {
        StateMachine<IPlayer> brain = new StateMachineBuilder<IPlayer>("combo")
            .Add<MoveState>()
            .Add<ComboState>(combo => combo.Add<Swing1State>().Add<Swing2State>().Add<Swing3State>().Initial<Swing1State>())
            .Initial<ComboState>()
            .Build(player);
        brain.Start();
        return brain;
    }

    [Fact]
    public void EachPressChainsTheNextMemberOfTheFamily()
    {
        var player = new FakePlayer();
        StateMachine<IPlayer> brain = Combo(player);
        player.AttackPressed = true;
        Run(brain, 0.3);
        Assert.Equal("combo/swing2", brain.CurrentPath);
        Assert.True(brain.IsIn<ComboState>());
        Assert.False(brain.IsIn<SwingState>());
        player.AttackPressed = true;
        Run(brain, 0.3);
        Assert.Equal("swing3", brain.Current);
        player.AttackPressed = true;
        Run(brain, 0.5);
        Assert.Equal("swing1>swing2>swing3>move", brain.Log.Path());
        Assert.False(player.HitboxOn);
    }

    [Fact]
    public void LeavingMidSwingTurnsTheHitboxOff()
    {
        var player = new FakePlayer();
        StateMachine<IPlayer> brain = Combo(player);
        brain.Tick(Frame);
        Assert.True(player.HitboxOn);
        brain.Stop();
        Assert.False(player.HitboxOn);       // SwingState.Exit() ran
    }
}
"""


class CoreUnderXunit(DotnetExampleCase):
    def test_core_suite_passes_without_godot(self):
        suite = asset("tests/FsmCoreTests.cs")
        files = core_files()
        files["FsmCoreTests.cs"] = suite
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", suite))

    def test_core_files_never_use_godot(self):
        for path in (ASSETS / "core").glob("*.cs"):
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"(?m)^\s*using Godot", path.name)
            self.assertTrue(source.startswith("// godot-csharp-state-machines core v1."), path.name)

    def test_player_logic_and_its_tests(self):
        files = core_files()
        files.update(player_logic())
        files.update(player_tests())
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", *player_tests().values()))

    def test_boss_migration_example(self):
        files = core_files()
        files["BossLogic.cs"] = csharp_snippet(MIGRATION, "## A boss with a dozen states")
        files["BossTests.cs"] = csharp_snippet(MIGRATION, "## Testing the boss")
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", files["BossTests.cs"]))

    def test_state_family_example(self):
        files = core_files()
        files.update(player_logic())
        files["actors/player/logic/SwingStates.cs"] = csharp_snippet(RULES, "## A family of similar states")
        files["FakePlayer.cs"] = csharp_snippet(TESTING, "## A fake actor")
        files["SwingTests.cs"] = SWING_TESTS
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", SWING_TESTS))

    def test_renamed_state_keeps_its_id(self):
        files = core_files()
        files["IPlayer.cs"] = csharp_snippet(MD, "### 1. The context and the player states", 0)
        files["DashState.cs"] = csharp_snippet(RULES, "## Ids and versioning")
        files["IdTests.cs"] = textwrap.dedent("""\
            using Fsm;
            using Xunit;

            public class IdTests
            {
                [Fact]
                public void TheOverrideWins() => Assert.Equal("dodge", new StateMachineBuilder<IPlayer>("ids")
                    .Add<DashState>().Initial<DashState>().Build(new NullPlayer()).Get<DashState>().Id);
            }

            public sealed class NullPlayer : IPlayer
            {
                public bool HasMoveInput => false;
                public double DashCooldownLeft => 0;
                public int Health => 1;
                public bool ConsumeAttack() => false;
                public bool ConsumeDash() => false;
                public void Walk() { }
                public void BeginDash() { }
                public void DashStep() { }
                public void EndDash() { }
                public void SetAttackHitbox(bool on) { }
                public void Revive() { }
            }
        """)
        self.run_xunit(files, expect_passed=1)


class UnitProjectTemplate(DotnetExampleCase):
    """assets/tests/Fsm.Unit.csproj in the folder layout the skill describes."""

    def layout(self, directory, logic_extra=""):
        files = core_files()
        files.update(player_logic())
        files["actors/player/logic/PlayerBrain.cs"] += logic_extra
        files["tests/Unit/Fsm.Unit.csproj"] = asset("tests/Fsm.Unit.csproj")
        files["tests/Unit/FsmCoreTests.cs"] = asset("tests/FsmCoreTests.cs")
        for name, source in player_tests().items():
            files["tests/Unit/" + name] = source
        files["tests/Unit/NuGet.Config"] = ('<configuration><packageSources><clear/>'
                                           '<add key="nuget.org" value="https://api.nuget.org/v3/index.json"/>'
                                           '</packageSources></configuration>\n')
        for name, content in files.items():
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return files

    def dotnet_test(self, directory):
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
        done = subprocess.run(["dotnet", "test", "tests/Unit", "--disable-build-servers", "-nologo"], cwd=directory,
                              capture_output=True, env=env, encoding="utf-8", errors="replace", timeout=300)
        return done.returncode, done.stdout + done.stderr

    def test_template_runs_the_core_and_the_logic(self):
        with tempfile.TemporaryDirectory() as directory:
            files = self.layout(directory)
            code, log = self.dotnet_test(directory)
            self.assertEqual(code, 0, log)
            expected = count(r"^\s*\[Fact\]", *(v for k, v in files.items() if k.startswith("tests/Unit/")))
            self.assertRegex(log, rf"Failed:\s+0, Passed:\s+{expected}, Skipped:\s+0")

    def test_template_rejects_godot_in_logic(self):
        with tempfile.TemporaryDirectory() as directory:
            self.layout(directory, logic_extra="\ninternal static class Leak { public static object Make() => new Godot.Node(); }\n")
            code, log = self.dotnet_test(directory)
            self.assertNotEqual(code, 0, log)
            self.assertIn("CS0246: The type or namespace name 'Godot' could not be found", log)


class GodotLayer(DotnetExampleCase):
    def node_files(self):
        files = core_files()
        files.update(godot_files("StateMachineNode.cs", "StateDebugLabel.cs"))
        return files

    def test_node_template_tests(self):
        tests = asset("tests/StateMachineNodeTests.cs")
        files = self.node_files()
        files["tests/SignalLog.cs"] = asset("tests/SignalLog.cs")
        self.run_csharp(files, tests, expect_passed=count(r"^\s*\[GodotTest\]", tests))

    def test_player_scene_and_listeners(self):
        files = self.node_files()
        files.update(player_logic())
        files.update({
            "actors/player/Player.cs": csharp_snippet(MD, "### 3. The actor hosts the machine"),
            "actors/player/Player.Actions.cs": csharp_snippet(LAYER, "## The rest of the player"),
            "actors/player/PlayerAnimation.cs": csharp_snippet(MD, "### 4. Signals out"),
            "actors/player/PlayerWiring.cs": csharp_snippet(MD, "### 5. Events in"),
            "actors/player/player.tscn": PLAYER_SCENE,
            "ui/DashNotReady.cs": csharp_snippet(LAYER, "## Listening without leaks"),
            "debug/MachineDump.cs": csharp_snippet(LAYER, "## Seeing the state while the game runs"),
            "tests/PlayerSceneTests.cs": csharp_snippet(TESTING, "## The engine tests"),
        })
        expected = count(r"^\s*\[GodotTest\]", files["tests/PlayerSceneTests.cs"], PLAYER_EXTRA_TESTS)
        log = self.run_csharp(files, PLAYER_EXTRA_TESTS, expect_passed=expected,
                              project_settings=input_actions("move_left", "move_right", "move_up", "move_down",
                                                             "attack", "dash"))
        self.assertIn("flowchart LR", log)
        self.assertIn("any -.->|hp_zero| s_dead", log)
        self.assertIn("s_move -->|1| s_attack", log)

    def test_telemetry_bridge_and_loop_error(self):
        files = self.node_files()
        files.update(godot_files("FsmTelemetry.cs"))
        files["tests/StateMachineNodeTests.cs"] = asset("tests/StateMachineNodeTests.cs")
        files["tests/SignalLog.cs"] = asset("tests/SignalLog.cs")
        for name in ("Telemetry.cs", "TelemetryFrameStats.cs", "TelemetryErrorLogger.cs"):
            files[name] = (TELEMETRY / name).read_text(encoding="utf-8")
        settings = ('[autoload]\nTelemetry="*res://Telemetry.cs"\n'
                    "[telemetry]\nrequire_consent.editor=false\ndetail=2\n")
        log = self.run_csharp(files, TELEMETRY_TESTS, expect_passed=2, filter_="FsmTelemetryTests",
                              project_settings=settings, allowed_errors=r"stopped a transition loop")
        self.assertRegex(log, r"(?m)^\s*ERROR:.*machine 'lamp' stopped a transition loop")
