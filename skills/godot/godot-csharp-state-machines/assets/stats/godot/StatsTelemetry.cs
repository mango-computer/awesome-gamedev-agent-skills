// godot-csharp-state-machines stats v1 (Godot 4.8 .NET). Needs StateMachineNode.Stats.cs and the Telemetry
// autoload of the godot-telemetry skill; copy it only into projects that use both.
using System;
using System.Collections.Generic;
using System.Linq;
using Fsm;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

namespace GameStats;

/// <summary>
/// Records a stat sheet through godot-telemetry. fsm_modifier (detail 2, verbose) has one line per
/// modifier added or removed; fsm_stats (detail 1) sums up, when this node leaves the tree, how
/// often and how long each modifier was in effect and how low each pool got. Each row counts what
/// happened since the previous one (lowest is the lowest so far), so a node moved to another parent
/// writes rows that add up. Add it as a child of the StateMachineNode that RunStats() was called on.
/// </summary>
[GlobalClass]
public partial class StatsTelemetry : Node
{
    /// <summary>The machine node whose stats to record. Empty means this node's parent.</summary>
    [Export] public StateMachineNode Machine { get; set; }

    /// <summary>Who the stats belong to, in the events ("player"). Empty: the machine node's parent's name.</summary>
    [Export] public string Actor { get; set; } = "";

    /// <summary>One fsm_modifier line per change. Several a second while running: playtest builds only.</summary>
    [Export] public bool Modifiers { get; set; }

    [Export] public bool Summary { get; set; } = true;

    // What the previous rows already counted.
    private readonly Dictionary<string, (int Applied, double Seconds)> _sentModifiers = new();
    private readonly Dictionary<string, int> _sentEmptied = new();

    public override void _EnterTree()
    {
        Machine ??= GetParent() as StateMachineNode;
        if (Machine == null)
        {
            GD.PushWarning($"{GetPath()}: add StatsTelemetry under a StateMachineNode, or set Machine");
            return;
        }
        if (string.IsNullOrEmpty(Actor))
            Actor = Machine.GetParent()?.Name.ToString().ToLowerInvariant() ?? "";
        Machine.StatModifierAdded += OnAdded;
        Machine.StatModifierRemoved += OnRemoved;
    }

    public override void _ExitTree()
    {
        if (Machine == null)
            return;
        Machine.StatModifierAdded -= OnAdded;    // plain C# events: unsubscribe by hand
        Machine.StatModifierRemoved -= OnRemoved;
        WriteSummary();
    }

    private void OnAdded(Modifier modifier, double seconds) => Write(modifier, "added", "", seconds);

    private void OnRemoved(Modifier modifier, string reason) => Write(modifier, "removed", reason, 0.0);

    private void Write(Modifier modifier, string change, string reason, double seconds)
    {
        if (!Modifiers)
            return;
        Telemetry.Instance?.Track("fsm_modifier", new GodotDictionary
        {
            ["actor"] = Actor,
            ["modifier"] = modifier.Id,
            ["stat"] = modifier.Stat,
            ["kind"] = modifier.Kind.ToString().ToLowerInvariant(),
            ["value"] = modifier.Value,
            ["source"] = modifier.Source,
            ["change"] = change,
            ["reason"] = reason,
            ["ms"] = Ms(seconds),
        }, Telemetry.Detail.Verbose);
    }

    private void WriteSummary()
    {
        if (!Summary || Machine.Stats == null)
            return;
        StatSheet sheet = Machine.Stats;
        StatMetrics metrics = sheet.Metrics;
        var modifiers = new GodotDictionary();
        foreach (string id in metrics.Modifiers.OrderBy(id => id))
        {
            int applied = metrics.Applied(id);
            double seconds = metrics.Seconds(id);
            _sentModifiers.TryGetValue(id, out var sent);
            if (applied > sent.Applied || seconds > sent.Seconds)
                modifiers[id] = new GodotDictionary { ["applied"] = applied - sent.Applied, ["ms"] = Ms(seconds - sent.Seconds) };
            _sentModifiers[id] = (applied, seconds);
        }
        var pools = new GodotDictionary();
        foreach (string pool in sheet.Pools.OrderBy(id => id))
        {
            int emptied = metrics.Emptied(pool);
            _sentEmptied.TryGetValue(pool, out int sentEmptied);
            pools[pool] = new GodotDictionary
            {
                ["lowest"] = metrics.Lowest(pool),
                ["emptied"] = emptied - sentEmptied,
                ["end"] = sheet.Current(pool),
            };
            _sentEmptied[pool] = emptied;
        }
        Telemetry.Instance?.Track("fsm_stats", new GodotDictionary
        {
            ["actor"] = Actor,
            ["modifiers"] = modifiers,
            ["pools"] = pools,
        }, Telemetry.Detail.Standard);
    }

    private static long Ms(double seconds) => (long)Math.Round(seconds * 1000.0, MidpointRounding.AwayFromZero);
}
