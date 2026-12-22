// godot-csharp-state-machines stats v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Linq;

namespace GameStats;

/// <summary>
/// An actor's stats, registered by id like the states of a machine: plain stats (speed, gravity,
/// protection) and pools with a current value and a max (health, stamina, sanity). Modifiers
/// change the stats while they last; timed ones expire in Tick(). Changes are reported to
/// observers only on Flush(), once per step, so a stat that changes ten times in a step is
/// reported once and nothing is reported in the middle of a transition.
/// </summary>
public sealed class StatSheet
{
    private sealed class StatData
    {
        public float Base;
        public float Min;
        public float Max;
        public float Value;
        public readonly List<Entry> Modifiers = new();
        public string Pool;                          // the pool whose max this stat is, or null
    }

    private sealed class PoolData
    {
        public float Current;
        public string MaxStat;
    }

    private sealed class Entry
    {
        public Modifier Modifier;
        public double Remaining;
    }

    private readonly Dictionary<string, StatData> _stats = new();
    private readonly Dictionary<string, PoolData> _pools = new();
    private readonly Dictionary<string, Entry> _active = new();
    private readonly List<Entry> _timed = new();
    private readonly List<Entry> _scratch = new();
    private readonly List<IStatObserver> _observers = new();
    private readonly HashSet<string> _changedStats = new();
    private readonly HashSet<string> _changedPools = new();
    private readonly List<string> _removedStats = new();
    private readonly List<(Modifier Modifier, double Seconds)> _added = new();
    private readonly List<(Modifier Modifier, string Reason)> _removed = new();

    public IEnumerable<string> Stats => _stats.Keys;

    public StatMetrics Metrics { get; } = new();

    public IEnumerable<string> Pools => _pools.Keys;

    /// <summary>The modifiers in effect, for debug views and HUDs.</summary>
    public IEnumerable<ActiveModifier> Active
    {
        get
        {
            foreach (Entry active in _active.Values)
                yield return new ActiveModifier(active.Modifier, active.Remaining);
        }
    }

    /// <summary>The current value of a stat: base and modifiers, clamped to its range.</summary>
    public float this[string stat] => Stat(stat).Value;

    // --- Registering ----------------------------------------------------------------------------

    /// <summary>A plain stat. Its value is clamped to [min, max].</summary>
    public void Add(string id, float value, float min = float.MinValue, float max = float.MaxValue)
    {
        CheckNew(id);
        if (min > max)
            throw new ArgumentException($"stat \"{id}\": min {min} is above max {max}", nameof(min));
        var stat = new StatData { Base = value, Min = min, Max = max };
        _stats[id] = stat;
        Revive(id);
        Recompute(id, stat, force: true);
    }

    /// <summary>
    /// A pool: a current value from 0 to a max. The max is a stat named "{id}_max", so modifiers can
    /// raise or lower it. It starts full unless `start` says otherwise.
    /// </summary>
    public void AddPool(string id, float max, float? start = null)
    {
        CheckNew(id);
        string maxId = MaxOf(id);
        CheckNew(maxId);
        Add(maxId, max, min: 0f);
        _stats[maxId].Pool = id;
        _pools[id] = new PoolData { Current = Math.Clamp(start ?? max, 0f, max), MaxStat = maxId };
        _changedPools.Add(id);
        Metrics.Pool(id, _pools[id].Current, _pools[id].Current);
        Revive(id);
    }

    public bool Has(string id) => id != null && (_stats.ContainsKey(id) || _pools.ContainsKey(id));

    public bool IsPool(string id) => id != null && _pools.ContainsKey(id);

    /// <summary>
    /// Takes a stat or a pool (with its max) out of the sheet, and the modifiers on it ("removed").
    /// Returns false if there is no such id.
    /// </summary>
    public bool Unregister(string id)
    {
        if (id != null && _pools.TryGetValue(id, out PoolData pool))
        {
            _pools.Remove(id);
            _changedPools.Remove(id);
            _removedStats.Add(id);
            Unregister(pool.MaxStat);
            return true;
        }
        if (id == null || !_stats.TryGetValue(id, out StatData stat))
            return false;
        foreach (Entry active in stat.Modifiers.ToArray())
            Detach(active, "removed");
        _stats.Remove(id);
        _changedStats.Remove(id);
        _removedStats.Add(id);
        return true;
    }

    public static string MaxOf(string pool) => pool + "_max";

