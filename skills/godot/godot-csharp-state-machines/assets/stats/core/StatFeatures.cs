// godot-csharp-state-machines stats v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace GameStats;

/// <summary>
/// An optional part of an actor's stats, injected by id like a state: it registers its stats and
/// pools, may run a rule every step (sanity drains near danger) and owns its modifiers (their
/// Source is its Id). Removing it takes its stats and modifiers away.
/// </summary>
public abstract class StatFeature<TContext> where TContext : class
{
    public abstract string Id { get; }

    /// <summary>Registers the stats and pools it brings.</summary>
    public abstract void Install(StatSheet stats);

    /// <summary>Its rule, once per step, with the actor's model.</summary>
    public virtual void Tick(TContext context, StatSheet stats, double dt) { }

    /// <summary>Takes away what Install() and Tick() added. The default removes its modifiers.</summary>
    public virtual void Uninstall(StatSheet stats) => stats.RemoveSource(Id);
}

/// <summary>The features an actor has now, by id. Added and removed between steps.</summary>
public sealed class StatFeatures<TContext> where TContext : class
{
    private readonly Dictionary<string, StatFeature<TContext>> _byId = new();
    private readonly List<StatFeature<TContext>> _order = new();
    private StatFeature<TContext>[] _ticking = Array.Empty<StatFeature<TContext>>();   // a copy Tick() walks
    private readonly StatSheet _stats;
    private readonly TContext _context;

    public StatFeatures(StatSheet stats, TContext context)
    {
        _stats = stats ?? throw new ArgumentNullException(nameof(stats));
        _context = context ?? throw new ArgumentNullException(nameof(context));
    }

    public IEnumerable<string> Ids => _byId.Keys;

    public bool Has(string id) => id != null && _byId.ContainsKey(id);

    /// <summary>Installs the feature. False if one with its id is already there.</summary>
    public bool Add(StatFeature<TContext> feature)
    {
        ArgumentNullException.ThrowIfNull(feature);
        if (string.IsNullOrWhiteSpace(feature.Id))
            throw new ArgumentException("a feature needs an id", nameof(feature));
        if (_byId.ContainsKey(feature.Id))
            return false;
        feature.Install(_stats);
        _byId[feature.Id] = feature;
        _order.Add(feature);
        _ticking = _order.ToArray();
        return true;
    }

    /// <summary>Uninstalls the feature. False if there is none with that id.</summary>
    public bool Remove(string id)
    {
        if (id == null || !_byId.TryGetValue(id, out var feature))
            return false;
        feature.Uninstall(_stats);
        _byId.Remove(id);
        _order.Remove(feature);
        _ticking = _order.ToArray();
        return true;
    }

    /// <summary>
    /// Runs every feature's rule, in the order they were added. A rule may add or remove features
    /// (a one-shot rule removes itself): the others still run, and a removed one does not.
    /// </summary>
    public void Tick(double dt)
    {
        StatFeature<TContext>[] features = _ticking;
        for (int i = 0; i < features.Length; i++)
        {
            StatFeature<TContext> feature = features[i];
            if (_byId.TryGetValue(feature.Id, out var current) && current == feature)
                feature.Tick(_context, _stats, dt);
        }
    }
}
