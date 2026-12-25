// godot-csharp-state-machines godot layer v2 (Godot 4.8 .NET). Needs StateMachineNode.cs and the
// Telemetry autoload of the godot-telemetry skill; copy it only into projects that use both.
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

namespace Fsm;

/// <summary>
/// Records a machine through godot-telemetry. fsm_transition (detail 2, verbose) has one line per
/// transition; fsm_summary (detail 1) has time and entries per state, written when the machine
/// stops or this node leaves the tree. Each summary counts what happened since the previous one, so
/// a node that leaves the tree more than once (moved under a mount) writes rows that add up. Add it
/// as a child of a StateMachineNode.
/// </summary>
[GlobalClass]
public partial class FsmTelemetry : Node
{
    /// <summary>The machine to record. Empty means this node's parent.</summary>
    [Export] public StateMachineNode Machine { get; set; }

    /// <summary>
    /// Who the machine belongs to, in every row ("enemy3"), so 50 enemies named "enemy" can be told
    /// apart. Empty: the machine node's parent's name, in lower case.
    /// </summary>
    [Export] public string Actor { get; set; } = "";

    /// <summary>One fsm_transition line per transition. Many lines: keep it for the player or the game flow.</summary>
    [Export] public bool Transitions { get; set; }

    /// <summary>One fsm_summary line when the machine stops or leaves the tree.</summary>
    [Export] public bool Summary { get; set; } = true;

    // What the previous summaries already counted.
    private readonly Dictionary<string, (double Seconds, int Entries)> _sentStates = new();
    private double _sentClock;
    private int _sentTransitions;
    private int _sentBlocked;
    private int _sentUnhandled;
    private int _sentLoops;
    private readonly Dictionary<string, int> _sentRefused = new();

    public override void _EnterTree()
    {
        Machine ??= GetParent() as StateMachineNode;
        if (Machine == null)
        {
            GD.PushWarning($"{GetPath()}: add FsmTelemetry under a StateMachineNode, or set Machine");
            return;
        }
        if (string.IsNullOrEmpty(Actor))
            Actor = Machine.GetParent()?.Name.ToString().ToLowerInvariant() ?? "";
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
                ["actor"] = Actor,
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
        foreach (string id in metrics.StateIds)
        {
            double seconds = metrics.Seconds(id);
            int entries = metrics.Entries(id);
            _sentStates.TryGetValue(id, out var sent);
            if (entries > sent.Entries || seconds > sent.Seconds)
                states[id] = new GodotDictionary { ["ms"] = Ms(seconds - sent.Seconds), ["entries"] = entries - sent.Entries };
            _sentStates[id] = (seconds, entries);
        }
        if (machine.Clock < _sentClock)
            _sentClock = 0.0;                        // started again: the clock went back to 0
        int blocked = metrics.Blocked.Values.Sum();
        int unhandled = metrics.Unhandled.Values.Sum();
        var refused = new GodotDictionary();         // why transitions were refused: "cooldown", "no_ammo", "undeclared"
        foreach (var (reason, count) in metrics.Blocked)
        {
            _sentRefused.TryGetValue(reason, out int sent);
            if (count > sent)
                refused[reason] = count - sent;
            _sentRefused[reason] = count;
        }
        Telemetry.Instance?.Track("fsm_summary", new GodotDictionary
        {
            ["machine"] = machine.Name,
            ["actor"] = Actor,
            ["run_ms"] = Ms(machine.Clock - _sentClock),
            ["states"] = states,
            ["transitions"] = metrics.Transitions - _sentTransitions,
            ["blocked"] = blocked - _sentBlocked,
            ["refused"] = refused,
            ["unhandled"] = unhandled - _sentUnhandled,
            ["loops"] = metrics.Loops - _sentLoops,
        }, Telemetry.Detail.Standard);
        _sentClock = machine.Clock;
        _sentTransitions = metrics.Transitions;
        _sentBlocked = blocked;
        _sentUnhandled = unhandled;
        _sentLoops = metrics.Loops;
    }

    private static long Ms(double seconds) => (long)Math.Round(seconds * 1000.0, MidpointRounding.AwayFromZero);
}
