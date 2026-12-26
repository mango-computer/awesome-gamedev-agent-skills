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
CORE = "skills/godot/godot-csharp-state-machines/references/core-semantics.md"
TESTING = "skills/godot/godot-csharp-state-machines/references/testing.md"
RULES = "skills/godot/godot-csharp-state-machines/references/design-rules.md"
MIGRATION = "skills/godot/godot-csharp-state-machines/references/migration.md"
STATS = "skills/godot/godot-csharp-state-machines/references/stats-and-modifiers.md"
TELEMETRY = ROOT / "skills/godot/godot-telemetry/assets"


def asset(path):
    return (ASSETS / path).read_text(encoding="utf-8")


def core_files(prefix="fsm/core/"):
    return {prefix + path.name: path.read_text(encoding="utf-8") for path in sorted((ASSETS / "core").glob("*.cs"))}


def stats_files():
    return {"stats/core/" + path.name: path.read_text(encoding="utf-8") for path in sorted((ASSETS / "stats/core").glob("*.cs"))}


def stats_godot_files(*names):
    return {f"stats/godot/{name}": asset(f"stats/godot/{name}") for name in names}


def godot_files(*names):
    return {f"fsm/godot/{name}": asset(f"godot/{name}") for name in names}


def count(pattern, *sources):
    return sum(len(re.findall(pattern, source, re.M)) for source in sources)


def player_logic():
    """SKILL.md Patterns 1-4: the engine-free player, as the files of actors/player/logic/."""
    return {
        "actors/player/logic/PlayerIO.cs": csharp_snippet(MD, "### 1. Input, senses and orders"),
        "actors/player/logic/PlayerModel.cs": csharp_snippet(MD, "### 2. The model"),
        "actors/player/logic/PlayerStates.cs": csharp_snippet(MD, "### 3. States bring their own entries"),
        "actors/player/logic/PlayerCore.cs": csharp_snippet(MD, "### 4. The composition and the core"),
    }


