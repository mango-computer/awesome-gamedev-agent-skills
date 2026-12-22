// godot-csharp-state-machines stats v1 (Godot 4.8 .NET). Needs StatsNode.cs and the Telemetry
// autoload of the godot-telemetry skill; copy it only into projects that use both.
using System;
using System.Linq;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

namespace GameStats;

/// <summary>
/// Records a stat sheet through godot-telemetry. fsm_modifier (detail 2, verbose) has one line per
/// modifier added or removed; fsm_stats (detail 1) sums up, when this node leaves the tree, how
/// often and how long each modifier was in effect and how low each pool got. Add it as a child of
/// a StatsNode.
/// </summary>
public partial class StatsTelemetry : Node
{
    /// <summary>The sheet to record. Empty means this node's parent.</summary>
    [Export] public StatsNode Stats { get; set; }

    /// <summary>Who the stats belong to, in the events ("player"). Empty: the StatsNode's parent's name.</summary>
    [Export] public string Actor { get; set; } = "";

    /// <summary>One fsm_modifier line per change. Several a second while running: playtest builds only.</summary>
    [Export] public bool Modifiers { get; set; }

    [Export] public bool Summary { get; set; } = true;

    public override void _EnterTree()
    {
        Stats ??= GetParent() as StatsNode;
        if (Stats == null)
        {
            GD.PushWarning($"{GetPath()}: add StatsTelemetry under a StatsNode, or set Stats");
            return;
        }
        if (string.IsNullOrEmpty(Actor))
            Actor = Stats.GetParent()?.Name.ToString().ToLowerInvariant() ?? "";
        Stats.Added += OnAdded;
        Stats.Removed += OnRemoved;
    }

    public override void _ExitTree()
    {
        if (Stats == null)
            return;
        Stats.Added -= OnAdded;                  // plain C# events: unsubscribe by hand
        Stats.Removed -= OnRemoved;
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
        if (!Summary || Stats.Sheet == null)
            return;
        StatMetrics metrics = Stats.Sheet.Metrics;
        var modifiers = new GodotDictionary();
        foreach (string id in metrics.Modifiers.OrderBy(id => id))
            modifiers[id] = new GodotDictionary { ["applied"] = metrics.Applied(id), ["ms"] = Ms(metrics.Seconds(id)) };
        var pools = new GodotDictionary();
        foreach (string pool in Stats.Sheet.Pools.OrderBy(id => id))
        {
            pools[pool] = new GodotDictionary
            {
                ["lowest"] = metrics.Lowest(pool),
                ["emptied"] = metrics.Emptied(pool),
                ["end"] = Stats.Sheet.Current(pool),
            };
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
