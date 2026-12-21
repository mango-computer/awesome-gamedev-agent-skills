// godot-csharp-state-machines godot layer v1 (Godot 4.8 .NET). Needs StateMachineNode.cs and the
// Telemetry autoload of the godot-telemetry skill; copy it only into projects that use both.
using System;
using System.Linq;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

namespace Fsm;

/// <summary>
/// Records a machine through godot-telemetry. fsm_transition (detail 2, verbose) has one line per
/// transition; fsm_summary (detail 1) has time and entries per state, written when the machine
/// stops or this node leaves the tree. Add it as a child of a StateMachineNode.
/// </summary>
public partial class FsmTelemetry : Node
{
    /// <summary>The machine to record. Empty means this node's parent.</summary>
    [Export] public StateMachineNode Machine { get; set; }

    /// <summary>One fsm_transition line per transition. Many lines: keep it for the player or the game flow.</summary>
    [Export] public bool Transitions { get; set; }

    /// <summary>One fsm_summary line when the machine stops or leaves the tree.</summary>
    [Export] public bool Summary { get; set; } = true;

    public override void _EnterTree()
    {
        Machine ??= GetParent() as StateMachineNode;
        if (Machine == null)
        {
            GD.PushWarning($"{GetPath()}: add FsmTelemetry under a StateMachineNode, or set Machine");
            return;
        }
        Machine.Transitioned += OnTransition;
    }

    public override void _ExitTree()
    {
        if (Machine == null)
            return;
        Machine.Transitioned -= OnTransition;    // a plain C# event: unsubscribe by hand
        if (Machine.Machine?.Running == true)
            WriteSummary();
    }

    private void OnTransition(TransitionRecord record)
    {
        if (Transitions && record.Kind is not (TransitionKind.Blocked or TransitionKind.LoopAborted))
        {
            Telemetry.Instance?.Track("fsm_transition", new GodotDictionary
            {
                ["machine"] = Machine.Machine.Name,
                ["from"] = record.From,
                ["to"] = record.To,
                ["kind"] = record.Kind.ToString().ToLowerInvariant(),
                ["cause"] = record.Cause,
                ["in_state_ms"] = record.InStateMs,
            }, Telemetry.Detail.Verbose);
        }
        if (record.Kind == TransitionKind.Stop)
            WriteSummary();
    }

    private void WriteSummary()
    {
        if (!Summary || Machine.Machine == null)
            return;
        IStateMachine machine = Machine.Machine;
        StateMetrics metrics = machine.Metrics;
        var states = new GodotDictionary();
        foreach (string id in metrics.StateIds.Where(id => metrics.Entries(id) > 0))
            states[id] = new GodotDictionary { ["ms"] = Ms(metrics.Seconds(id)), ["entries"] = metrics.Entries(id) };
        Telemetry.Instance?.Track("fsm_summary", new GodotDictionary
        {
            ["machine"] = machine.Name,
            ["run_ms"] = Ms(machine.Clock),
            ["states"] = states,
            ["transitions"] = metrics.Transitions,
            ["blocked"] = metrics.Blocked.Values.Sum(),
            ["unhandled"] = metrics.Unhandled.Values.Sum(),
            ["loops"] = metrics.Loops,
        }, Telemetry.Detail.Standard);
    }

    private static long Ms(double seconds) => (long)Math.Round(seconds * 1000.0, MidpointRounding.AwayFromZero);
}
