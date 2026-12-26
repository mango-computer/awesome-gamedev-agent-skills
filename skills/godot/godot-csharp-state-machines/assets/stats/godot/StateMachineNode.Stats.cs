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
/// others, and held like them while a Hold() is open. HUD bars, audio and telemetry connect to one
/// node: the machine's.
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

    private const byte HeldStat = 10;
    private const byte HeldPool = 11;
    private const byte HeldAdded = 12;
    private const byte HeldRemoved = 13;
    private const byte HeldStatRemoved = 14;

    private readonly Dictionary<string, StringName> _statNames = new();
    private Action<Modifier, double>[] _added = Array.Empty<Action<Modifier, double>>();
    private Action<Modifier, string>[] _removed = Array.Empty<Action<Modifier, string>>();

    /// <summary>The sheet given to RunStats(), or null.</summary>
    public StatSheet Stats { get; private set; }

    /// <summary>
    /// The full modifier, for C# listeners such as StatsTelemetry (a record is not a Variant). Each
    /// listener runs on its own, like Transitioned's.
    /// </summary>
    public event Action<Modifier, double> StatModifierAdded
    {
        add => _added = With(_added, value);
        remove => _added = Without(_added, value);
    }

    public event Action<Modifier, string> StatModifierRemoved
    {
        add => _removed = With(_removed, value);
        remove => _removed = Without(_removed, value);
    }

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

    void IStatObserver.OnStatChanged(string stat, float value) =>
        Keep(new Held { What = HeldStat, Id = stat, First = value });

    void IStatObserver.OnPoolChanged(string pool, float current, float max) =>
        Keep(new Held { What = HeldPool, Id = pool, First = current, Second = max });

    void IStatObserver.OnModifierAdded(Modifier modifier, double seconds) =>
        Keep(new Held { What = HeldAdded, Payload = modifier, Number = seconds });

    void IStatObserver.OnModifierRemoved(Modifier modifier, string reason) =>
        Keep(new Held { What = HeldRemoved, Payload = modifier, Text = reason });

    void IStatObserver.OnStatRemoved(string id) => Keep(new Held { What = HeldStatRemoved, Id = id });

    /// <summary>Held while a Hold() is open, emitted at once otherwise.</summary>
    private void Keep(Held held)
    {
        if (_holds > 0)
            _held.Add(held);
        else
            EmitHeldExtension(held);
    }

    partial void EmitHeldExtension(Held held)
    {
        switch (held.What)
        {
            case HeldStat:
                EmitSignalStatChanged(StatName(held.Id), held.First);
                break;
            case HeldPool:
                EmitSignalPoolChanged(StatName(held.Id), held.First, held.Second);
                break;
            case HeldAdded:
                var added = (Modifier)held.Payload;
                EmitSignalModifierAdded(StatName(added.Id), StatName(added.Stat), held.Number);
                foreach (Action<Modifier, double> listener in _added)
                {
                    try
                    {
                        listener(added, held.Number);
                    }
                    catch (Exception error)
                    {
                        ListenerError?.Invoke(this, error);
                    }
                }
                break;
            case HeldRemoved:
                var removed = (Modifier)held.Payload;
                EmitSignalModifierRemoved(StatName(removed.Id), StatName(removed.Stat), StatName(held.Text));
                foreach (Action<Modifier, string> listener in _removed)
                {
                    try
                    {
                        listener(removed, held.Text);
                    }
                    catch (Exception error)
                    {
                        ListenerError?.Invoke(this, error);
                    }
                }
                break;
            case HeldStatRemoved:
                EmitSignalStatRemoved(StatName(held.Id));
                break;
        }
    }

    private StringName StatName(string id)
    {
        if (!_statNames.TryGetValue(id, out StringName name))
            _statNames[id] = name = new StringName(id);
        return name;
    }
}