    public float Base(string stat) => Stat(stat).Base;

    public void SetBase(string stat, float value)
    {
        StatData data = Stat(stat);
        data.Base = value;
        Recompute(stat, data);
    }

    // --- Pools ----------------------------------------------------------------------------------

    public float Current(string pool) => Pool(pool).Current;

    public float Max(string pool) => this[Pool(pool).MaxStat];

    /// <summary>Takes `amount` only if there is that much; false and nothing taken otherwise.</summary>
    public bool Spend(string pool, float amount)
    {
        PoolData data = Pool(pool);
        if (amount < 0f || data.Current < amount)
            return false;
        SetCurrent(pool, data, data.Current - amount);
        return true;
    }

    /// <summary>Takes up to `amount`, never below 0. Returns what was taken.</summary>
    public float Drain(string pool, float amount)
    {
        PoolData data = Pool(pool);
        float taken = Math.Clamp(amount, 0f, data.Current);
        SetCurrent(pool, data, data.Current - taken);
        return taken;
    }

    /// <summary>Gives up to `amount`, never above the max. Returns what was given.</summary>
    public float Restore(string pool, float amount)
    {
        PoolData data = Pool(pool);
        float given = Math.Clamp(amount, 0f, Math.Max(Max(pool) - data.Current, 0f));
        SetCurrent(pool, data, data.Current + given);
        return given;
    }

    public void Fill(string pool)
    {
        PoolData data = Pool(pool);
        SetCurrent(pool, data, Max(pool));
    }

    // --- Modifiers ------------------------------------------------------------------------------

    /// <summary>Puts a modifier in effect. The same id again replaces it and restarts its time.</summary>
    public void Apply(Modifier modifier)
    {
        ArgumentNullException.ThrowIfNull(modifier);
        if (string.IsNullOrWhiteSpace(modifier.Id))
            throw new ArgumentException("a modifier needs an id", nameof(modifier));
        if (modifier.Kind == ModifierKind.Decorate && modifier.Transform == null)
            throw new ArgumentException($"modifier \"{modifier.Id}\": Decorate needs a Transform", nameof(modifier));
        if (!_stats.ContainsKey(modifier.Stat ?? ""))
            throw new KeyNotFoundException($"modifier \"{modifier.Id}\": no stat \"{modifier.Stat}\"");
        if (_active.TryGetValue(modifier.Id, out Entry old))
            Detach(old, "replaced");
        var active = new Entry { Modifier = modifier, Remaining = Math.Max(modifier.Seconds, 0.0) };
        _active[modifier.Id] = active;
        if (modifier.Seconds > 0.0)
            _timed.Add(active);
        StatData stat = _stats[modifier.Stat];
        stat.Modifiers.Add(active);
        Recompute(modifier.Stat, stat);
        _added.Add((modifier, active.Remaining));
        Metrics.CountApplied(modifier.Id);
    }

    public bool IsActive(string modifierId) => modifierId != null && _active.ContainsKey(modifierId);

    /// <summary>Seconds left of a timed modifier; 0 for an untimed or absent one.</summary>
    public double Remaining(string modifierId) =>
        modifierId != null && _active.TryGetValue(modifierId, out Entry active) ? active.Remaining : 0.0;

    public bool TryGet(string modifierId, out ActiveModifier modifier)
    {
        if (modifierId != null && _active.TryGetValue(modifierId, out Entry active))
        {
            modifier = new ActiveModifier(active.Modifier, active.Remaining);
            return true;
        }
        modifier = default;
        return false;
    }

    public bool Remove(string modifierId)
    {
        if (modifierId == null || !_active.TryGetValue(modifierId, out Entry active))
            return false;
        Detach(active, "removed");
        return true;
    }

    /// <summary>Removes every modifier of one owner (a state on Exit(), a level). Returns how many.</summary>
    public int RemoveSource(string source)
    {
        _scratch.Clear();
        foreach (Entry active in _active.Values)
        {
            if (active.Modifier.Source == source)
                _scratch.Add(active);
        }
        foreach (Entry active in _scratch)
            Detach(active, "removed");
        return _scratch.Count;
    }

