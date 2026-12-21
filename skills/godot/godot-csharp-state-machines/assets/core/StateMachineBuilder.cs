// godot-csharp-state-machines core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Fsm;

/// <summary>Build() found configuration errors. Errors lists every one of them.</summary>
public sealed class FsmConfigException : Exception
{
    public FsmConfigException(string machine, IReadOnlyList<string> errors)
        : base($"state machine '{machine}' has {errors.Count} configuration error(s):\n - " + string.Join("\n - ", errors))
    {
        Errors = errors;
    }

    public IReadOnlyList<string> Errors { get; }
}

/// <summary>
/// Describes a machine once and builds as many as needed: every Build() creates new state
/// instances from the registered factories and checks the whole description, so one definition
/// serves every enemy and every unit test. The machine it returns cannot be changed.
/// </summary>
public sealed class StateMachineBuilder<TContext> where TContext : class
{
    /// <summary>The states of one level: the top level, or the children of a composite state.</summary>
    public sealed class Level
    {
        internal readonly List<Entry> Entries = new();
        internal Type InitialType;

        public Level Add<T>() where T : State<TContext>, new() => Add(() => new T(), null);

        /// <summary>Registers a state built by a factory, for states that take constructor arguments.</summary>
        public Level Add<T>(Func<T> factory) where T : State<TContext> => Add(factory, null);

        /// <summary>Registers a composite state and its children.</summary>
        public Level Add<T>(Action<Level> children) where T : State<TContext>, new() => Add(() => new T(), children);

        public Level Add<T>(Func<T> factory, Action<Level> children) where T : State<TContext>
        {
            var entry = new Entry(typeof(T), factory);
            if (children != null)
            {
                entry.Children = new Level();
                children(entry.Children);
            }
            Entries.Add(entry);
            return this;
        }

        /// <summary>The state this level enters first.</summary>
        public Level Initial<T>() where T : State<TContext>
        {
            InitialType = typeof(T);
            return this;
        }
    }

    internal sealed class Entry
    {
        public Entry(Type type, Func<State<TContext>> factory)
        {
            Type = type;
            Factory = factory;
        }

        public Type Type { get; }
        public Func<State<TContext>> Factory { get; }
        public Level Children { get; set; }
    }

    internal sealed record TickRuleSpec(Type Target, Func<TContext, bool> When, string Cause, bool Push);

    internal abstract record EventRuleSpec(Type Target, string Cause, bool Push);

    internal sealed record EventRuleSpec<TEvent>(Type Target, Func<TContext, TEvent, bool> When, string Cause, bool Push)
        : EventRuleSpec(Target, Cause, Push) where TEvent : struct;

    internal sealed record GuardSpec(Type Target, Func<TContext, bool> Allow, string Reason);

    internal sealed record TriggerSpec(string Name, Func<StateMachine<TContext>, SendResult> Send);

    internal readonly Level Root = new();
    internal readonly List<TickRuleSpec> TickRules = new();
    internal readonly List<EventRuleSpec> EventRules = new();
    internal readonly List<GuardSpec> GuardSpecs = new();
    internal readonly List<TriggerSpec> Triggers = new();
    internal readonly List<string> Problems = new();

    public StateMachineBuilder(string name)
    {
        if (string.IsNullOrWhiteSpace(name))
            throw new ArgumentException("a machine needs a name: it appears in logs, signals and telemetry", nameof(name));
        Name = name;
    }

    public string Name { get; }

    internal int MaxChain { get; private set; } = 16;
    internal int MaxStack { get; private set; } = 4;
    internal int LogSize { get; private set; } = 64;

    public StateMachineBuilder<TContext> Add<T>() where T : State<TContext>, new()
    {
        Root.Add<T>();
        return this;
    }

    public StateMachineBuilder<TContext> Add<T>(Func<T> factory) where T : State<TContext>
    {
        Root.Add(factory);
        return this;
    }

    public StateMachineBuilder<TContext> Add<T>(Action<Level> children) where T : State<TContext>, new()
    {
        Root.Add<T>(children);
        return this;
    }

    public StateMachineBuilder<TContext> Add<T>(Func<T> factory, Action<Level> children) where T : State<TContext>
    {
        Root.Add(factory, children);
        return this;
    }

    public StateMachineBuilder<TContext> Initial<T>() where T : State<TContext>
    {
        Root.Initial<T>();
        return this;
    }

    /// <summary>
    /// From any state, checked at the start of every Tick() before the states run, in the order
    /// declared; the first true one wins. Never fires toward a state that is active or suspended.
    /// </summary>
    public StateMachineBuilder<TContext> AnyState<T>(Func<TContext, bool> when, string cause, bool push = false)
        where T : State<TContext>
    {
        if (when == null)
            Problems.Add($"AnyState<{typeof(T).Name}>: the condition is null");
        TickRules.Add(new TickRuleSpec(typeof(T), when, cause, push));
        return this;
    }

    /// <summary>
    /// From any state when TEvent arrives, checked before the active states see the event, so a
    /// child state cannot swallow it. `when` may filter on the context and the event.
    /// </summary>
    public StateMachineBuilder<TContext> AnyStateOn<TEvent, T>(string cause, Func<TContext, TEvent, bool> when = null,
        bool push = false) where TEvent : struct where T : State<TContext>
    {
        EventRules.Add(new EventRuleSpec<TEvent>(typeof(T), when, cause, push));
        return this;
    }

    /// <summary>Entering T (by To, Push, Restart or a rule) needs every guard of T to allow it.</summary>
    public StateMachineBuilder<TContext> Guard<T>(Func<TContext, bool> allow, string reason) where T : State<TContext>
    {
        if (allow == null)
            Problems.Add($"Guard<{typeof(T).Name}>: the condition is null");
        GuardSpecs.Add(new GuardSpec(typeof(T), allow, reason));
        return this;
    }

    /// <summary>Lets Fire(name) send `value`: for editor signal connections and data such as dialogue commands.</summary>
    public StateMachineBuilder<TContext> Trigger<TEvent>(string name, TEvent value = default) where TEvent : struct
    {
        Triggers.Add(new TriggerSpec(name, machine => machine.SendAs(in value, name)));
        return this;
    }

    public StateMachineBuilder<TContext> Limits(int maxChain = 16, int maxStack = 4, int logSize = 64)
    {
        if (maxChain < 1 || maxStack < 1 || logSize < 1)
            Problems.Add($"Limits({maxChain}, {maxStack}, {logSize}): every limit must be at least 1");
        MaxChain = maxChain;
        MaxStack = maxStack;
        LogSize = logSize;
        return this;
    }

    /// <summary>
    /// Creates new states, checks the whole description and returns a stopped machine; call
    /// Start(), or let StateMachineNode.Run() start it. Throws <see cref="FsmConfigException"/>
    /// listing every problem found.
    /// </summary>
    public StateMachine<TContext> Build(TContext context) => new(this, context);
}
