// godot-csharp-state-machines stats v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;

namespace GameStats;

/// <summary>
/// Counters for one sheet since it was created: how often and how long each modifier was in
/// effect, and the lowest value and the times each pool ran empty. Feeds the fsm_stats telemetry
/// summary, debug views and balance tests.
/// </summary>
public sealed class StatMetrics
{
    private sealed class ModifierStat
    {
        public int Applied;
        public double Seconds;
    }

    private sealed class PoolStat
    {
        public float Lowest;
        public int Emptied;
    }

    private readonly Dictionary<string, ModifierStat> _modifiers = new();
    private readonly Dictionary<string, PoolStat> _pools = new();

    public IEnumerable<string> Modifiers => _modifiers.Keys;

    public IEnumerable<string> Pools => _pools.Keys;

    public int Applied(string modifierId) => _modifiers.TryGetValue(modifierId, out var m) ? m.Applied : 0;

    /// <summary>Seconds of Tick() the modifier was in effect, over every application.</summary>
    public double Seconds(string modifierId) => _modifiers.TryGetValue(modifierId, out var m) ? m.Seconds : 0.0;

    public float Lowest(string pool) => _pools.TryGetValue(pool, out var p) ? p.Lowest : 0f;

    /// <summary>Times the pool went from above 0 to 0 (stamina run dry, health lost).</summary>
    public int Emptied(string pool) => _pools.TryGetValue(pool, out var p) ? p.Emptied : 0;

    internal void CountApplied(string modifierId)
    {
        if (!_modifiers.TryGetValue(modifierId, out var m))
            _modifiers[modifierId] = m = new ModifierStat();
        m.Applied++;
    }

    internal void AddSeconds(string modifierId, double seconds)
    {
        if (_modifiers.TryGetValue(modifierId, out var m))
            m.Seconds += seconds;
    }

    internal void Pool(string pool, float before, float now)
    {
        if (!_pools.TryGetValue(pool, out var p))
            _pools[pool] = p = new PoolStat { Lowest = now };
        if (now < p.Lowest)
            p.Lowest = now;
        if (before > 0f && now <= 0f)
            p.Emptied++;
    }
}