def player_tests():
    """references/testing.md: the player's unit tests and its simulated body."""
    return {
        "PlayerCoreTests.cs": csharp_snippet(TESTING, "## A first test of the whole player"),
        "PlayerSim.cs": csharp_snippet(TESTING, "## A simulated body"),
        "PlayerRulesTests.cs": csharp_snippet(TESTING, "## More player tests"),
        "CompositionTests.cs": csharp_snippet(TESTING, "## Checking the composition"),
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
    private static async Task<Player> Spawn(TestContext t)
    {
        var player = t.Load<PackedScene>("res://actors/player/player.tscn").Instantiate<Player>();
        t.Scratch.AddChild(player);
        await t.PhysicsFrames(2);
        return player;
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
        Player player = await Spawn(t);
        await Press(t, "attack");
        t.Equal("attack", player.GetNode<AnimatedSprite2D>("Sprite").Animation.ToString(), "clip");
    }

    [GodotTest]
    public static async Task ARefusedDashShowsOnTheLabel(TestContext t)
    {
        Player player = await Spawn(t);
        t.Check(player.Unlock(Ability.Dash), "the dash is an ability");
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
    public static async Task HurtboxHitsKillAndAFiredRespawnTeleportsBack(TestContext t)
    {
        Player player = await Spawn(t);
        var hurtbox = player.GetNode<Area2D>("Hurtbox");
        var attacker = new Area2D { Position = new Vector2(40f, 0f) };
        t.Scratch.AddChild(attacker);
        hurtbox.EmitSignal(Area2D.SignalName.AreaEntered, attacker);
        t.Equal(("move", 3), (player.Brain.Current, player.Health), "recorded until the next step");
        await t.PhysicsFrames(2);
        t.Equal(("hurt", 2), (player.Brain.Current, player.Health), "first hit");
        for (int i = 0; i < 2; i++)
        {
            await t.Seconds(0.9);                        // past the invulnerability
            hurtbox.EmitSignal(Area2D.SignalName.AreaEntered, attacker);
            await t.PhysicsFrames(2);
        }
        t.Equal(("dead", 0), (player.Brain.Current, player.Health), "three hits");
        t.Check(player.Position.X < -5f, $"pushed away from the attacker (x = {player.Position.X:0})");
        var machine = player.GetNode<StateMachineNode>("StateMachine");
        t.Equal(SendResult.Transitioned, machine.Fire("respawn"), "a button, between steps");
        await t.PhysicsFrames(2);
        t.Equal(("move", 3), (player.Brain.Current, player.Health), "respawned");
        t.Check(player.Position.Length() < 1f, $"back at the spawn point ({player.Position})");
        t.Equal(SendResult.Unhandled, machine.Fire("respwan"), "typo");
    }

    [GodotTest]
    public static async Task DebugViews(TestContext t)
    {
        Player player = await Spawn(t);
        var machine = player.GetNode<StateMachineNode>("StateMachine");
        var label = new StateDebugLabel { Machine = machine };
        t.Scratch.AddChild(label);
        await Press(t, "attack");
        t.Equal("attack\\nmove > attack  entry\\n > move  start", label.Text, "debug label");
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
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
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
        var moves = events.Where(e => e.GetProperty("event").GetString() == "fsm_transition"
            && e.GetProperty("data").GetProperty("machine").GetString() == "lamp").ToList();
        t.Equal("start,change,change,stop", string.Join(",", moves.Select(Kinds)), "fsm_transition kinds");
        JsonElement off = moves[2].GetProperty("data");
        t.Equal("lamp glow off tick 300", $"{off.GetProperty("machine").GetString()} {off.GetProperty("from").GetString()} "
            + $"{off.GetProperty("to").GetString()} {off.GetProperty("cause").GetString()} {off.GetProperty("in_state_ms").GetInt32()}",
            "glow to off");
        JsonElement summary = events.Single(e => e.GetProperty("event").GetString() == "fsm_summary"
            && e.GetProperty("data").GetProperty("machine").GetString() == "lamp").GetProperty("data");
        t.Equal(300, summary.GetProperty("run_ms").GetInt32(), "run_ms");
        t.Equal(2, summary.GetProperty("transitions").GetInt32(), "transitions");
        t.Equal(300, summary.GetProperty("states").GetProperty("glow").GetProperty("ms").GetInt32(), "ms in glow");
        t.Equal(2, summary.GetProperty("states").GetProperty("off").GetProperty("entries").GetInt32(), "entries of off");
    }

    [GodotTest]
    public static void RowsNameTheirActorAndTheSummaryCountsRefusalsByReason(TestContext t)
    {
        var actor = new Node { Name = "Lamp1" };
        t.Scratch.AddChild(actor);
        var node = new StateMachineNode { Mode = TickMode.Manual };
        node.AddChild(new FsmTelemetry { Transitions = true });
        actor.AddChild(node);
        var machine = new StateMachine<Lamp>("guarded", new Lamp());
        machine.Add("off", new OffState());
        machine.Add("lit", new LitState());
        machine.Add("glow", new GlowState(), parent: "lit");
        machine.Trigger("toggle", new Toggle());
        machine.Guard("lit", lamp => false, "fuse");
        node.Run(machine);
        node.Fire("toggle");
        node.Fire("toggle");                             // refused twice: the fuse
        machine.Stop();
        Telemetry.Instance.Flush();
        var rows = new List<JsonElement>();
        foreach (string line in System.IO.File.ReadAllLines(ProjectSettings.GlobalizePath(Telemetry.Instance.FilePath)))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            JsonElement row = document.RootElement;
            if (row.GetProperty("event").GetString().StartsWith("fsm_")
                && row.GetProperty("data").GetProperty("machine").GetString() == "guarded")
                rows.Add(row.Clone());
        }
        t.Check(rows.Count > 0 && rows.All(r => r.GetProperty("data").GetProperty("actor").GetString() == "lamp1"), "every row names its actor");
        JsonElement summary = rows.Single(r => r.GetProperty("event").GetString() == "fsm_summary").GetProperty("data");
        t.Equal(2, summary.GetProperty("refused").GetProperty("fuse").GetInt32(), "refusals by reason");
    }

    [GodotTest]
    public static void MovingTheNodeWritesRowsThatAddUp(TestContext t)
    {
        var first = new Node();
        var second = new Node();
        t.Scratch.AddChild(first);
        t.Scratch.AddChild(second);
        var node = new StateMachineNode { Mode = TickMode.Manual };
        node.AddChild(new FsmTelemetry());
        first.AddChild(node);
        var machine = new StateMachine<Lamp>("moved", new Lamp());
        machine.Add("off", new OffState());
        machine.Add("lit", new LitState());
        machine.Add("glow", new GlowState(), parent: "lit");
        machine.Trigger("toggle", new Toggle());
        node.Run(machine);
        node.Fire("toggle");
        node.Tick(0.3);                                  // off > glow > off: 2 transitions
        node.Reparent(second);                           // a mount takes the actor: the first row
        node.Fire("toggle");                             // off > glow: 1 more
        machine.Stop();                                  // the second row
        Telemetry.Instance.Flush();
        var rows = new List<JsonElement>();
        foreach (string line in System.IO.File.ReadAllLines(ProjectSettings.GlobalizePath(Telemetry.Instance.FilePath)))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            JsonElement row = document.RootElement;
            if (row.GetProperty("event").GetString() == "fsm_summary" && row.GetProperty("data").GetProperty("machine").GetString() == "moved")
                rows.Add(row.GetProperty("data").Clone());
        }
        t.Equal(2, rows.Count, "one row each time it left");
        t.Equal(3, rows.Sum(r => r.GetProperty("transitions").GetInt32()), "transitions add up");
        t.Equal(300, rows.Sum(r => r.GetProperty("run_ms").GetInt32()), "run_ms adds up");
        t.Equal(2, rows.Sum(r => r.GetProperty("states").TryGetProperty("glow", out JsonElement glow) ? glow.GetProperty("entries").GetInt32() : 0),
            "entries add up");
    }

    [GodotTest]
    public static void ALoopIsReportedAndTheMachineGoesOn(TestContext t)
    {
        var node = new StateMachineNode();
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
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
using System.Collections.Generic;
using System.Numerics;
using Fsm;
using Xunit;

public class SwingTests
{
    private const double Frame = 1.0 / 60.0;

    // A combo machine of its own, so the test plays PlayerCore's part: sense, tick, orders.
    private static void Step(StateMachine<PlayerModel> brain, PlayerModel model, bool attack = false)
    {
        model.Sense(new PlayerInput(Vector2.Zero, attack, false), new PlayerSenses(Vector2.Zero, new List<HitInfo>()), Frame);
        brain.Tick(Frame);
        model.TakeOrders(Frame);
    }

    private static void Run(StateMachine<PlayerModel> brain, PlayerModel model, double seconds)
    {
        for (int i = 0; i < (int)System.Math.Round(seconds / Frame); i++)
            Step(brain, model);
    }

    private static StateMachine<PlayerModel> Combo(PlayerModel model)
    {
        var brain = new StateMachine<PlayerModel>("combo", model);
        brain.Add(PlayerIds.Move, new MoveState());
        ComboComposition.Add(brain);
        brain.Start();
        return brain;
    }

    [Fact]
    public void EachPressChainsTheNextMemberOfTheFamily()
    {
        var model = new PlayerModel();
        StateMachine<PlayerModel> brain = Combo(model);
        Step(brain, model, attack: true);                  // the combo's entry
        Assert.Equal("combo/swing1", brain.CurrentPath);
        Run(brain, model, 0.12);
        Step(brain, model, attack: true);                  // after swing1's active window
        Run(brain, model, 0.2);
        Assert.Equal("combo/swing2", brain.CurrentPath);
        Assert.True(brain.IsIn("combo"));
        Run(brain, model, 0.07);
        Step(brain, model, attack: true);
        Run(brain, model, 0.2);
        Assert.Equal("swing3", brain.Current);
        Step(brain, model, attack: true);                  // the finisher has no follow-up
        Run(brain, model, 0.5);
        Assert.Equal("move>swing1>swing2>swing3>move", brain.Log.Path());
        Assert.False(model.HitboxOn);
    }

    [Fact]
    public void LeavingMidSwingTurnsTheHitboxOff()
    {
        var model = new PlayerModel();
        StateMachine<PlayerModel> brain = Combo(model);
        Step(brain, model, attack: true);
        Assert.True(model.HitboxOn);
        brain.Stop();
        Assert.False(model.HitboxOn);       // SwingState.Exit() ran
    }
}
"""


BLOCK_TESTS = """\
using System.Text.Json;
using Fsm;
using Xunit;

public sealed class Knight { }

public readonly record struct Hit;

public sealed class StaggerState : State<Knight> { }

public class BlockTests
{
    private static StateMachine<Knight> Compose()
    {
        var machine = new StateMachine<Knight>("knight", new Knight());
        machine.Add("block", new BlockState());
        machine.Add("stagger", new StaggerState());
        return machine;
    }

    [Fact]
    public void TheThirdHitBreaksTheShieldAlsoAcrossASave()
    {
        StateMachine<Knight> playing = Compose();
        playing.Start();
        playing.Send(new Hit());
        playing.Send(new Hit());
        string json = JsonSerializer.Serialize(playing.Snapshot());
        StateMachine<Knight> loaded = Compose();
        loaded.Start(JsonSerializer.Deserialize<MachineSnapshot>(json));
        Assert.Equal("block", loaded.Current);
        loaded.Send(new Hit());
        Assert.Equal("stagger", loaded.Current);    // two blocked before the save, the third after
    }
}
"""

TUNING_TESTS = """\
using System.Linq;
using System.Reflection;
using Godot;

public class TuningDataTests
{
    private static PropertyInfo[] Exports() =>
        typeof(HeroTuningData).GetProperties(BindingFlags.Public | BindingFlags.Instance | BindingFlags.DeclaredOnly)
            .Where(p => p.GetCustomAttribute<ExportAttribute>() != null).ToArray();

    [GodotTest]
    public static void EveryNumberOfTheLogicIsExportedUnderItsName(TestContext t)
    {
        foreach (PropertyInfo property in typeof(HeroTuning).GetProperties())
            t.Check(Exports().Any(p => p.Name == property.Name), "HeroTuningData exports " + property.Name);
    }

    [GodotTest]
    public static void EveryExportReachesItsFieldAndATresKeepsOnlyWhatItChanges(TestContext t)
    {
        var data = new HeroTuningData();
        int n = 0;
        foreach (PropertyInfo p in Exports())
        {
            n++;
            p.SetValue(data, p.PropertyType == typeof(int) ? n : p.PropertyType == typeof(float) ? n + 0.25f : (object)(n + 0.5));
        }
        HeroTuning tuning = data.ToTuning();
        foreach (PropertyInfo p in Exports())
            t.Equal(p.GetValue(data), typeof(HeroTuning).GetProperty(p.Name).GetValue(tuning), "sentinel " + p.Name);
        HeroTuning fresh = new HeroTuningData().ToTuning(), defaults = new HeroTuning();
        foreach (PropertyInfo p in typeof(HeroTuning).GetProperties())
            t.Equal(p.GetValue(defaults), p.GetValue(fresh), "default " + p.Name);
        t.Equal(Error.Ok, ResourceSaver.Save(new HeroTuningData { MaxHealth = 9 }, "res://hero.tres"), "saved");
        var loaded = ResourceLoader.Load("res://hero.tres", "", ResourceLoader.CacheMode.Ignore) as HeroTuningData;
        t.Equal((9, 4.5f), (loaded?.MaxHealth ?? 0, loaded?.WalkSpeed ?? 0f), "it loads as its class, with its change and the defaults");
        string text = FileAccess.GetFileAsString("res://hero.tres");
        t.Check(text.Contains("MaxHealth = 9") && !text.Contains("WalkSpeed"), "only the change is written:\\n" + text);
    }
}
"""

STATS_NODE_TESTS = """\
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Fsm;
using GameStats;
using Godot;

public class StatsNodeTests
{
    [GodotTest]
    public static void SignalsFollowEachFlushAndTelemetryRecordsThem(TestContext t)
    {
        var sheet = new StatSheet();
        sheet.Add("speed", 4.5f, min: 0f);
        sheet.AddPool("stamina", 100f);
        sheet.Flush();
        var node = new StateMachineNode { Name = "StateMachine", Mode = TickMode.Manual };
        var actor = new Node { Name = "Runner" };
        actor.AddChild(node);
        node.AddChild(new StatsTelemetry { Modifiers = true });
        t.Scratch.AddChild(actor);
        node.RunStats(sheet);
        var seen = new List<string>();
        node.Connect(StateMachineNode.SignalName.ModifierAdded,
            Callable.From<StringName, StringName, double>((id, stat, seconds) => seen.Add($"added {id} {seconds}")));
        node.Connect(StateMachineNode.SignalName.ModifierRemoved,
            Callable.From<StringName, StringName, StringName>((id, stat, reason) => seen.Add($"removed {id} {reason}")));
        node.Connect(StateMachineNode.SignalName.StatChanged, Callable.From<StringName, float>((stat, value) => seen.Add($"stat {stat} {value}")));
        node.Connect(StateMachineNode.SignalName.PoolChanged,
            Callable.From<StringName, float, float>((pool, current, max) => seen.Add($"pool {pool} {current}/{max}")));
        sheet.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 1f, Seconds: 0.5, Source: "pickup", Label: "Speed"));
        sheet.Drain("stamina", 10f);
        sheet.Drain("stamina", 10f);
        t.Equal(0, seen.Count, "nothing before the flush");
        sheet.Flush();
        t.Equal("added boost 0.5,stat speed 9,pool stamina 80/100", string.Join(",", seen), "one signal per change, in order");
        seen.Clear();
        sheet.Tick(0.6);
        sheet.Flush();
        t.Equal("removed boost expired,stat speed 4.5", string.Join(",", seen), "expiry");
        actor.QueueFree();
        Telemetry.Instance.Flush();
    }

    [GodotTest]
    public static void AHoldKeepsTheStatsSignalsUntilTheStepIsOver(TestContext t)
    {
        var sheet = new StatSheet();
        sheet.AddPool("stamina", 100f);
        sheet.Flush();
        var node = new StateMachineNode { Mode = TickMode.Manual };
        t.Scratch.AddChild(node);
        node.RunStats(sheet);
        var seen = new List<string>();
        node.Connect(StateMachineNode.SignalName.PoolChanged,
            Callable.From<StringName, float, float>((pool, current, max) => seen.Add($"{pool} {current}")));
        using (node.Hold())
        {
            sheet.Drain("stamina", 10f);
            sheet.Flush();                               // the core's Flush(), inside the actor's step
            t.Equal(0, seen.Count, "held");
        }
        t.Equal("stamina 90", string.Join(",", seen), "after the step");
    }

    [GodotTest]
    public static void MovingTheNodeWritesStatsRowsThatAddUp(TestContext t)
    {
        var sheet = new StatSheet();
        sheet.Add("speed", 4.5f, min: 0f);
        var first = new Node { Name = "Mover" };
        var second = new Node();
        t.Scratch.AddChild(first);
        t.Scratch.AddChild(second);
        var node = new StateMachineNode { Name = "StateMachine", Mode = TickMode.Manual };
        node.AddChild(new StatsTelemetry());
        first.AddChild(node);
        node.RunStats(sheet);
        sheet.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 1f, Seconds: 1.0));
        sheet.Tick(0.4);
        node.Reparent(second);                           // the first row
        sheet.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 1f, Seconds: 1.0));
        sheet.Tick(0.2);
        node.GetParent().RemoveChild(node);              // the second row
        node.Free();
        Telemetry.Instance.Flush();
        var rows = new List<JsonElement>();
        foreach (string line in System.IO.File.ReadAllLines(ProjectSettings.GlobalizePath(Telemetry.Instance.FilePath)))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            JsonElement row = document.RootElement;
            if (row.GetProperty("event").GetString() == "fsm_stats" && row.GetProperty("data").GetProperty("actor").GetString() == "mover")
                rows.Add(row.GetProperty("data").Clone());
        }
        t.Equal(2, rows.Count, "one row each time it left");
        t.Equal(2, rows.Sum(r => r.GetProperty("modifiers").GetProperty("boost").GetProperty("applied").GetInt32()), "applied adds up");
        t.Equal(600, rows.Sum(r => r.GetProperty("modifiers").GetProperty("boost").GetProperty("ms").GetInt32()), "ms adds up");
    }

    [GodotTest]
    public static async System.Threading.Tasks.Task TheSummaryIsWrittenWhenTheNodeLeaves(TestContext t)
    {
        await t.ProcessFrames(1);
        Telemetry.Instance.Flush();
        var events = new List<JsonElement>();
        foreach (string line in System.IO.File.ReadAllLines(ProjectSettings.GlobalizePath(Telemetry.Instance.FilePath)))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            if (document.RootElement.GetProperty("event").GetString().StartsWith("fsm_"))
                events.Add(document.RootElement.Clone());
        }
        var modifiers = events.Where(e => e.GetProperty("event").GetString() == "fsm_modifier").ToList();
        t.Equal("added,removed", string.Join(",", modifiers.Select(e => e.GetProperty("data").GetProperty("change").GetString())), "fsm_modifier changes");
        JsonElement summary = events.Single(e => e.GetProperty("event").GetString() == "fsm_stats"
            && e.GetProperty("data").GetProperty("actor").GetString() == "runner").GetProperty("data");
        t.Equal("runner", summary.GetProperty("actor").GetString(), "actor");
        t.Equal(1, summary.GetProperty("modifiers").GetProperty("boost").GetProperty("applied").GetInt32(), "applied");
        t.Equal(500, summary.GetProperty("modifiers").GetProperty("boost").GetProperty("ms").GetInt32(), "ms in effect");
        t.Equal(80.0, summary.GetProperty("pools").GetProperty("stamina").GetProperty("lowest").GetDouble(), "lowest stamina");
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
            self.assertTrue(source.startswith("// godot-csharp-state-machines core v2."), path.name)

    def test_player_logic_and_its_tests(self):
        files = core_files()
        files.update(player_logic())
        files.update(player_tests())
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", *player_tests().values()))

    def test_stats_suite_passes_without_godot(self):
        suite = asset("tests/StatSheetTests.cs")
        files = stats_files()
        files["StatSheetTests.cs"] = suite
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", suite))

    def test_stats_files_never_use_godot(self):
        for path in (ASSETS / "stats/core").glob("*.cs"):
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"(?m)^\s*using Godot", path.name)
            self.assertTrue(source.startswith("// godot-csharp-state-machines stats v1."), path.name)

    def test_hero_triggers_example(self):
        files = core_files()
        files["actors/hero/logic/Hero.cs"] = csharp_snippet(STATS, "## Objects as triggers", index=0)
        files["HeroTests.cs"] = csharp_snippet(STATS, "## Objects as triggers", index=1)
        self.run_xunit(files, expect_passed=1)

    def test_runner_stats_example(self):
        files = core_files()
        files.update(stats_files())
        files["actors/runner/logic/Runner.cs"] = csharp_snippet(STATS, "## A runner with stats")
        files["RunnerTests.cs"] = csharp_snippet(STATS, "## Testing the stats")
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", files["RunnerTests.cs"]))

    def test_boss_migration_example(self):
        files = core_files()
        files["BossLogic.cs"] = csharp_snippet(MIGRATION, "## A boss with a dozen states")
        files["BossTests.cs"] = csharp_snippet(MIGRATION, "## Testing the boss")
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", files["BossTests.cs"]))

    def test_persistent_state_example(self):
        files = core_files()
        files["BlockState.cs"] = "using Fsm;\n\n" + csharp_snippet(CORE, "## Saving and loading")
        files["BlockTests.cs"] = BLOCK_TESTS
        self.run_xunit(files, expect_passed=1)

    def test_state_family_example(self):
        files = core_files()
        files.update(player_logic())
        files["actors/player/logic/SwingStates.cs"] = csharp_snippet(RULES, "## A family of similar states")
        files["SwingTests.cs"] = SWING_TESTS
        self.run_xunit(files, expect_passed=count(r"^\s*\[Fact\]", SWING_TESTS))


