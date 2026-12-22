// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Fsm;

/// <summary>
/// Counters for one machine since it was created: entries and seconds per state, transitions per
/// edge, refusals per reason and unhandled events per event id. Feeds debug views, the telemetry
/// summary and coverage checks in tests.
/// </summary>
public sealed class StateMetrics
{
    private sealed class Stat
    {
        public int Entries;
        public double Seconds;
    }

    private readonly Dictionary<string, Stat> _states = new();
    private readonly Dictionary<(string From, string To), int> _edges = new();
    private readonly Dictionary<string, int> _blocked = new();
    private readonly Dictionary<string, int> _unhandled = new();
    private readonly Func<string, double> _liveSeconds;

    internal StateMetrics(Func<string, double> liveSeconds) => _liveSeconds = liveSeconds;

    /// <summary>Every id the machine has had, including states removed since (their counts stay).</summary>
    public IEnumerable<string> StateIds => _states.Keys;

    /// <summary>Change, Restart, Push and Pop transitions (not Start, Stop or refusals).</summary>
    public int Transitions { get; private set; }

    public int Loops { get; private set; }

    /// <summary>Pushes that dropped the oldest suspended state because the stack was full.</summary>
    public int StackDrops { get; internal set; }

    /// <summary>Times each transition was taken, keyed by (from id, to id).</summary>
    public IReadOnlyDictionary<(string From, string To), int> Edges => _edges;

    /// <summary>Refused transitions per reason: a guard's reason, "empty_stack", "already_active", "suspended", "missing".</summary>
    public IReadOnlyDictionary<string, int> Blocked => _blocked;

    /// <summary>Events nobody handled, per event id ("trigger:name" for unknown Fire() names).</summary>
    public IReadOnlyDictionary<string, int> Unhandled => _unhandled;

    public int Entries(string stateId) => _states.TryGetValue(stateId, out Stat stat) ? stat.Entries : 0;

    /// <summary>Seconds spent in the state over every visit, the current one included.</summary>
    public double Seconds(string stateId) =>
        _states.TryGetValue(stateId, out Stat stat) ? stat.Seconds + _liveSeconds(stateId) : 0.0;

    internal void Register(string stateId) => _states.TryAdd(stateId, new Stat());

    internal void CountEntry(string stateId) => _states[stateId].Entries++;

    internal void AddSeconds(string stateId, double seconds) => _states[stateId].Seconds += seconds;

    internal void CountUnhandled(string eventId) =>
        _unhandled[eventId] = _unhandled.TryGetValue(eventId, out int count) ? count + 1 : 1;

    internal void Record(in TransitionRecord record)
    {
        switch (record.Kind)
        {
            case TransitionKind.Change or TransitionKind.Restart or TransitionKind.Push or TransitionKind.Pop:
                Transitions++;
                var edge = (record.From, record.To);
                _edges[edge] = _edges.TryGetValue(edge, out int taken) ? taken + 1 : 1;
                break;
            case TransitionKind.Blocked:
                _blocked[record.Cause] = _blocked.TryGetValue(record.Cause, out int refused) ? refused + 1 : 1;
                break;
            case TransitionKind.LoopAborted:
                Loops++;
                break;
        }
    }
}
