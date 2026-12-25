// godot-csharp-state-machines stats v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.ExceptionServices;

namespace GameStats;

/// <summary>
/// An actor's stats, registered by id like the states of a machine: plain stats (speed, gravity,
/// protection) and pools with a current value and a max (health, stamina, sanity). Modifiers
/// change the stats while they last; timed ones expire in Tick(). Changes are reported to
/// observers only on Flush(), once per step, so a stat that changes ten times in a step is
/// reported once and nothing is reported in the middle of a transition. A listener may change the
/// sheet while it is told (a HUD rule, a sound): that change is reported on the next Flush().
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

    /// <summary>What changed since the last Flush(). Two of them: one collects, the other is being reported.</summary>
    private sealed class Changes
    {
        public readonly HashSet<string> Stats = new();
        public readonly HashSet<string> Pools = new();
        public readonly List<string> RemovedStats = new();
        public readonly List<(Entry Entry, double Seconds)> Added = new();
        public readonly List<(Modifier Modifier, string Reason)> Removed = new();

        public void Clear()
        {
            Stats.Clear();
            Pools.Clear();
            RemovedStats.Clear();
            Added.Clear();
            Removed.Clear();
        }
    }

    private readonly Dictionary<string, StatData> _stats = new();
    private readonly Dictionary<string, PoolData> _pools = new();
    private readonly Dictionary<string, Entry> _active = new();
    private readonly List<Entry> _timed = new();
    private readonly List<Entry> _scratch = new();
    private readonly List<IStatObserver> _observers = new();
    private IStatObserver[] _listening = Array.Empty<IStatObserver>();   // a copy Flush() walks
    private Changes _pending = new();
    private Changes _reporting = new();
    private bool _flushing;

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
        Finite(value, nameof(value));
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
        _pending.Pools.Add(id);
        Metrics.Pool(id, _pools[id].Current, _pools[id].Current);
        Revive(id);
    }

    public bool Has(string id) => id != null && (_stats.ContainsKey(id) || _pools.ContainsKey(id));

    public bool IsPool(string id) => id != null && _pools.ContainsKey(id);

    /// <summary>
    /// Takes a stat or a pool (with its max) out of the sheet, and the modifiers on it ("removed").
    /// Returns false if there is no such id. The max of a pool goes only with its pool.
    /// </summary>
    public bool Unregister(string id)
    {
        if (id != null && _pools.TryGetValue(id, out PoolData pool))
        {
            _pools.Remove(id);
            _pending.Pools.Remove(id);
            _pending.RemovedStats.Add(id);
            Unregister(pool.MaxStat);
            return true;
        }
        if (id == null || !_stats.TryGetValue(id, out StatData stat))
            return false;
        if (stat.Pool != null && _pools.ContainsKey(stat.Pool))
            throw new InvalidOperationException($"\"{id}\" is the max of the pool \"{stat.Pool}\": unregister the pool");
        foreach (Entry active in stat.Modifiers.ToArray())
            Detach(active, "removed");
        _stats.Remove(id);
        _pending.Stats.Remove(id);
        _pending.RemovedStats.Add(id);
        return true;
    }

    public static string MaxOf(string pool) => pool + "_max";

    public float Base(string stat) => Stat(stat).Base;

    public void SetBase(string stat, float value)
    {
        Finite(value, nameof(value));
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
        Finite(amount, nameof(amount));
        PoolData data = Pool(pool);
        if (amount < 0f || data.Current < amount)
            return false;
        SetCurrent(pool, data, data.Current - amount);
        return true;
    }

    /// <summary>Takes up to `amount`, never below 0. Returns what was taken.</summary>
    public float Drain(string pool, float amount)
    {
        Finite(amount, nameof(amount));
        PoolData data = Pool(pool);
        float taken = Math.Clamp(amount, 0f, data.Current);
        SetCurrent(pool, data, data.Current - taken);
        return taken;
    }

    /// <summary>Gives up to `amount`, never above the max. Returns what was given.</summary>
    public float Restore(string pool, float amount)
    {
        Finite(amount, nameof(amount));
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

    // --- Saving -------------------------------------------------------------------------------

    /// <summary>Every base, every pool's current value and the modifiers in effect, with their time left.</summary>
    public SheetSnapshot Snapshot()
    {
        var bases = new Dictionary<string, float>(_stats.Count);
        var modifiers = new List<SavedModifier>(_active.Count);
        foreach (var (id, stat) in _stats)
        {
            bases[id] = stat.Base;
            foreach (Entry entry in stat.Modifiers)
            {
                Modifier m = entry.Modifier;
                modifiers.Add(new SavedModifier(m.Id, m.Stat, m.Kind, m.Value, m.Seconds, m.Source, m.Label, entry.Remaining));
            }
        }
        var pools = new Dictionary<string, float>(_pools.Count);
        foreach (var (id, pool) in _pools)
            pools[id] = pool.Current;
        return new SheetSnapshot(bases, pools, modifiers);
    }

    /// <summary>
    /// Puts the sheet back to a snapshot: bases, modifiers with their time left, then the pools. The
    /// sheet must already hold the same stats and pools (install the features first). A Decorate
    /// modifier is a function, so `decorator` builds it again from its saved data (by id); without
    /// it, restoring one throws. Everything is checked before anything changes, and the changes are
    /// reported on the next Flush(), like any other.
    /// </summary>
    public void Restore(SheetSnapshot snapshot, Func<SavedModifier, Modifier> decorator = null)
    {
        ArgumentNullException.ThrowIfNull(snapshot);
        foreach (string id in snapshot.Bases.Keys)
        {
            if (!_stats.ContainsKey(id))
                throw new KeyNotFoundException($"the snapshot has a stat \"{id}\" this sheet lacks: install its feature first");
        }
        foreach (string id in snapshot.Pools.Keys)
        {
            if (!_pools.ContainsKey(id))
                throw new KeyNotFoundException($"the snapshot has a pool \"{id}\" this sheet lacks: install its feature first");
        }
        var built = new List<(Modifier Modifier, double Remaining)>(snapshot.Modifiers.Count);
        foreach (SavedModifier saved in snapshot.Modifiers)
        {
            Modifier modifier = saved.Kind != ModifierKind.Decorate
                ? new Modifier(saved.Id, saved.Stat, saved.Kind, saved.Value, saved.Seconds, saved.Source, saved.Label)
                : decorator?.Invoke(saved) ?? throw new InvalidOperationException(
                    $"modifier \"{saved.Id}\" is a function: pass a decorator that builds it again");
            if (!_stats.ContainsKey(modifier.Stat ?? ""))
                throw new KeyNotFoundException($"modifier \"{saved.Id}\": no stat \"{modifier.Stat}\"");
            built.Add((modifier, saved.Remaining));
        }
        _scratch.Clear();
        _scratch.AddRange(_active.Values);
        foreach (Entry active in _scratch)
            Detach(active, "removed");
        foreach (var (id, value) in snapshot.Bases)
            SetBase(id, value);
        foreach (var (modifier, remaining) in built)
        {
            Apply(modifier);
            if (modifier.Seconds > 0.0)
                _active[modifier.Id].Remaining = Math.Clamp(remaining, 0.0, modifier.Seconds);   // reported with its full seconds
        }
        foreach (var (id, current) in snapshot.Pools)
            SetCurrent(id, _pools[id], Math.Clamp(current, 0f, Max(id)));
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
        if (!float.IsFinite(modifier.Value))
            throw new ArgumentException($"modifier \"{modifier.Id}\": the value {modifier.Value} is not a finite number", nameof(modifier));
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
        _pending.Added.Add((active, active.Remaining));   // before Recompute: a decorator that throws leaves it reported
        Metrics.CountApplied(modifier.Id);
        Recompute(modifier.Stat, stat);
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
        if (observer == null || _observers.Contains(observer))
            return;
        _observers.Add(observer);
        _listening = _observers.ToArray();
    }

    public void Unobserve(IStatObserver observer)
    {
        if (_observers.Remove(observer))
            _listening = _observers.ToArray();
    }

    /// <summary>
    /// Tells the observers what changed since the last Flush(): removals, additions, stats, pools.
    /// What a listener changes while it is told goes to the next Flush(). A listener that throws
    /// does not silence the others; the first exception is thrown again at the end.
    /// </summary>
    public void Flush()
    {
        if (_flushing)
            return;                                  // a listener's Flush(): its changes wait for the next one
        _flushing = true;
        Changes report = _pending;
        _pending = _reporting;                       // empty: collects what the listeners change
        _reporting = report;
        ExceptionDispatchInfo fault = null;
        try
        {
            IStatObserver[] observers = _listening;
            for (int i = 0; i < observers.Length; i++)
            {
                try
                {
                    Report(observers[i], report);
                }
                catch (Exception error)
                {
                    fault ??= ExceptionDispatchInfo.Capture(error);
                }
            }
        }
        finally
        {
            report.Clear();
            _flushing = false;
        }
        fault?.Throw();
    }

    private void Report(IStatObserver observer, Changes report)
    {
        foreach (var (modifier, reason) in report.Removed)
            observer.OnModifierRemoved(modifier, reason);
        foreach (string id in report.RemovedStats)
            observer.OnStatRemoved(id);
        foreach (var (entry, seconds) in report.Added)
            observer.OnModifierAdded(entry.Modifier, seconds);
        foreach (string id in report.Stats)
        {
            if (_stats.TryGetValue(id, out StatData stat))   // the current value: a listener may have changed it
                observer.OnStatChanged(id, stat.Value);
        }
        foreach (string id in report.Pools)
        {
            if (_pools.TryGetValue(id, out PoolData pool) && _stats.TryGetValue(pool.MaxStat, out StatData max))
                observer.OnPoolChanged(id, pool.Current, max.Value);
        }
    }

    // --- Inside -----------------------------------------------------------------------------------

    private void Detach(Entry active, string reason)
    {
        Modifier modifier = active.Modifier;
        _active.Remove(modifier.Id);
        _timed.Remove(active);
        StatData stat = _stats[modifier.Stat];
        stat.Modifiers.Remove(active);
        // Added and taken away before anyone was told: tell nobody (the real order is lost otherwise).
        int pending = _pending.Added.FindIndex(added => added.Entry == active);
        if (pending >= 0)
            _pending.Added.RemoveAt(pending);
        else
            _pending.Removed.Add((modifier, reason));
        Recompute(modifier.Stat, stat);
    }

    /// <summary>A stat added again after Unregister() is reported as new, not as removed.</summary>
    private void Revive(string id) => _pending.RemovedStats.Remove(id);

    private static void Finite(float value, string name)
    {
        if (!float.IsFinite(value))
            throw new ArgumentOutOfRangeException(name, value, "must be a finite number");
    }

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
        _pending.Stats.Add(id);
        if (stat.Pool != null && _pools.TryGetValue(stat.Pool, out PoolData pool))
        {
            if (pool.Current > value)
            {
                Metrics.Pool(stat.Pool, pool.Current, value);
                pool.Current = value;                // a lower max takes the excess away
            }
            _pending.Pools.Add(stat.Pool);
        }
    }

    private void SetCurrent(string id, PoolData pool, float value)
    {
        if (value == pool.Current)
            return;
        Metrics.Pool(id, pool.Current, value);
        pool.Current = value;
        _pending.Pools.Add(id);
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
