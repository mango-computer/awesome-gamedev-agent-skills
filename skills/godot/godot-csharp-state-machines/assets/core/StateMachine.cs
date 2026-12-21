// godot-csharp-state-machines core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Text;

namespace Fsm;

/// <summary>
/// A hierarchical state machine with guards, any-state rules and a pushdown stack, driven by
/// Tick(dt) and typed events. Built by <see cref="StateMachineBuilder{TContext}"/>.
/// Every step runs to completion: whatever is sent, started or stopped while a transition is
/// being applied (from a hook or a listener) is queued and runs when that step finishes.
/// </summary>
public sealed class StateMachine<TContext> : IStateMachine where TContext : class
{
    private sealed class TickRule
    {
        public State<TContext> Target;
        public Func<TContext, bool> When;
        public string Cause;
        public bool Push;
    }

    private sealed class EventRule
    {
        public State<TContext> Target;
        public StateMachineBuilder<TContext>.EventRuleSpec Spec;
    }

    private readonly struct Frame
    {
        public Frame(State<TContext> leaf, State<TContext> lca, State<TContext> pushedRoot)
        {
            Leaf = leaf;
            Lca = lca;
            PushedRoot = pushedRoot;
        }

        public State<TContext> Leaf { get; }        // the innermost state that was suspended
        public State<TContext> Lca { get; }         // stays active; null for the top level
        public State<TContext> PushedRoot { get; }  // the outermost state the push entered
    }

    private abstract class Pending
    {
        public abstract void Run(StateMachine<TContext> machine);
    }

    private sealed class PendingEvent<TEvent> : Pending where TEvent : struct
    {
        public TEvent Event;
        public string Cause;

        public override void Run(StateMachine<TContext> machine) => machine.Deliver(in Event, Cause);
    }

    private sealed class PendingStart : Pending
    {
        public override void Run(StateMachine<TContext> machine) => machine.StartNow();
    }

    private sealed class PendingStop : Pending
    {
        public override void Run(StateMachine<TContext> machine) => machine.StopNow();
    }

    private sealed class Holder<T>
    {
        public T Value;
    }

    private static readonly Pending StartRequest = new PendingStart();
    private static readonly Pending StopRequest = new PendingStop();

    private readonly TContext _context;
    private readonly Dictionary<Type, State<TContext>> _byType = new();
    private readonly Dictionary<string, State<TContext>> _byId = new();
    private readonly List<State<TContext>> _top = new();
    private readonly State<TContext> _initial;
    private readonly TickRule[] _tickRules;
    private readonly EventRule[] _eventRules;
    private readonly Dictionary<string, Func<StateMachine<TContext>, SendResult>> _triggers = new();
    private readonly int _maxChain;
    private readonly int _maxStack;

    private readonly List<State<TContext>> _path = new();   // index = depth; last = innermost active
    private readonly List<Frame> _stack = new();
    private readonly List<State<TContext>> _chain = new();
    private readonly List<string> _exited = new();
    private readonly List<string> _entered = new();
    private readonly Queue<Pending> _queue = new();
    private readonly List<ITransitionObserver> _observers = new();
    private readonly Dictionary<Type, object> _holders = new();

    private bool _draining;
    private int _hops;
    private int _stamp;
    private long _seq;
    private Type _eventType;

    internal StateMachine(StateMachineBuilder<TContext> builder, TContext context)
    {
        Name = builder.Name;
        _context = context;
        _maxChain = builder.MaxChain;
        _maxStack = builder.MaxStack;
        var errors = new List<string>(builder.Problems);
        if (context == null)
            errors.Add("Build() got a null context");

        AddLevel(builder.Root, null, _top, errors);
        if (_top.Count == 0)
            errors.Add("no states: call Add<T>() at least once");
        _initial = ResolveInitial(builder.Root, null, _top, errors);

        var tickRules = new List<TickRule>();
        foreach (var spec in builder.TickRules)
        {
            State<TContext> target = Known(spec.Target, $"AnyState<{spec.Target.Name}>", errors);
            CheckText(spec.Cause, $"AnyState<{spec.Target.Name}> cause", errors);
            tickRules.Add(new TickRule { Target = target, When = spec.When, Cause = spec.Cause, Push = spec.Push });
        }
        _tickRules = tickRules.ToArray();

        var eventRules = new List<EventRule>();
        foreach (var spec in builder.EventRules)
        {
            State<TContext> target = Known(spec.Target, $"AnyStateOn<..., {spec.Target.Name}>", errors);
            CheckText(spec.Cause, $"AnyStateOn<..., {spec.Target.Name}> cause", errors);
            eventRules.Add(new EventRule { Target = target, Spec = spec });
        }
        _eventRules = eventRules.ToArray();

        foreach (var guard in builder.GuardSpecs)
        {
            State<TContext> target = Known(guard.Target, $"Guard<{guard.Target.Name}>", errors);
            CheckText(guard.Reason, $"Guard<{guard.Target.Name}> reason", errors);
            target?.Guards.Add((guard.Allow, guard.Reason));
        }

        foreach (var trigger in builder.Triggers)
        {
            if (CheckText(trigger.Name, "Trigger name", errors) && !_triggers.TryAdd(trigger.Name, trigger.Send))
                errors.Add($"Trigger \"{trigger.Name}\" is declared twice");
        }

        if (errors.Count > 0)
            throw new FsmConfigException(Name, errors);

        Log = new TransitionLog(builder.LogSize);
        Metrics = new StateMetrics(_byId.Keys, LiveSeconds);
    }

