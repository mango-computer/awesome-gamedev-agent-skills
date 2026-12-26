// godot-csharp-state-machines godot layer v2: engine tests for StateMachineNode. Copy to
// res://tests/ with godot-csharp-headless-testing's GodotTestRunner.cs, build, then run
// godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter StateMachineNodeTests
using System.Threading.Tasks;
using Fsm;
using Godot;

namespace Fsm.NodeTests;

/// <summary>A lamp that switches itself off after a while: just enough machine to drive the node.</summary>
public sealed class Lamp
{
    public double OnSeconds = 0.25;
}

public readonly record struct Toggle;

public sealed class OffState : State<Lamp>, IHandles<Toggle>
{
    protected override void Entries(StateEntries<Lamp> enter) => enter.Exits("lit");

    public Next Handle(in Toggle e) => To("lit");
}

public sealed class LitState : State<Lamp>
{
}

public sealed class GlowState : State<Lamp>, IHandles<Toggle>
{
    protected override void Entries(StateEntries<Lamp> enter) => enter.Exits("off");

    public override Next Tick(double dt) => Lasted(Ctx.OnSeconds) ? To("off") : Stay;

    public Next Handle(in Toggle e) => To("off");
}

public static class LampStates
{
    public static StateMachine<Lamp> Compose(Lamp lamp)
    {
        var machine = new StateMachine<Lamp>("lamp", lamp);
        machine.Add("off", new OffState());
        machine.Add("lit", new LitState());
        machine.Add("glow", new GlowState(), parent: "lit");
        machine.Trigger("toggle", new Toggle());
        return machine;
    }
}

public class StateMachineNodeTests
{
    private static (StateMachineNode Node, IStateMachine Machine) Host(TestContext t, TickMode mode = TickMode.Physics)
    {
        var node = new StateMachineNode { Mode = mode };
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
        node.Run(machine);
        return (node, machine);
    }

    [GodotTest]
    public static void SignalsFollowEachStepInOrder(TestContext t)
    {
        var node = new StateMachineNode();
        t.Scratch.AddChild(node);
        var log = new SignalLog();
        t.Scratch.AddChild(log);
        log.Listen(node);
        node.Run(LampStates.Compose(new Lamp()));
        node.Fire("toggle");
        t.Equal("entered off | changed >off start | exited off | entered lit | entered glow | changed off>glow toggle",
            string.Join(" | ", log.Lines), "signals");
        t.Equal("lit/glow", node.CurrentState, "CurrentState");
    }

    [GodotTest]
    public static void RunFromASaveRestoresTheStateAndTellsTheListenersOnce(TestContext t)
    {
        StateMachine<Lamp> playing = LampStates.Compose(new Lamp { OnSeconds = 1.0 });
        playing.Start();
        playing.Fire("toggle");
        playing.Tick(0.4);
        MachineSnapshot saved = playing.Snapshot();

        var node = new StateMachineNode { Mode = TickMode.Manual };
        t.Scratch.AddChild(node);
        var log = new SignalLog();
        t.Scratch.AddChild(log);
        log.Listen(node);
        StateMachine<Lamp> loaded = LampStates.Compose(new Lamp { OnSeconds = 1.0 });
        node.Run(loaded, saved);
        t.Equal("entered lit | entered glow | changed >glow restore", string.Join(" | ", log.Lines), "the restored states");
        t.Equal("lit/glow", node.CurrentState, "CurrentState");
        node.Tick(0.6);
        t.Equal("off", loaded.Current, "it goes on from where it was: off at 1 s, not 1.4");
    }

    [GodotTest]
    public static void SignalHandlersReadTheNewCurrentState(TestContext t)
    {
        var node = new StateMachineNode();
        t.Scratch.AddChild(node);
        var seen = new System.Collections.Generic.List<string>();
        node.StateEntered += state => seen.Add($"{state}:{node.CurrentState}");
        node.StateExited += state => seen.Add($"-{state}:{node.CurrentState}");
        node.Run(LampStates.Compose(new Lamp()));
        node.Fire("toggle");
        t.Equal("off:off | -off:lit/glow | lit:lit/glow | glow:lit/glow", string.Join(" | ", seen), "inside the handlers");
    }

