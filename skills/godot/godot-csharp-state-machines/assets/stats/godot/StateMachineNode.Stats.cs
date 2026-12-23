// godot-csharp-state-machines stats v1 (Godot 4.8 .NET). Needs fsm/godot/StateMachineNode.cs and
// the files in stats/core/. Copy it only with the stats module: it adds the stats signals to the
// machine's node, so the machine stays the one place listeners connect to.
using System;
using System.Collections.Generic;
using GameStats;
using Godot;

namespace Fsm;

/// <summary>
/// The stats facet of StateMachineNode: after RunStats(sheet), every Flush() of the sheet (once per
/// step, from the actor's core) is re-emitted here as signals, next to StateChanged and the
/// others. HUD bars, audio and telemetry connect to one node: the machine's.
/// </summary>
public partial class StateMachineNode : IStatObserver
{
    [Signal] public delegate void StatChangedEventHandler(StringName stat, float value);

    /// <summary>A pool's current value or its max changed: health, stamina, sanity.</summary>
    [Signal] public delegate void PoolChangedEventHandler(StringName pool, float current, float max);

    /// <summary>A modifier came into effect (or was applied again); seconds = 0 for an untimed one.</summary>
    [Signal] public delegate void ModifierAddedEventHandler(StringName id, StringName stat, double seconds);

    /// <summary>A modifier left: reason "expired", "removed" or "replaced".</summary>
    [Signal] public delegate void ModifierRemovedEventHandler(StringName id, StringName stat, StringName reason);

    /// <summary>A stat or pool left the sheet (its feature was taken away).</summary>
    [Signal] public delegate void StatRemovedEventHandler(StringName id);

    private readonly Dictionary<string, StringName> _statNames = new();

    /// <summary>The sheet given to RunStats(), or null.</summary>
    public StatSheet Stats { get; private set; }

    /// <summary>The full modifier, for C# listeners such as StatsTelemetry (a record is not a Variant).</summary>
    public event Action<Modifier, double> StatModifierAdded;

    public event Action<Modifier, string> StatModifierRemoved;

    /// <summary>Re-emits the sheet's changes as this node's signals. Call it from the actor's _Ready().</summary>
    public void RunStats(StatSheet sheet)
    {
        ArgumentNullException.ThrowIfNull(sheet);
        if (Stats != null && Stats != sheet)
            Stats.Unobserve(this);
        Stats = sheet;
        sheet.Observe(this);
    }

    partial void OnEnterTreeExtension() => Stats?.Observe(this);

    partial void OnExitTreeExtension() => Stats?.Unobserve(this);

    void IStatObserver.OnStatChanged(string stat, float value) => EmitSignalStatChanged(StatName(stat), value);

    void IStatObserver.OnPoolChanged(string pool, float current, float max) => EmitSignalPoolChanged(StatName(pool), current, max);

    void IStatObserver.OnModifierAdded(Modifier modifier, double seconds)
    {
        EmitSignalModifierAdded(StatName(modifier.Id), StatName(modifier.Stat), seconds);
        StatModifierAdded?.Invoke(modifier, seconds);
    }

    void IStatObserver.OnModifierRemoved(Modifier modifier, string reason)
    {
        EmitSignalModifierRemoved(StatName(modifier.Id), StatName(modifier.Stat), StatName(reason));
        StatModifierRemoved?.Invoke(modifier, reason);
    }

    void IStatObserver.OnStatRemoved(string id) => EmitSignalStatRemoved(StatName(id));

    private StringName StatName(string id)
    {
        if (!_statNames.TryGetValue(id, out StringName name))
            _statNames[id] = name = new StringName(id);
        return name;
    }
}