    public string Name { get; }

    public bool Running { get; private set; }

    public string Current => Leaf?.Id ?? "";

    public string CurrentPath => Leaf?.Path ?? "";

    public int StackDepth => _stack.Count;

    public double Clock { get; private set; }

    public TransitionLog Log { get; }

    public StateMetrics Metrics { get; }

    public event Action<TransitionRecord> Transitioned;

    private State<TContext> Leaf => _path.Count > 0 ? _path[^1] : null;

    public void Start()
    {
        if (_draining)
        {
            _queue.Enqueue(StartRequest);
            return;
        }
        if (Running)
            return;
        BeginStep();
        try
        {
            StartNow();
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
    }

    public void Stop()
    {
        if (_draining)
        {
            _queue.Enqueue(StopRequest);
            return;
        }
        if (!Running)
            return;
        BeginStep();
        try
        {
            StopNow();
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
    }

    /// <summary>
    /// One step: advance the clocks, check the any-state rules, then tick the active states from
    /// the outermost down until one asks for a transition. The state entered by that transition
    /// first ticks on the next call, so one input cannot trigger two transitions.
    /// </summary>
    public void Tick(double dt)
    {
        if (!Running)
            return;
        if (_draining)
            throw new InvalidOperationException($"{Name}: Tick() was called while a transition was being applied");
        if (dt < 0.0 || double.IsNaN(dt))
            throw new ArgumentOutOfRangeException(nameof(dt), dt, "dt must be a number >= 0");
        BeginStep();
        try
        {
            Clock += dt;
            for (int i = 0; i < _path.Count; i++)
                _path[i].TimeInState += dt;
            bool decided = false;
            foreach (TickRule rule in _tickRules)
            {
                if (!rule.When(_context))
                    continue;
                // The first true rule decides; if its target is already active it holds the machine there.
                if (CanTarget(rule.Target))
                    decided = Apply(rule.Push ? NextKind.Push : NextKind.To, rule.Target, null, rule.Cause)
                        == SendResult.Transitioned;
                break;
            }
            for (int i = 0; !decided && i < _path.Count; i++)
            {
                State<TContext> state = _path[i];
                Next next = state.Tick(dt);
                if (next.Kind > NextKind.Pass)
                    decided = Apply(next, state, "tick") == SendResult.Transitioned;   // blocked: the children still tick
            }
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
    }

    /// <summary>
    /// Delivers an event: any-state rules first, then the innermost active state, then its
    /// parents, until one handles it. Sent during a transition, it is queued.
    /// </summary>
    public SendResult Send<TEvent>(in TEvent e) where TEvent : struct => SendAs(in e, EventId<TEvent>.Value);

    /// <summary>Sends the event registered with Trigger(name); an unknown name is Unhandled.</summary>
    public SendResult Fire(string trigger)
    {
        if (trigger != null && _triggers.TryGetValue(trigger, out var send))
            return send(this);
        Metrics.CountUnhandled("trigger:" + trigger);
        return SendResult.Unhandled;
    }

    internal SendResult SendAs<TEvent>(in TEvent e, string cause) where TEvent : struct
    {
        if (_draining)
        {
            _queue.Enqueue(new PendingEvent<TEvent> { Event = e, Cause = cause });
            return SendResult.Queued;
        }
        if (!Running)
            return SendResult.Ignored;
        BeginStep();
        try
        {
            SendResult result = Deliver(in e, cause);
            RunQueue();
            return result;
        }
        finally
        {
            _draining = false;
        }
    }

    /// <summary>True when the state with this id is active (the innermost state or one of its parents).</summary>
    public bool IsIn(string stateId) => stateId != null && _byId.TryGetValue(stateId, out var state) && IsActive(state);

    public bool IsIn<T>() where T : State<TContext> => _byType.TryGetValue(typeof(T), out var state) && IsActive(state);

    /// <summary>The registered instance of T, for tests and debug views.</summary>
    public T Get<T>() where T : State<TContext> => (T)Lookup(typeof(T));

    public void Observe(ITransitionObserver observer)
    {
        if (observer != null && !_observers.Contains(observer))
            _observers.Add(observer);
    }

    public void Unobserve(ITransitionObserver observer) => _observers.Remove(observer);

    public MachineSnapshot Snapshot()
    {
        var stack = new List<string>(_stack.Count);
        foreach (Frame frame in _stack)
            stack.Add(frame.Leaf.Path);
        return new MachineSnapshot(Name, CurrentPath, stack, Leaf?.TimeInState ?? 0.0);
    }

    /// <summary>
    /// A Mermaid flowchart: composite states as subgraphs, any-state rules as dotted edges, and
    /// every transition seen so far with its count. Paste it into a Markdown file or mermaid.live.
    /// </summary>
    public string ToMermaid()
    {
        var text = new StringBuilder("flowchart LR\n");
        foreach (State<TContext> state in _top)
            WriteMermaidNode(text, state, "  ");
        if (_tickRules.Length > 0 || _eventRules.Length > 0)
            text.Append("  any((any))\n");
        foreach (TickRule rule in _tickRules)
            text.Append($"  any -.->|{rule.Cause}| s_{rule.Target.Id}\n");
        foreach (EventRule rule in _eventRules)
            text.Append($"  any -.->|{rule.Spec.Cause}| s_{rule.Target.Id}\n");
        foreach (var edge in Metrics.Edges)
            text.Append($"  s_{edge.Key.From} -->|{edge.Value}| s_{edge.Key.To}\n");
        return text.ToString();
    }

    internal bool TryGetEvent<TEvent>(out TEvent e) where TEvent : struct
    {
        if (_eventType == typeof(TEvent) && _holders.TryGetValue(typeof(TEvent), out object holder))
        {
            e = ((Holder<TEvent>)holder).Value;
            return true;
        }
        e = default;
        return false;
    }

    // --- Steps ------------------------------------------------------------------------------

    private void BeginStep()
    {
        _draining = true;
        _hops = 0;
    }

    private void RunQueue()
    {
        while (_queue.Count > 0)
            _queue.Dequeue().Run(this);
    }

    private void StartNow()
    {
        if (Running)
            return;
        Running = true;
        Clock = 0.0;
        State<TContext> to = DescendInitial(_initial);
        var record = new TransitionRecord(++_seq, 0.0, "", to.Id, TransitionKind.Start, "start", 0);
        _stamp++;
        EnterFrom(null, _initial, in record);
        Finish(in record);
    }

    private void StopNow()
    {
        if (!Running)
            return;
        State<TContext> from = Leaf;
        var record = new TransitionRecord(++_seq, Clock, from.Id, "", TransitionKind.Stop, "stop", Ms(from.TimeInState));
        _stamp++;
        ExitTo(null, in record);
        while (_stack.Count > 0)
        {
            Frame frame = _stack[^1];
            _stack.RemoveAt(_stack.Count - 1);
            ExitSuspended(frame, in record);
        }
        Running = false;
        Finish(in record);
    }

    private SendResult Deliver<TEvent>(in TEvent e, string cause) where TEvent : struct
    {
        if (!Running)
            return SendResult.Ignored;
        if (!_holders.TryGetValue(typeof(TEvent), out object box))
            _holders[typeof(TEvent)] = box = new Holder<TEvent>();
        ((Holder<TEvent>)box).Value = e;
        Type previous = _eventType;
        _eventType = typeof(TEvent);
        try
        {
            foreach (EventRule rule in _eventRules)
            {
                if (rule.Spec is not StateMachineBuilder<TContext>.EventRuleSpec<TEvent> typed
                    || (typed.When != null && !typed.When(_context, e)))
                    continue;
                // The first matching rule decides; if its target is already active the states get the event.
                if (CanTarget(rule.Target))
                    return Apply(typed.Push ? NextKind.Push : NextKind.To, rule.Target, null, typed.Cause);
                break;
            }
            for (int i = _path.Count - 1; i >= 0; i--)
            {
                if (_path[i] is IHandles<TEvent> handler)
                {
                    Next next = handler.Handle(in e);
                    if (next.Kind != NextKind.Pass)
                        return Apply(next, _path[i], cause);
                }
            }
            Metrics.CountUnhandled(cause);
            return SendResult.Unhandled;
        }
        finally
        {
            _eventType = previous;
        }
    }

    private SendResult Apply(Next next, State<TContext> source, string cause) => next.Kind switch
    {
        NextKind.Stay or NextKind.Pass => SendResult.Handled,
        NextKind.Restart => Apply(NextKind.Restart, source, source, cause),
        NextKind.Pop => Apply(NextKind.Pop, null, source, cause),
        _ => Apply(next.Kind, Lookup(next.Target), source, cause),
    };

    private SendResult Apply(NextKind kind, State<TContext> target, State<TContext> source, string cause)
    {
        switch (kind)
        {
            case NextKind.To:
                if (target == Leaf)
                    return SendResult.Handled;                     // To<current>() is an internal transition
                if (!GuardsAllow(target, out string reason))
                    return Block(target.Id, reason);
                return Transition(target, TransitionKind.Change, cause);
            case NextKind.Restart:
                if (!GuardsAllow(target, out reason))
                    return Block(target.Id, reason);
                return Transition(target, TransitionKind.Restart, cause);
            case NextKind.Push:
                if (IsActive(target))
                    return Block(target.Id, "already_active");
                for (State<TContext> s = target; s != null && !IsActive(s); s = s.Parent)
                {
                    if (s.Suspended)
                        return Block(target.Id, "suspended");
                }
                if (!GuardsAllow(target, out reason))
                    return Block(target.Id, reason);
                return PushTo(target, cause);
            case NextKind.Pop:
                if (_stack.Count == 0)
                    return Block("", "empty_stack");
                return PopFrame(cause);
            default:
                return SendResult.Handled;
        }
    }

    private SendResult Transition(State<TContext> target, TransitionKind kind, string cause)
    {
        if (!CountHop(target.Id))
            return SendResult.Blocked;
        State<TContext> from = Leaf;
        State<TContext> lca = kind == TransitionKind.Restart ? target.Parent : Lca(from, target);
        State<TContext> to = DescendInitial(target);
        var record = new TransitionRecord(++_seq, Clock, from.Id, to.Id, kind, cause, Ms(from.TimeInState));
        _stamp++;
        ExitTo(lca, in record);
        EnterFrom(lca, target, in record);
        Finish(in record);
        return SendResult.Transitioned;
    }

    private SendResult PushTo(State<TContext> target, string cause)
    {
        if (!CountHop(target.Id))
            return SendResult.Blocked;
        State<TContext> from = Leaf;
        State<TContext> lca = Lca(from, target);
        State<TContext> to = DescendInitial(target);
        var record = new TransitionRecord(++_seq, Clock, from.Id, to.Id, TransitionKind.Push, cause, Ms(from.TimeInState));
        _stamp++;
        State<TContext> pushedRoot = target;
        while (pushedRoot.Parent != lca)
            pushedRoot = pushedRoot.Parent;
        var frame = new Frame(from, lca, pushedRoot);
        while (Leaf != lca)
        {
            State<TContext> state = Leaf;
            _path.RemoveAt(_path.Count - 1);
            state.Suspended = true;
            state.Suspend();
        }
        if (_stack.Count >= _maxStack)
        {
            Frame oldest = _stack[0];
            _stack.RemoveAt(0);
            Metrics.StackDrops++;
            ExitSuspended(oldest, in record);
        }
        _stack.Add(frame);
        EnterFrom(lca, target, in record);
        Finish(in record);
        return SendResult.Transitioned;
    }

    private SendResult PopFrame(string cause)
    {
        Frame frame = _stack[^1];
        if (!CountHop(frame.Leaf.Id))
            return SendResult.Blocked;
        State<TContext> from = Leaf;
        var record = new TransitionRecord(++_seq, Clock, from.Id, frame.Leaf.Id, TransitionKind.Pop, cause,
            Ms(from.TimeInState));
        _stamp++;
        _stack.RemoveAt(_stack.Count - 1);
        ExitTo(frame.Lca, in record);
        _chain.Clear();
        for (State<TContext> s = frame.Leaf; s != frame.Lca; s = s.Parent)
            _chain.Add(s);
        for (int i = _chain.Count - 1; i >= 0; i--)
        {
            State<TContext> state = _chain[i];
            state.Suspended = false;
            _path.Add(state);
            state.Resume();
        }
        Finish(in record);
        return SendResult.Transitioned;
    }

    private SendResult Block(string to, string reason)
    {
        State<TContext> from = Leaf;
        var record = new TransitionRecord(++_seq, Clock, from?.Id ?? "", to, TransitionKind.Blocked, reason,
            Ms(from?.TimeInState ?? 0.0));
        Finish(in record);
        return SendResult.Blocked;
    }

    private bool CountHop(string to)
    {
        if (++_hops <= _maxChain)
            return true;
        _queue.Clear();
        State<TContext> from = Leaf;
        var record = new TransitionRecord(++_seq, Clock, from?.Id ?? "", to, TransitionKind.LoopAborted, "loop",
            Ms(from?.TimeInState ?? 0.0));
        Finish(in record);
        return false;
    }

    // --- Exit and enter ---------------------------------------------------------------------

    /// <summary>Exits from the innermost active state up to (not including) lca, innermost first.</summary>
    private void ExitTo(State<TContext> lca, in TransitionRecord record)
    {
        while (_path.Count > 0 && Leaf != lca)
        {
            State<TContext> state = Leaf;
            _path.RemoveAt(_path.Count - 1);
            ExitState(state, in record);
        }
    }

    private void ExitState(State<TContext> state, in TransitionRecord record)
    {
        state.Suspended = false;
        state.ExitStamp = _stamp;
        Metrics.AddSeconds(state.Id, state.TimeInState);
        _exited.Add(state.Id);
        state.Exit(in record);
        // Leaving the state a push entered drops that push: the states it suspended exit too,
        // innermost first, so their cleanup runs (death while Hurt is pushed over Attack).
        while (_stack.Count > 0 && _stack[^1].PushedRoot.ExitStamp == _stamp)
        {
            Frame frame = _stack[^1];
            _stack.RemoveAt(_stack.Count - 1);
            ExitSuspended(frame, in record);
        }
    }

    private void ExitSuspended(Frame frame, in TransitionRecord record)
    {
        for (State<TContext> s = frame.Leaf; s != frame.Lca; s = s.Parent)
            ExitState(s, in record);
    }

    /// <summary>Enters from below lca down to target, outermost first, then target's initial children.</summary>
    private void EnterFrom(State<TContext> lca, State<TContext> target, in TransitionRecord record)
    {
        _chain.Clear();
        for (State<TContext> s = target; s != lca; s = s.Parent)
            _chain.Add(s);
        for (int i = _chain.Count - 1; i >= 0; i--)
            EnterState(_chain[i], in record);
        for (State<TContext> s = target.InitialChild; s != null; s = s.InitialChild)
            EnterState(s, in record);
    }

    private void EnterState(State<TContext> state, in TransitionRecord record)
    {
        if (state.Suspended)
            throw new InvalidOperationException($"{Name}: {state.Path} is suspended by a push and cannot be entered");
        state.TimeInState = 0.0;
        _path.Add(state);
        Metrics.CountEntry(state.Id);
        _entered.Add(state.Id);
        state.Enter(in record);
    }

    private void Finish(in TransitionRecord record)
    {
        Log.Add(in record);
        Metrics.Record(in record);
        for (int i = 0; i < _observers.Count; i++)
        {
            ITransitionObserver observer = _observers[i];
            foreach (string id in _exited)
                observer.OnExited(id);
            foreach (string id in _entered)
                observer.OnEntered(id);
            observer.OnTransition(in record);
        }
        _exited.Clear();
        _entered.Clear();
        Transitioned?.Invoke(record);
    }

    // --- Helpers ----------------------------------------------------------------------------

    private bool IsActive(State<TContext> state) => state.Depth < _path.Count && _path[state.Depth] == state;

    private bool CanTarget(State<TContext> state) => !IsActive(state) && !state.Suspended;

    private bool GuardsAllow(State<TContext> state, out string reason)
    {
        foreach (var (allow, why) in state.Guards)
        {
            if (!allow(_context))
            {
                reason = why;
                return false;
            }
        }
        reason = null;
        return true;
    }

    private static State<TContext> DescendInitial(State<TContext> state)
    {
        while (state.InitialChild != null)
            state = state.InitialChild;
        return state;
    }

    /// <summary>The deepest state above both. When target is `from` or one of its parents, target's parent, so target is exited and entered again.</summary>
    private static State<TContext> Lca(State<TContext> from, State<TContext> target)
    {
        for (State<TContext> s = from; s != null; s = s.Parent)
        {
            if (s == target)
                return target.Parent;
        }
        State<TContext> a = from;
        State<TContext> b = target;
        while (a != null && a.Depth > b.Depth)
            a = a.Parent;
        while (b != null && a != null && b.Depth > a.Depth)
            b = b.Parent;
        while (a != b)
        {
            a = a?.Parent;
            b = b?.Parent;
        }
        return a;
    }

    private State<TContext> Lookup(Type type)
    {
        if (type != null && _byType.TryGetValue(type, out var state))
            return state;
        throw new InvalidOperationException(
            $"{Name}: {type?.Name ?? "null"} is not a state of this machine; register it with Add<{type?.Name}>()");
    }

    private double LiveSeconds(string id) =>
        _byId.TryGetValue(id, out var state) && (state.Suspended || IsActive(state)) ? state.TimeInState : 0.0;

    private static int Ms(double seconds) => (int)Math.Round(seconds * 1000.0, MidpointRounding.AwayFromZero);

    private void WriteMermaidNode(StringBuilder text, State<TContext> state, string indent)
    {
        if (state.Children.Count == 0)
        {
            text.Append($"{indent}s_{state.Id}[\"{state.Id}\"]\n");
            return;
        }
        text.Append($"{indent}subgraph s_{state.Id} [\"{state.Id}\"]\n");
        foreach (State<TContext> child in state.Children)
            WriteMermaidNode(text, child, indent + "  ");
        text.Append($"{indent}end\n");
    }

    // --- Construction -----------------------------------------------------------------------

    private void AddLevel(StateMachineBuilder<TContext>.Level level, State<TContext> parent,
        List<State<TContext>> into, List<string> errors)
    {
        foreach (var entry in level.Entries)
        {
            State<TContext> state;
            try
            {
                state = entry.Factory();
            }
            catch (Exception error)
            {
                errors.Add($"the factory of {entry.Type.Name} threw {error.GetType().Name}: {error.Message}");
                continue;
            }
            if (state == null || state.GetType() != entry.Type)
            {
                errors.Add($"the factory of {entry.Type.Name} returned {state?.GetType().Name ?? "null"}");
                continue;
            }
            if (!_byType.TryAdd(entry.Type, state))
            {
                errors.Add($"{entry.Type.Name} is added twice");
                continue;
            }
            string id = state.Id;
            if (!CheckText(id, $"the id of {entry.Type.Name}", errors))
                continue;
            if (id.IndexOfAny(new[] { '/', '>', ' ' }) >= 0)
            {
                errors.Add($"the id \"{id}\" of {entry.Type.Name} contains '/', '>' or a space");
                continue;
            }
            if (!_byId.TryAdd(id, state))
            {
                errors.Add($"the id \"{id}\" is used by {_byId[id].GetType().Name} and {entry.Type.Name}");
                continue;
            }
            try
            {
                state.Bind(this, _context, parent);
            }
            catch (InvalidOperationException error)
            {
                errors.Add(error.Message);
                continue;
            }
            into.Add(state);
            if (entry.Children != null)
            {
                AddLevel(entry.Children, state, state.Children, errors);
                if (state.Children.Count == 0)
                    errors.Add($"{entry.Type.Name} was given a children block but no child states");
                else
                    state.InitialChild = ResolveInitial(entry.Children, state, state.Children, errors);
            }
        }
    }

    private State<TContext> ResolveInitial(StateMachineBuilder<TContext>.Level level, State<TContext> owner,
        List<State<TContext>> states, List<string> errors)
    {
        string where = owner == null ? "the top level" : owner.GetType().Name;
        if (states.Count == 0)
            return null;
        if (level.InitialType == null)
        {
            errors.Add($"{where} has no Initial<T>()");
            return null;
        }
        foreach (State<TContext> state in states)
        {
            if (state.GetType() == level.InitialType)
                return state;
        }
        errors.Add($"Initial<{level.InitialType.Name}>() of {where} is not one of its states");
        return null;
    }

    private State<TContext> Known(Type type, string what, List<string> errors)
    {
        if (_byType.TryGetValue(type, out var state))
            return state;
        errors.Add($"{what}: {type.Name} is not added to this machine");
        return null;
    }

    private static bool CheckText(string text, string what, List<string> errors)
    {
        if (!string.IsNullOrWhiteSpace(text))
            return true;
        errors.Add($"{what} is empty");
        return false;
    }
}