    /// <summary>Counts down the timed modifiers and removes the ones that ran out ("expired").</summary>
    public void Tick(double dt)
    {
        foreach (Entry active in _active.Values)
            Metrics.AddSeconds(active.Modifier.Id, active.Modifier.Seconds > 0.0 ? Math.Min(dt, active.Remaining) : dt);
        for (int i = _timed.Count - 1; i >= 0; i--)
        {
            Entry active = _timed[i];
            active.Remaining -= dt;
            if (active.Remaining <= 1e-9)            // ten steps of 0.1 s must end a 1 s modifier
            {
                active.Remaining = 0.0;
                Detach(active, "expired");
            }
        }
    }

    // --- Reporting ------------------------------------------------------------------------------

    public void Observe(IStatObserver observer)
    {
        if (observer != null && !_observers.Contains(observer))
            _observers.Add(observer);
    }

    public void Unobserve(IStatObserver observer) => _observers.Remove(observer);

    /// <summary>Tells the observers what changed since the last Flush(): removals, additions, stats, pools.</summary>
    public void Flush()
    {
        foreach (IStatObserver observer in _observers)
        {
            foreach (var (modifier, reason) in _removed)
                observer.OnModifierRemoved(modifier, reason);
            foreach (string id in _removedStats)
                observer.OnStatRemoved(id);
            foreach (var (modifier, seconds) in _added)
                observer.OnModifierAdded(modifier, seconds);
            foreach (string stat in _changedStats)
                observer.OnStatChanged(stat, _stats[stat].Value);
            foreach (string pool in _changedPools)
                observer.OnPoolChanged(pool, _pools[pool].Current, Max(pool));
        }
        _removed.Clear();
        _removedStats.Clear();
        _added.Clear();
        _changedStats.Clear();
        _changedPools.Clear();
    }

    // --- Inside -----------------------------------------------------------------------------------

    private void Detach(Entry active, string reason)
    {
        Modifier modifier = active.Modifier;
        _active.Remove(modifier.Id);
        _timed.Remove(active);
        StatData stat = _stats[modifier.Stat];
        stat.Modifiers.Remove(active);
        Recompute(modifier.Stat, stat);
        _removed.Add((modifier, reason));
    }

    /// <summary>A stat added again after Unregister() is reported as new, not as removed.</summary>
    private void Revive(string id) => _removedStats.Remove(id);

    private void Recompute(string id, StatData stat, bool force = false)
    {
        float flat = 0f;
        float percent = 0f;
        float more = 1f;
        foreach (Entry active in stat.Modifiers)
        {
            Modifier m = active.Modifier;
            switch (m.Kind)
            {
                case ModifierKind.Flat:
                    flat += m.Value;
                    break;
                case ModifierKind.Percent:
                    percent += m.Value;
                    break;
                case ModifierKind.More:
                    more *= 1f + m.Value;
                    break;
            }
        }
        float value = (stat.Base + flat) * (1f + percent) * more;
        foreach (Entry active in stat.Modifiers)
        {
            if (active.Modifier.Kind == ModifierKind.Decorate && active.Modifier.Transform != null)
                value = active.Modifier.Transform(value);
        }
        value = Math.Clamp(value, stat.Min, stat.Max);
        if (!force && value == stat.Value)
            return;
        stat.Value = value;
        _changedStats.Add(id);
        if (stat.Pool != null && _pools.TryGetValue(stat.Pool, out PoolData pool))
        {
            if (pool.Current > value)
            {
                Metrics.Pool(stat.Pool, pool.Current, value);
                pool.Current = value;                // a lower max takes the excess away
            }
            _changedPools.Add(stat.Pool);
        }
    }

    private void SetCurrent(string id, PoolData pool, float value)
    {
        if (value == pool.Current)
            return;
        Metrics.Pool(id, pool.Current, value);
        pool.Current = value;
        _changedPools.Add(id);
    }

    private StatData Stat(string id)
    {
        if (id != null && _stats.TryGetValue(id, out StatData stat))
            return stat;
        throw new KeyNotFoundException($"no stat \"{id}\"" + (id != null && _pools.ContainsKey(id) ? $" (it is a pool: Current(\"{id}\"))" : ""));
    }

    private PoolData Pool(string id)
    {
        if (id != null && _pools.TryGetValue(id, out PoolData pool))
            return pool;
        throw new KeyNotFoundException($"no pool \"{id}\"");
    }

    private void CheckNew(string id)
    {
        if (string.IsNullOrWhiteSpace(id))
            throw new ArgumentException("a stat needs an id");
        if (Has(id))
            throw new ArgumentException($"the stat \"{id}\" is already registered");
    }
}
