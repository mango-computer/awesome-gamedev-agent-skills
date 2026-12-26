// godot-csharp-state-machines stats v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;

namespace GameStats;

/// <summary>
/// How a modifier changes its stat. The value is (base + flats) × (1 + percents) × each (1 + more),
/// then each decorator in the order they were applied, then the stat's range.
/// </summary>
public enum ModifierKind : byte
{
    /// <summary>Added to the base: +1 protection.</summary>
    Flat,
    /// <summary>Summed with the other percentages of the stat, then applied once: +50% and +20% give ×1.7.</summary>
    Percent,
    /// <summary>Multiplies on its own by (1 + value): running ×1.7 is +0.7, crouching ×0.45 is -0.55.</summary>
    More,
    /// <summary>A function that wraps the value (C#'s function decorator): a cap, a curve. Keep it pure.</summary>
    Decorate,
}

/// <summary>
/// A change to one stat. Id identifies it: applying the same id again replaces it and restarts
/// its time. Seconds &lt;= 0 lasts until removed (by id or by source). Source says who owns it (a
/// state id, "pickup", "sanity"), so an owner removes all of its own at once. Label, when set, is
/// what a HUD shows.
/// </summary>
public sealed record Modifier(
    string Id, string Stat, ModifierKind Kind, float Value, double Seconds = 0.0, string Source = "", string Label = null)
{
    /// <summary>For Decorate: the function applied to the value. It must not read changing state.</summary>
    public System.Func<float, float> Transform { get; init; }

    /// <summary>A modifier that wraps the stat's value in a function: Decorate("carry", "speed", v => MathF.Min(v, 2.7f)).</summary>
    public static Modifier Decorate(string id, string stat, System.Func<float, float> transform, double seconds = 0.0,
        string source = "", string label = null) =>
        new(id, stat, ModifierKind.Decorate, 0f, seconds, source, label) { Transform = transform };
}

/// <summary>A modifier in effect and the seconds it has left (0 for an untimed one).</summary>
public readonly record struct ActiveModifier(Modifier Modifier, double Remaining);

/// <summary>A modifier in a save: its data and the seconds it had left. A Decorate one comes back through the game's factory.</summary>
public sealed record SavedModifier(
    string Id, string Stat, ModifierKind Kind, float Value, double Seconds, string Source, string Label, double Remaining);

/// <summary>
/// A sheet at one moment, for a save file (it serializes to JSON as is): every stat's base, every
/// pool's current value and the modifiers in effect, in the order they were applied to each stat.
/// </summary>
public sealed record SheetSnapshot(
    IReadOnlyDictionary<string, float> Bases, IReadOnlyDictionary<string, float> Pools, IReadOnlyList<SavedModifier> Modifiers);

/// <summary>Told about changes once per Flush(): stats, pools, modifiers added or removed.</summary>
public interface IStatObserver
{
    void OnStatChanged(string stat, float value);

    void OnPoolChanged(string pool, float current, float max);

    void OnModifierAdded(Modifier modifier, double seconds);

    /// <summary>Reason: "expired", "removed" or "replaced".</summary>
    void OnModifierRemoved(Modifier modifier, string reason);

    /// <summary>A stat or pool left the sheet (its feature was removed).</summary>
    void OnStatRemoved(string id);
}