    [GodotTest]
    public static async Task AModeSetOutsideTheTreeHoldsWhenTheNodeComesBack(TestContext t)
    {
        var (node, machine) = Host(t);
        node.Fire("toggle");
        t.Scratch.RemoveChild(node);
        node.Mode = TickMode.Manual;
        t.Scratch.AddChild(node);
        await t.PhysicsFrames(30);
        t.Equal("glow", machine.Current, "a manual machine waits for its actor");
    }

    [GodotTest]
    public static void AHoldKeepsTheSignalsUntilTheStepIsOver(TestContext t)
    {
        var node = new StateMachineNode { Mode = TickMode.Manual };
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
        node.Run(machine);
        var log = new SignalLog();
        t.Scratch.AddChild(log);
        log.Listen(node);
        using (node.Hold())                              // an actor's step: core, Apply(), MoveAndSlide()
        {
            machine.Send(new Toggle());
            machine.Tick(0.3);
            t.Equal(0, log.Lines.Count, "nothing while the step runs");
        }
        t.Equal("exited off | entered lit | entered glow | changed off>glow toggle | exited glow | exited lit | entered off | changed glow>off tick",
            string.Join(" | ", log.Lines), "all of them, in order, after the step");
    }

    [GodotTest]
    public static void AListenerHeardAfterTheStepSendsAnOrdinaryEvent(TestContext t)
    {
        var node = new StateMachineNode { Mode = TickMode.Manual };
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
        node.Run(machine);
        var results = new System.Collections.Generic.List<SendResult>();
        node.StateChanged += (from, to, cause) =>
        {
            if (to.ToString() == "glow")
                results.Add(machine.Send(new Toggle()));   // switch it straight back off
        };
        using (node.Hold())
            machine.Send(new Toggle());
        t.Equal("Transitioned", string.Join(",", results), "run at once, not queued in the step");
        t.Equal("off", machine.Current, "the listener's toggle happened");
    }

    [GodotTest]
    public static void AThrowingCSharpListenerDoesNotStopTheOthersOrTheMachine(TestContext t)
    {
        var node = new StateMachineNode { Mode = TickMode.Manual };
        t.Scratch.AddChild(node);
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
        node.Run(machine);
        var errors = new System.Collections.Generic.List<string>();
        var seen = new System.Collections.Generic.List<string>();
        System.Action<StateMachineNode, System.Exception> report = StateMachineNode.ListenerError;
        StateMachineNode.ListenerError = (_, error) => errors.Add(error.Message);
        node.Transitioned += _ => throw new System.InvalidOperationException("telemetry broke");
        node.Transitioned += record => seen.Add(record.To);
        try
        {
            node.Fire("toggle");
        }
        catch (System.Exception error)
        {
            errors.Add("escaped: " + error.Message);
        }
        finally
        {
            StateMachineNode.ListenerError = report;
        }
        t.Equal("glow", string.Join(",", seen), "the next listener still heard it");
        t.Equal("telemetry broke", string.Join(",", errors), "reported, not thrown");
        t.Equal("glow", machine.Current, "the machine went on");
    }

    [GodotTest]
    public static void TheNodeIsAGlobalClass(TestContext t)
    {
        var names = new System.Collections.Generic.HashSet<string>();
        foreach (Godot.Collections.Dictionary entry in ProjectSettings.GetGlobalClassList())
            names.Add(entry["class"].AsString());
        t.Check(names.Contains("StateMachineNode"), "in Add Node, and the Inspector filters exports by it");
        t.Check(names.Contains("FsmMonitors"), "FsmMonitors too");
    }

    [GodotTest]
    public static void MonitorsShowTheMachineInTheDebuggerWhileItIsInTheTree(TestContext t)
    {
        var actor = new Node { Name = "Lamp2" };
        t.Scratch.AddChild(actor);
        var node = new StateMachineNode { Name = "Machine", Mode = TickMode.Manual };
        node.AddChild(new FsmMonitors());
        actor.AddChild(node);
        node.Run(LampStates.Compose(new Lamp()));
        node.Fire("toggle");
        var transitions = new StringName("FSM lamp2.Machine/transitions");
        t.Check(Performance.HasCustomMonitor(transitions), "registered under the actor and the machine node");
        t.Equal(1.0, Performance.GetCustomMonitor(transitions).AsDouble(), "one transition so far");
        t.Check(Performance.HasCustomMonitor(new StringName("FSM lamp2.Machine/stack")), "the stack depth too");
        actor.RemoveChild(node);
        t.Check(!Performance.HasCustomMonitor(transitions), "gone with the node");
        node.QueueFree();
    }