class UnitProjectTemplate(DotnetExampleCase):
    """assets/tests/Fsm.Unit.csproj in the folder layout the skill describes."""

    def layout(self, directory, logic_extra=""):
        files = core_files()
        files.update(player_logic())
        files["actors/player/logic/PlayerCore.cs"] += logic_extra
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
        files.update(godot_files("StateMachineNode.cs", "StateDebugLabel.cs", "FsmMonitors.cs"))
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
            "actors/player/Player.cs": csharp_snippet(MD, "### 5. The actor: only the coupling"),
            "actors/player/PlayerAnimation.cs": csharp_snippet(LAYER, "## Listening: the animation"),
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

    def test_tuning_resource_example(self):
        files = {
            "actors/hero/logic/HeroTuning.cs": csharp_snippet(RULES, "## Tuning as Resources", index=0),
            "data/HeroTuningData.cs": csharp_snippet(RULES, "## Tuning as Resources", index=1),
        }
        self.run_csharp(files, TUNING_TESTS, expect_passed=2, filter_="TuningDataTests")

    def test_telemetry_bridge_and_loop_error(self):
        files = self.node_files()
        files.update(godot_files("FsmTelemetry.cs"))
        files["tests/StateMachineNodeTests.cs"] = asset("tests/StateMachineNodeTests.cs")
        files["tests/SignalLog.cs"] = asset("tests/SignalLog.cs")
        for name in ("Telemetry.cs", "TelemetryFrameStats.cs", "TelemetryErrorLogger.cs"):
            files[name] = (TELEMETRY / name).read_text(encoding="utf-8")
        settings = ('[autoload]\nTelemetry="*res://Telemetry.cs"\n'
                    "[telemetry]\nrequire_consent.editor=false\ndetail=2\n")
        log = self.run_csharp(files, TELEMETRY_TESTS, expect_passed=4, filter_="FsmTelemetryTests",
                              project_settings=settings, allowed_errors=r"stopped a transition loop")
        self.assertRegex(log, r"(?m)^\s*ERROR:.*machine 'lamp' stopped a transition loop")

    def test_stats_node_signals_and_telemetry(self):
        files = core_files()
        files.update(stats_files())
        files.update(godot_files("StateMachineNode.cs"))
        files.update(stats_godot_files("StateMachineNode.Stats.cs", "StatsTelemetry.cs"))
        for name in ("Telemetry.cs", "TelemetryFrameStats.cs", "TelemetryErrorLogger.cs"):
            files[name] = (TELEMETRY / name).read_text(encoding="utf-8")
        settings = ('[autoload]\nTelemetry="*res://Telemetry.cs"\n'
                    "[telemetry]\nrequire_consent.editor=false\ndetail=2\n")
        self.run_csharp(files, STATS_NODE_TESTS, expect_passed=4, filter_="StatsNodeTests", project_settings=settings)
