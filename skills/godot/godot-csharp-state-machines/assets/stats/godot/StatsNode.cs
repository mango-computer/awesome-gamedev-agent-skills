// godot-csharp-state-machines stats v1 (Godot 4.8 .NET). Needs the files in stats/core/.
using System;
using System.Collections.Generic;
using Godot;

namespace GameStats;

/// <summary>
/// Hosts an engine-free StatSheet in the scene tree and re-emits what changed as Godot signals,
/// once per Flush() (the actor's core flushes at the end of each step). The HUD, audio and
/// telemetry listen here; the stats never know them. Not generic, so it can be added in the editor.
/// </summary>
public partial class StatsNode : Node, IStatObserver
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

    private readonly Dictionary<string, StringName> _names = new();

    public StatSheet Sheet { get; private set; }

    /// <summary>The full modifier, for C# listeners such as StatsTelemetry (a record is not a Variant).</summary>
    public event Action<Modifier, double> Added;

    public event Action<Modifier, string> Removed;

    /// <summary>Observes the sheet. Call it from the actor's _Ready().</summary>
    public void Run(StatSheet sheet)
    {
        ArgumentNullException.ThrowIfNull(sheet);
        if (Sheet != null && Sheet != sheet)
            Sheet.Unobserve(this);
        Sheet = sheet;
        sheet.Observe(this);
    }

    public override void _EnterTree() => Sheet?.Observe(this);

    public override void _ExitTree() => Sheet?.Unobserve(this);

    void IStatObserver.OnStatChanged(string stat, float value) => EmitSignalStatChanged(Cached(stat), value);

    void IStatObserver.OnPoolChanged(string pool, float current, float max) => EmitSignalPoolChanged(Cached(pool), current, max);

    void IStatObserver.OnModifierAdded(Modifier modifier, double seconds)
    {
        EmitSignalModifierAdded(Cached(modifier.Id), Cached(modifier.Stat), seconds);
        Added?.Invoke(modifier, seconds);
    }

    void IStatObserver.OnModifierRemoved(Modifier modifier, string reason)
    {
        EmitSignalModifierRemoved(Cached(modifier.Id), Cached(modifier.Stat), Cached(reason));
        Removed?.Invoke(modifier, reason);
    }

    void IStatObserver.OnStatRemoved(string id) => EmitSignalStatRemoved(Cached(id));

    private StringName Cached(string id)
    {
        if (!_names.TryGetValue(id, out StringName name))
            _names[id] = name = new StringName(id);
        return name;
    }
}