    [GodotTest]
    public static async Task PhysicsModeTicksTheMachine(TestContext t)
    {
        var (node, machine) = Host(t);
        node.Fire("toggle");
        await t.PhysicsFrames(5);
        t.Equal("glow", machine.Current, "still lit after 5 physics frames");
        await t.PhysicsFrames(20);                  // 0.25 s at 60 ticks per second
        t.Equal("off", machine.Current, "the lamp switched itself off");
    }

    [GodotTest]
    public static async Task ManualModeWaitsForTheActor(TestContext t)
    {
        var (node, machine) = Host(t, TickMode.Manual);
        node.Fire("toggle");
        await t.PhysicsFrames(30);
        t.Equal("glow", machine.Current, "nothing ticks it");
        node.Tick(0.3);
        t.Equal("off", machine.Current, "the actor's Tick()");
    }

    [GodotTest]
    public static async Task APausedTreeStopsTheMachine(TestContext t)
    {
        var (node, machine) = Host(t);
        node.Fire("toggle");
        t.Tree.Paused = true;
        await t.PhysicsFrames(30);
        t.Tree.Paused = false;
        t.Equal("glow", machine.Current, "no tick while paused");
    }

    [GodotTest]
    public static void AnEditorConnectionFiresATrigger(TestContext t)
    {
        // The scene text the editor saves for "Button.pressed -> Machine.Fire" with the extra argument "toggle".
        var probe = new StateMachineNode();
        string script = probe.GetScript().As<Script>().ResourcePath;
        probe.Free();
        string scene = $"[gd_scene format=3]\n[ext_resource type=\"Script\" path=\"{script}\" id=\"1\"]\n"
            + "[node name=\"Root\" type=\"Node\"]\n"
            + "[node name=\"Machine\" type=\"Node\" parent=\".\"]\nscript = ExtResource(\"1\")\n"
            + "[node name=\"Button\" type=\"Button\" parent=\".\"]\n"
            + "[connection signal=\"pressed\" from=\"Button\" to=\"Machine\" method=\"Fire\" binds= [\"toggle\"]]\n";
        using (FileAccess file = FileAccess.Open("user://fire_test.tscn", FileAccess.ModeFlags.Write))
            file.StoreString(scene);
        var packed = (PackedScene)ResourceLoader.Load("user://fire_test.tscn", "", ResourceLoader.CacheMode.Ignore);
        Node root = packed.Instantiate();
        t.Scratch.AddChild(root);
        var node = root.GetNode<StateMachineNode>("Machine");
        StateMachine<Lamp> machine = LampStates.Compose(new Lamp());
        node.Run(machine);
        root.GetNode<Button>("Button").EmitSignal(BaseButton.SignalName.Pressed);
        t.Equal("glow", machine.Current, "pressed fired the trigger");
    }

    [GodotTest]
    public static async Task AFreedListenerIsDisconnected(TestContext t)
    {
        var (node, machine) = Host(t);
        int baseline = node.GetSignalConnectionList(StateMachineNode.SignalName.StateChanged).Count;
        var log = new SignalLog();
        t.Scratch.AddChild(log);
        log.Listen(node);
        var lines = log.Lines;
        log.QueueFree();
        await t.ProcessFrames(1);
        node.Fire("toggle");
        t.Equal("glow", machine.Current, "the machine still runs");
        t.Equal(0, lines.Count, "the freed listener heard nothing");
        t.Equal(baseline, node.GetSignalConnectionList(StateMachineNode.SignalName.StateChanged).Count,
            "Godot removed the connection");
    }

    [GodotTest]
    public static void CurrentStateIsShownButNeverSaved(TestContext t)
    {
        var (node, _) = Host(t);
        foreach (Godot.Collections.Dictionary property in node.GetPropertyList())
        {
            if (property["name"].AsStringName() != StateMachineNode.PropertyName.CurrentState)
                continue;
            var usage = (PropertyUsageFlags)property["usage"].AsInt64();
            t.Check(usage.HasFlag(PropertyUsageFlags.ReadOnly), "read-only in the Inspector");
            t.Check(!usage.HasFlag(PropertyUsageFlags.Storage), "not written to the scene");
        }
        t.Equal("off", node.CurrentState, "value");
    }
}
