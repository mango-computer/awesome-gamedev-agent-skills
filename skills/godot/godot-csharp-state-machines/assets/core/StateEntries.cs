// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Fsm;

/// <summary>
/// What a state declares about how it is entered, in <see cref="State{TContext}.Entries"/>:
/// <code>
/// enter.From("grounded").When(m => m.ConsumeDash()).Priority(50);
/// enter.FromAny().On&lt;Hurt&gt;((m, hit) => m.Health > 0).Push();
/// enter.Guard(m => m.DashCooldownLeft &lt;= 0.0, "cooldown");
/// </code>
/// Every tick the machine checks the entries of all its states, highest priority first; the first
/// one whose source is active and whose condition holds decides. If its state is already active
/// it holds the machine there, so a lower entry cannot steal the turn.
/// </summary>
public sealed class StateEntries<TContext> where TContext : class
{
    internal readonly List<EntryRule<TContext>> Rules = new();
    internal readonly List<(Func<TContext, bool> Allow, string Reason)> Guards = new();
    internal readonly List<string> ExitIds = new();
    internal readonly List<string> Problems = new();

    /// <summary>Enter from these states, or from any state inside them.</summary>
    public Entry<TContext> From(params string[] states)
    {
        if (states == null || states.Length == 0)
            Problems.Add("From() needs at least one state id; use FromAny() for every state");
        else if (Array.Exists(states, string.IsNullOrWhiteSpace))
            Problems.Add("From(): a state id is empty");
        var rule = new EntryRule<TContext> { Sources = states is { Length: > 0 } ? states : null };
        Rules.Add(rule);
        return new Entry<TContext>(rule, Problems);
    }

    /// <summary>Enter from whatever state is active.</summary>
    public Entry<TContext> FromAny()
    {
        var rule = new EntryRule<TContext>();
        Rules.Add(rule);
        return new Entry<TContext>(rule, Problems);
    }

    /// <summary>
    /// The states this one leaves for with To() or Push() from Tick() or Handle(): the other half
    /// of the graph. Start() and Add() check that they exist, Remove() keeps them, ToMermaid()
    /// draws them, and a strict machine (the default) refuses an exit that neither this list nor
    /// the target's entries declare. Done, Restart and Pop need no entry here.
    /// </summary>
    public StateEntries<TContext> Exits(params string[] states)
    {
        if (states == null || states.Length == 0)
            Problems.Add("Exits() needs at least one state id");
        else if (Array.Exists(states, string.IsNullOrWhiteSpace))
            Problems.Add("Exits(): a state id is empty");
        else
            ExitIds.AddRange(states);
        return this;
    }

    /// <summary>Entering this state, by any route, needs every guard to allow it.</summary>
    public StateEntries<TContext> Guard(Func<TContext, bool> allow, string reason)
    {
        if (allow == null)
            Problems.Add($"Guard \"{reason}\": the condition is null");
        if (string.IsNullOrWhiteSpace(reason))
            Problems.Add("a guard needs a reason: it is what Blocked records and metrics show");
        Guards.Add((allow, reason));
        return this;
    }
}

/// <summary>One way into a state. Give it a condition with When() or an event with On&lt;T&gt;().</summary>
public sealed class Entry<TContext> where TContext : class
{
    private readonly EntryRule<TContext> _rule;
    private readonly List<string> _problems;

    internal Entry(EntryRule<TContext> rule, List<string> problems)
    {
        _rule = rule;
        _problems = problems;
    }

    /// <summary>Checked every Tick() while a source is active, before the active states tick.</summary>
    public Entry<TContext> When(Func<TContext, bool> condition)
    {
        if (condition == null)
            _problems.Add("When(): the condition is null");
        if (_rule.HasTrigger)
            _problems.Add("an entry takes When() or On<T>(), not both");
        _rule.When = condition;
        _rule.HasTrigger = true;
        return this;
    }

    /// <summary>Checked when TEvent is sent, before the active states see it. `when` may filter.</summary>
    public Entry<TContext> On<TEvent>(Func<TContext, TEvent, bool> when = null) where TEvent : struct
    {
        if (_rule.HasTrigger)
            _problems.Add("an entry takes When() or On<T>(), not both");
        _rule.EventType = typeof(TEvent);
        _rule.EventId = EventId<TEvent>.Value;
        _rule.EventWhen = when;
        _rule.HasTrigger = true;
        return this;
    }

    /// <summary>Suspend the active state and enter on top of it; a Pop() resumes it.</summary>
    public Entry<TContext> Push()
    {
        _rule.Push = true;
        return this;
    }

    /// <summary>Higher runs first. Equal priorities run in the order the states were added.</summary>
    public Entry<TContext> Priority(int priority)
    {
        _rule.Priority = priority;
        return this;
    }

    /// <summary>The cause written in the transition record (default "entry", or the event id).</summary>
    public Entry<TContext> Because(string cause)
    {
        if (string.IsNullOrWhiteSpace(cause))
            _problems.Add("Because(): the cause is empty");
        _rule.Cause = cause;
        return this;
    }
}

internal sealed class EntryRule<TContext> where TContext : class
{
    public string[] Sources;                    // null: from any state
    public State<TContext>[] SourceStates;      // resolved when the machine's states change
    public Func<TContext, bool> When;
    public Type EventType;                      // null: a tick entry
    public string EventId;
    public Delegate EventWhen;                  // Func<TContext, TEvent, bool> or null
    public bool HasTrigger;
    public bool Push;
    public int Priority;
    public string Cause;
    public State<TContext> Target;
    public long Order;

    public string Label => Cause ?? EventId ?? "";
}
