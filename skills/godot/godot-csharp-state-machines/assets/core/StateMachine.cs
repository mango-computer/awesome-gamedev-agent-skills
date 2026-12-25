// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Runtime.ExceptionServices;
using System.Text;

namespace Fsm;

/// <summary>
/// A hierarchical state machine that manages states it does not know: each state is injected with
/// Add(id, state) and brings its own entries (from which states, on what condition or event).
/// States can be added and removed between steps, also while it runs. Driven by Tick(dt) and
/// typed events; guards, entry priorities and a pushdown stack follow statechart rules. Every step
/// runs to completion: whatever is sent, started or stopped while a transition is being applied
/// (from a hook or a listener) is queued and runs when that step finishes. An exception from a
/// state or a listener does not cut a step short: the step finishes, so the machine stays whole,
/// and then the first exception is thrown again to the caller.
/// </summary>
public sealed class StateMachine<TContext> : IStateMachine where TContext : class
{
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
    private static readonly char[] Forbidden = { '/', '>', ' ' };
    private const int QueuedPerHop = 8;                 // a step runs at most maxChain × 8 queued requests

    private readonly TContext _context;
    private readonly Dictionary<string, State<TContext>> _byId = new();
    private readonly List<State<TContext>> _top = new();
    private readonly HashSet<State<TContext>> _initialSet = new();   // composites whose initial was chosen
    private readonly Dictionary<string, Func<StateMachine<TContext>, SendResult>> _triggers = new();
    // The composer's guards, by id: they outlive Remove() and Add(), and may name a state not added yet.
    private readonly Dictionary<string, List<(Func<TContext, bool> Allow, string Reason)>> _guards = new();
    // The composer's event handlers, by state id and event type, kept the same way.
    private readonly Dictionary<(string Id, Type Event), (string EventId, List<Delegate> List)> _handlers = new();
    private readonly int _maxChain;
    private readonly int _maxStack;

    private readonly List<State<TContext>> _path = new();   // index = depth; last = innermost active
    private readonly List<Frame> _stack = new();
    private readonly List<State<TContext>> _chain = new();
    private readonly List<string> _exited = new();
    private readonly List<string> _entered = new();
    private readonly Queue<Pending> _queue = new();
    private readonly List<ITransitionObserver> _observers = new();
    private ITransitionObserver[] _listening = Array.Empty<ITransitionObserver>();   // a copy Finish() walks
    private readonly Dictionary<Type, object> _holders = new();

    private State<TContext> _initial;
    private bool _initialChosen;
    private EntryRule<TContext>[] _tickRules = Array.Empty<EntryRule<TContext>>();
    private EntryRule<TContext>[] _eventRules = Array.Empty<EntryRule<TContext>>();
    private long _order;
    private bool _draining;
    private int _hops;
    private int _stamp;
    private long _seq;
    private Type _eventType;
    private State<TContext> _reentered;                // the active state a To() or Restart() enters again
    private ExceptionDispatchInfo _fault;              // the first exception of this step

    /// <summary>
    /// An empty machine over `context`. Add the states, then Start(), or let
    /// StateMachineNode.Run() start it.
    /// </summary>
    public StateMachine(string name, TContext context, int maxChain = 16, int maxStack = 4, int logSize = 64)
    {
        if (string.IsNullOrWhiteSpace(name))
            throw new ArgumentException("a machine needs a name: it appears in logs, signals and telemetry", nameof(name));
        if (maxChain < 1 || maxStack < 1 || logSize < 1)
            throw new ArgumentOutOfRangeException(nameof(maxChain), $"limits ({maxChain}, {maxStack}, {logSize}) must be at least 1");
        Name = name;
        _context = context ?? throw new ArgumentNullException(nameof(context));
        _maxChain = maxChain;
        _maxStack = maxStack;
        Log = new TransitionLog(logSize);
        Metrics = new StateMetrics(LiveSeconds);
    }

    public string Name { get; }

    public bool Running { get; private set; }

    /// <summary>
    /// Refuse an exit from Tick() or Handle() that the graph does not declare: the source (or a
    /// parent of it) lists the target in Exits(), or the target has an entry from an active state.
    /// The refusal is a TransitionBlocked with reason "undeclared". On by default; turn it off only
    /// while moving states that do not list their Exits() yet.
    /// </summary>
    public bool Strict { get; init; } = true;

    public string Current => Leaf?.Id ?? "";

    public string CurrentPath => Leaf?.Path ?? "";

    public int StackDepth => _stack.Count;

    public double Clock { get; private set; }

    public TransitionLog Log { get; }

    public StateMetrics Metrics { get; }

    /// <summary>The ids of the states the machine has now.</summary>
    public IReadOnlyCollection<string> States => _byId.Keys;

    public event Action<TransitionRecord> Transitioned;

    private State<TContext> Leaf => _path.Count > 0 ? _path[^1] : null;

    // --- Composition ----------------------------------------------------------------------------

    /// <summary>
    /// Injects a state under `id`, at the top level or inside `parent`. The first state of a level
    /// is its initial one unless another is added with `initial: true`. The state's Entries() are
    /// read now. Before Start() the references between states are checked by Start(); while running
    /// they are checked here. Throws <see cref="FsmConfigException"/> and changes nothing on error.
    /// </summary>
    public void Add(string id, State<TContext> state, string parent = null, bool initial = false)
    {
        Between($"Add(\"{id}\")");
        var errors = new List<string>();
        CheckId(id, errors);
        if (state == null)
            errors.Add($"Add(\"{id}\"): the state is null");
        if (id != null && _byId.TryGetValue(id, out var taken))
            errors.Add($"the id \"{id}\" is already used by {taken.GetType().Name}");
        State<TContext> owner = null;
        if (parent != null && !_byId.TryGetValue(parent, out owner))
            errors.Add($"Add(\"{id}\"): the parent \"{parent}\" is not in this machine");
        if (owner != null && owner.Children.Count == 0 && (IsActive(owner) || owner.Suspended))
            errors.Add($"Add(\"{id}\"): \"{parent}\" is running as a plain state; give it children while it is not active");
        if (initial && (owner == null ? _initialChosen : _initialSet.Contains(owner)))
            errors.Add($"Add(\"{id}\"): {(owner == null ? "the top level" : $"\"{parent}\"")} already has an initial state, \"{(owner == null ? _initial : owner.InitialChild)?.Id}\"");
        var entries = new StateEntries<TContext>();
        if (state != null)
        {
            try
            {
                state.DeclareEntries(entries);
            }
            catch (Exception error)
            {
                errors.Add($"Entries() of \"{id}\" threw {error.GetType().Name}: {error.Message}");
            }
            foreach (string problem in entries.Problems)
                errors.Add($"\"{id}\": {problem}");
            foreach (var rule in entries.Rules)
            {
                if (!rule.HasTrigger)
                    errors.Add($"\"{id}\": an entry needs When() or On<T>()");
                if (Running && rule.Sources != null)
                {
                    foreach (string source in rule.Sources)
                    {
                        if (source != id && (source == null || !_byId.ContainsKey(source)))
                            errors.Add($"\"{id}\" enters from \"{source}\", which is not in this machine");
                    }
                }
            }
            if (Running)
            {
                foreach (string exit in entries.ExitIds)
                {
                    if (exit != id && !_byId.ContainsKey(exit))
                        errors.Add($"\"{id}\" exits to \"{exit}\", which is not in this machine");
                }
            }
        }
        if (errors.Count > 0)
            throw new FsmConfigException(Name, errors);
        try
        {
            state.Bind(this, _context, id, owner);
        }
        catch (InvalidOperationException error)
        {
            throw new FsmConfigException(Name, new[] { error.Message });
        }

        _byId[id] = state;
        if (owner == null)
        {
            _top.Add(state);
            if (initial || _initial == null)
                _initial = state;
            _initialChosen |= initial;
        }
        else
        {
            owner.Children.Add(state);
            if (initial || owner.InitialChild == null)
                owner.InitialChild = state;
            if (initial)
                _initialSet.Add(owner);
        }
        foreach (var rule in entries.Rules)
        {
            rule.Target = state;
            rule.Order = ++_order;
            state.Rules.Add(rule);
        }
        state.Guards.AddRange(entries.Guards);
        state.ExitIds.AddRange(entries.ExitIds);
        Metrics.Register(id);
        RebuildRules();
    }

    /// <summary>
    /// Takes a state and everything inside it out of the machine. While it is active the machine
    /// leaves it for its parent's initial state (cause "removed"); suspended under a push, its
    /// frame is exited. Refused when it is an initial state or another state enters from it.
    /// Returns false when no state has this id. The removed instances can be added again.
    /// </summary>
    public bool Remove(string id)
    {
        Between($"Remove(\"{id}\")");
        if (id == null || !_byId.TryGetValue(id, out var state))
            return false;
        var errors = new List<string>();
        if (state == _initial)
            errors.Add($"Remove(\"{id}\"): it is the initial state of the machine");
        else if (state.Parent != null && state.Parent.InitialChild == state)
            errors.Add($"Remove(\"{id}\"): it is the initial state of \"{state.Parent.Id}\"");
        foreach (var other in _byId.Values)
        {
            if (IsUnder(other, state))
                continue;
            foreach (var rule in other.Rules)
            {
                if (rule.Sources == null)
                    continue;
                foreach (string source in rule.Sources)
                {
                    if (_byId.TryGetValue(source, out var from) && IsUnder(from, state))
                        errors.Add($"Remove(\"{id}\"): \"{other.Id}\" enters from \"{source}\"");
                }
            }
            foreach (string exit in other.ExitIds)
            {
                if (_byId.TryGetValue(exit, out var to) && IsUnder(to, state))
                    errors.Add($"Remove(\"{id}\"): \"{other.Id}\" exits to \"{exit}\"");
            }
        }
        if (errors.Count > 0)
            throw new FsmConfigException(Name, errors);

        if (!Running)
        {
            Detach(state);
            return true;
        }
        BeginStep();
        try
        {
            LeaveRemoved(state);
            Detach(state);                               // before the queue: nothing it runs can enter it again
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
        RethrowFault();
        return true;
    }

    /// <summary>Remove(): takes the state and its children out of the composition.</summary>
    private void Detach(State<TContext> state)
    {
        var gone = new List<State<TContext>>();
        Collect(state, gone);
        foreach (var s in gone)
        {
            _byId.Remove(s.Id);
            _initialSet.Remove(s);
        }
        if (state.Parent == null)
            _top.Remove(state);
        else
            state.Parent.Children.Remove(state);
        foreach (var s in gone)
            s.Unbind();
        RebuildRules();
    }

    public bool Has(string id) => id != null && _byId.ContainsKey(id);

    /// <summary>The state added under `id`, for tests and debug views.</summary>
    public T Get<T>(string id) where T : State<TContext>
    {
        if (id != null && _byId.TryGetValue(id, out var state))
            return (T)state;
        throw new KeyNotFoundException($"{Name}: no state has the id \"{id}\"");
    }

    /// <summary>
    /// A guard set by the composer (a level, a mode) on top of the state's own guards. It is kept by
    /// id, so it outlives Remove() and Add() of the state, and it may be set before the state exists
    /// (an ability not unlocked yet). Describe() lists guards whose id the machine does not have.
    /// </summary>
    public void Guard(string id, Func<TContext, bool> allow, string reason)
    {
        Between($"Guard(\"{id}\")");
        var errors = new List<string>();
        if (string.IsNullOrWhiteSpace(id))
            errors.Add("Guard(): the state id is empty");
        if (allow == null)
            errors.Add($"Guard(\"{id}\"): the condition is null");
        if (string.IsNullOrWhiteSpace(reason))
            errors.Add($"Guard(\"{id}\"): the reason is empty");
        if (errors.Count > 0)
            throw new FsmConfigException(Name, errors);
        if (!_guards.TryGetValue(id, out var guards))
            _guards[id] = guards = new List<(Func<TContext, bool>, string)>();
        guards.Add((allow, reason));
    }

    /// <summary>
    /// An event handler the composer attaches to a state: when TEvent bubbles to that state and the
    /// state's own Handle() passes (or it has none), `handler` runs; true means handled (no
    /// transition), false lets the parent try. A new world trigger (a checkpoint, a pickup) is then
    /// one line in the composition and no edit to the state. Kept by id like Guard(): it outlives
    /// Remove() and Add(), may name a state not added yet, and Describe() lists it.
    /// </summary>
    public void Handle<TEvent>(string id, Func<TContext, TEvent, bool> handler) where TEvent : struct
    {
        Between($"Handle(\"{id}\")");
        var errors = new List<string>();
        if (string.IsNullOrWhiteSpace(id))
            errors.Add("Handle(): the state id is empty");
        if (handler == null)
            errors.Add($"Handle(\"{id}\"): the handler is null");
        if (errors.Count > 0)
            throw new FsmConfigException(Name, errors);
        var key = (id, typeof(TEvent));
        if (!_handlers.TryGetValue(key, out var entry))
            _handlers[key] = entry = (EventId<TEvent>.Value, new List<Delegate>());
        entry.List.Add(handler);
    }

    /// <summary>Lets Fire(name) send `value`: for editor signal connections, buttons and data.</summary>
    public void Trigger<TEvent>(string name, TEvent value = default) where TEvent : struct
    {
        if (string.IsNullOrWhiteSpace(name))
            throw new FsmConfigException(Name, new[] { "a trigger needs a name" });
        if (!_triggers.TryAdd(name, machine => machine.SendAs(in value, name)))
            throw new FsmConfigException(Name, new[] { $"Trigger \"{name}\" is declared twice" });
    }

    // --- Running ------------------------------------------------------------------------------

    /// <summary>Checks every reference between the states, then enters the initial chain.</summary>
    public void Start()
    {
        if (_draining)
        {
            _queue.Enqueue(StartRequest);
            return;
        }
        if (Running)
            return;
        Validate();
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
        RethrowFault();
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
        RethrowFault();
    }

    /// <summary>
    /// One step: advance the clocks, check the entries (highest priority first), then tick the
    /// active states from the outermost down until one asks for a transition. The state entered
    /// by that transition first ticks on the next call, so one input cannot trigger two transitions.
    /// </summary>
    public void Tick(double dt)
    {
        if (!Running)
            return;
        if (_draining)
            throw new InvalidOperationException($"{Name}: Tick() was called while a transition was being applied");
        if (dt < 0.0 || !double.IsFinite(dt))
            throw new ArgumentOutOfRangeException(nameof(dt), dt, "dt must be a finite number >= 0");
        BeginStep();
        try
        {
            Clock += dt;
            for (int i = 0; i < _path.Count; i++)
                _path[i].TimeInState += dt;
            try
            {
                Decide(dt);
            }
            catch (Exception error)
            {
                Fault(error);
            }
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
        RethrowFault();
    }

    private void Decide(double dt)
    {
        bool decided = false;
        foreach (EntryRule<TContext> rule in _tickRules)
        {
            if (!SourceActive(rule) || !rule.When(_context))
                continue;
            // The first true entry decides; if its state is already active it holds the machine there.
            // A refused one (a guard, an undeclared exit) is reported and the next true entry gets its
            // turn: stopping froze the rest of the step (a refused dash kept a player running exhausted).
            if (!CanTarget(rule.Target))
                break;
            SendResult result = Apply(rule.Push ? NextKind.Push : NextKind.To, rule.Target, null, rule.Cause ?? "entry");
            decided = result == SendResult.Transitioned;
            if (result != SendResult.Blocked)
                break;
        }
        for (int i = 0; !decided && i < _path.Count; i++)
        {
            State<TContext> state = _path[i];
            Next next = state.Tick(dt);
            if (next.Kind > NextKind.Pass)
                decided = Apply(next, state, "tick") == SendResult.Transitioned;   // blocked: the children still tick
        }
    }

    /// <summary>
    /// Delivers an event: entries on this event first, then the innermost active state, then its
    /// parents, until one handles it. Sent during a transition, it is queued.
    /// </summary>
    public SendResult Send<TEvent>(in TEvent e) where TEvent : struct => SendAs(in e, EventId<TEvent>.Value);

    /// <summary>
    /// Told about every event that reaches the machine from outside a step (Send() or Fire() between
    /// steps, or from a listener after one) once it was delivered: the event, the trigger name if it
    /// came by Fire() (null for Send()) and the result. A recorder writes them down to replay a
    /// session. Events sent during a step (by a state or a handler) are not reported: a replay
    /// makes them again. Null costs nothing; set, each reported event is boxed once.
    /// </summary>
    public Action<object, string, SendResult> Received { get; set; }

    /// <summary>True when Trigger(name) registered an event under this name.</summary>
    public bool HasTrigger(string name) => name != null && _triggers.ContainsKey(name);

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
        SendResult result = SendResult.Unhandled;
        try
        {
            try
            {
                result = Deliver(in e, cause);
            }
            catch (Exception error)
            {
                Fault(error);
            }
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
        if (Received is { } received)
        {
            try
            {
                received(e, cause == EventId<TEvent>.Value ? null : cause, result);   // before a fault rethrows: a crash dump has it
            }
            catch (Exception error)
            {
                Fault(error);
            }
        }
        RethrowFault();
        return result;
    }

    /// <summary>True when the state with this id is active (the innermost state or one of its parents).</summary>
    public bool IsIn(string stateId) => stateId != null && _byId.TryGetValue(stateId, out var state) && IsActive(state);

    public void Observe(ITransitionObserver observer)
    {
        if (observer == null || _observers.Contains(observer))
            return;
        _observers.Add(observer);
        _listening = _observers.ToArray();
    }

    public void Unobserve(ITransitionObserver observer)
    {
        if (_observers.Remove(observer))
            _listening = _observers.ToArray();
    }

    /// <summary>
    /// The composition as data: states, entries in evaluation order, exits and guards, with the
    /// checks a composition test asserts (ambiguous ties, unreachable states, guards for unknown ids).
    /// </summary>
    public MachineDescription Describe()
    {
        List<State<TContext>> states = Composition();
        var paths = states.ConvertAll(state => state.Path);
        var tick = new List<EntryInfo>();
        foreach (EntryRule<TContext> rule in _tickRules)
            tick.Add(Info(rule));
        var events = new List<EntryInfo>();
        foreach (EntryRule<TContext> rule in _eventRules)
            events.Add(Info(rule));
        var exits = new List<ExitInfo>();
        var guards = new Dictionary<string, IReadOnlyList<string>>();
        foreach (State<TContext> state in states)
        {
            foreach (string exit in state.ExitIds)
                exits.Add(new ExitInfo(state.Id, exit));
            if (state.Guards.Count > 0)
                guards[state.Id] = state.Guards.ConvertAll(guard => guard.Reason);
        }
        var unknown = new List<string>();
        foreach (var (id, composer) in _guards)
        {
            var reasons = guards.TryGetValue(id, out var own) ? new List<string>(own) : new List<string>();
            reasons.AddRange(composer.ConvertAll(guard => guard.Reason));
            guards[id] = reasons;
            if (!_byId.ContainsKey(id))
                unknown.Add(id);
        }
        var handlers = new Dictionary<string, IReadOnlyList<string>>();
        foreach (var ((id, _), (eventId, _)) in _handlers)
        {
            if (!handlers.TryGetValue(id, out var taken))
                handlers[id] = taken = new List<string>();
            ((List<string>)taken).Add(eventId);
            if (!_byId.ContainsKey(id) && !unknown.Contains(id))
                unknown.Add(id);
        }
        var ties = new List<EntryTie>();
        AddTies(_tickRules, ties);
        AddTies(_eventRules, ties);
        HashSet<State<TContext>> reached = Reachable();
        var unreachable = new List<string>();
        foreach (State<TContext> state in states)
        {
            if (!reached.Contains(state))
                unreachable.Add(state.Id);
        }
        return new MachineDescription(paths, tick, events, exits, guards, handlers, ties, unreachable, unknown);
    }

    /// <summary>
    /// Where the machine is, with what a save needs to come back: the active path, the suspended
    /// frames, each state's TimeInState and the fields of its IPersistentState states.
    /// </summary>
    public MachineSnapshot Snapshot()
    {
        var stack = new List<string>(_stack.Count);
        var roots = new List<string>(_stack.Count);
        var times = new Dictionary<string, double>();
        var data = new Dictionary<string, IReadOnlyDictionary<string, string>>();
        foreach (Frame frame in _stack)
        {
            stack.Add(frame.Leaf.Path);
            roots.Add(frame.PushedRoot.Id);
            for (State<TContext> s = frame.Leaf; s != frame.Lca; s = s.Parent)
                Keep(s, times, data);
        }
        foreach (State<TContext> state in _path)
            Keep(state, times, data);
        return new MachineSnapshot(Name, CurrentPath, stack, Leaf?.TimeInState ?? 0.0)
        {
            Clock = Clock,
            PushedRoots = roots,
            Times = times,
            Data = data,
        };
    }

    private static void Keep(State<TContext> state, Dictionary<string, double> times,
        Dictionary<string, IReadOnlyDictionary<string, string>> data)
    {
        times[state.Id] = state.TimeInState;
        if (state is not IPersistentState persistent)
            return;
        var values = new StateData();
        persistent.Save(values);
        data[state.Id] = values.Values;
    }

    /// <summary>
    /// Starts at a snapshot instead of the initial chain: the same active path and suspended
    /// frames, each state's TimeInState and clock, and Load() on IPersistentState states. Enter()
    /// is not called, because it would spend again (stamina for a dash, a press for a combo):
    /// restore the model first, then the machine. Observers hear the active states entered and a
    /// Start record with cause "restore". Throws when the machine runs or the snapshot names a
    /// path this composition lacks; nothing changes then.
    /// </summary>
    public void Start(MachineSnapshot snapshot)
    {
        ArgumentNullException.ThrowIfNull(snapshot);
        if (Running || _draining)
            throw new InvalidOperationException($"machine '{Name}': stop it before starting from a snapshot");
        Validate();
        State<TContext> leaf = AtPath(snapshot.Path, "path");
        if (snapshot.PushedRoots.Count != snapshot.Stack.Count)
            throw new ArgumentException($"machine '{Name}': the snapshot has {snapshot.Stack.Count} frames and {snapshot.PushedRoots.Count} pushed roots");
        var frames = new List<Frame>(snapshot.Stack.Count);
        for (int i = 0; i < snapshot.Stack.Count; i++)
        {
            State<TContext> suspended = AtPath(snapshot.Stack[i], "frame");
            if (!_byId.TryGetValue(snapshot.PushedRoots[i] ?? "", out State<TContext> root)
                || (root.Parent != null && !IsAncestorOrSelf(root.Parent, suspended)))
                throw new ArgumentException($"machine '{Name}': no push from {snapshot.Stack[i]} into '{snapshot.PushedRoots[i]}' in this composition");
            frames.Add(new Frame(suspended, root.Parent, root));
        }
        BeginStep();
        try
        {
            Running = true;
            Clock = snapshot.Clock;
            _stack.Clear();
            _stack.AddRange(frames);
            foreach (Frame frame in frames)
            {
                for (State<TContext> s = frame.Leaf; s != frame.Lca; s = s.Parent)
                {
                    s.Suspended = true;
                    Restore(s, snapshot);
                }
            }
            _path.Clear();
            _chain.Clear();
            for (State<TContext> s = leaf; s != null; s = s.Parent)
                _chain.Add(s);
            for (int i = _chain.Count - 1; i >= 0; i--)
            {
                State<TContext> state = _chain[i];
                _path.Add(state);
                _entered.Add(state.Id);
                Restore(state, snapshot);
            }
            if (!snapshot.Times.ContainsKey(leaf.Id))
                leaf.TimeInState = snapshot.TimeInState;    // a snapshot from before Times existed
            var record = new TransitionRecord(++_seq, Clock, "", leaf.Id, TransitionKind.Start, "restore", 0);
            _stamp++;
            Finish(in record);
            RunQueue();
        }
        finally
        {
            _draining = false;
        }
        RethrowFault();
    }

    private State<TContext> AtPath(string path, string what)
    {
        string id = path?[(path.LastIndexOf('/') + 1)..];
        if (id == null || !_byId.TryGetValue(id, out State<TContext> state) || state.Path != path)
            throw new ArgumentException($"machine '{Name}': the snapshot's {what} '{path}' is not a state of this composition");
        return state;
    }

    private static bool IsAncestorOrSelf(State<TContext> ancestor, State<TContext> state)
    {
        for (State<TContext> s = state; s != null; s = s.Parent)
        {
            if (s == ancestor)
                return true;
        }
        return false;
    }

    private void Restore(State<TContext> state, MachineSnapshot snapshot)
    {
        state.TimeInState = snapshot.Times.TryGetValue(state.Id, out double time) ? time : 0.0;
        if (state is not IPersistentState persistent)
            return;
        try
        {
            persistent.Load(new StateData(snapshot.Data.TryGetValue(state.Id, out var values)
                ? values : new Dictionary<string, string>()));
        }
        catch (Exception error)
        {
            Fault(error);
        }
    }

    /// <summary>
    /// A Mermaid flowchart: composite states as subgraphs, entries as dotted edges from their
    /// sources (or from "any"), and every transition seen so far with its count.
    /// </summary>
    public string ToMermaid()
    {
        var text = new StringBuilder("flowchart LR\n");
        foreach (State<TContext> state in _top)
            WriteMermaidNode(text, state, "  ");
        bool any = false;
        foreach (var rule in AllRules())
            any |= rule.Sources == null;
        if (any)
            text.Append("  any((any))\n");
        foreach (var rule in AllRules())
        {
            string label = rule.Label.Length > 0 ? $"|{rule.Label}|" : "";
            if (rule.Sources == null)
                text.Append($"  any -.->{label} s_{rule.Target.Id}\n");
            else
                foreach (string source in rule.Sources)
                    text.Append($"  s_{source} -.->{label} s_{rule.Target.Id}\n");
        }
        foreach (State<TContext> state in Composition())
        {
            foreach (string exit in state.ExitIds)
                text.Append($"  s_{state.Id} --> s_{exit}\n");
        }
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
        _fault = null;
        _reentered = null;
        _queue.Clear();                                  // only an internal error could have left something
        _exited.Clear();
        _entered.Clear();
    }

    private void RunQueue()
    {
        int left = _maxChain * QueuedPerHop;
        while (_queue.Count > 0)
        {
            if (left-- == 0)
            {
                // A listener that answers every record with another send (a retry on Blocked) never ends.
                _queue.Clear();
                AbortLoop("");
                _queue.Clear();
                return;
            }
            Pending next = _queue.Dequeue();
            try
            {
                next.Run(this);
            }
            catch (Exception error)
            {
                Fault(error);
            }
        }
    }

    /// <summary>Keeps the first exception of the step; the step goes on so the machine stays whole.</summary>
    private void Fault(Exception error) => _fault ??= ExceptionDispatchInfo.Capture(error);

    /// <summary>After the step: the first exception a state or a listener threw, with its stack.</summary>
    private void RethrowFault()
    {
        ExceptionDispatchInfo fault = _fault;
        _fault = null;
        fault?.Throw();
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
        var record = new TransitionRecord(++_seq, Clock, from?.Id ?? "", "", TransitionKind.Stop, "stop",
            Ms(from?.TimeInState ?? 0.0));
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
            foreach (EntryRule<TContext> rule in _eventRules)
            {
                if (rule.EventType != typeof(TEvent) || !SourceActive(rule)
                    || (rule.EventWhen is Func<TContext, TEvent, bool> when && !when(_context, e)))
                    continue;
                // The first matching entry decides; if its state is already active the states get the event.
                if (CanTarget(rule.Target))
                    return Apply(rule.Push ? NextKind.Push : NextKind.To, rule.Target, null, rule.Cause ?? cause);
                break;
            }
            for (int i = _path.Count - 1; i >= 0; i--)
            {
                State<TContext> state = _path[i];
                if (state is IHandles<TEvent> handler)
                {
                    Next next = handler.Handle(in e);
                    if (next.Kind != NextKind.Pass)
                        return Apply(next, state, cause);
                }
                if (_handlers.Count > 0 && _handlers.TryGetValue((state.Id, typeof(TEvent)), out var composed))
                {
                    foreach (Delegate taker in composed.List)
                    {
                        if (((Func<TContext, TEvent, bool>)taker)(_context, e))
                            return SendResult.Handled;
                    }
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

    private SendResult Apply(Next next, State<TContext> source, string cause)
    {
        cause = next.Cause ?? cause;
        switch (next.Kind)
        {
            case NextKind.Stay or NextKind.Pass:
                return SendResult.Handled;
            case NextKind.Restart:
                return Apply(NextKind.Restart, source, source, cause);
            case NextKind.Pop:
                return Apply(NextKind.Pop, null, source, cause);
            case NextKind.Done:
                State<TContext> initial = source.Parent?.InitialChild ?? _initial;
                if (initial == Leaf)
                    return Block(initial.Id, "done_in_initial");   // finished where Done leads: a no-op that hid bugs
                return Apply(NextKind.To, initial, source, cause);
            default:
                if (next.Target == null || !_byId.TryGetValue(next.Target, out var target))
                    return Block(next.Target ?? "", "missing");
                if (Strict && !Declared(source, target))
                    return Block(target.Id, "undeclared");
                return Apply(next.Kind, target, source, cause);
        }
    }

    private SendResult Apply(NextKind kind, State<TContext> target, State<TContext> source, string cause)
    {
        switch (kind)
        {
            case NextKind.To:
                if (target == Leaf)
                    return SendResult.Handled;                     // To(current) is an internal transition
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
        var record = new TransitionRecord(++_seq, Clock, from?.Id ?? "", to.Id, kind, cause, Ms(from?.TimeInState ?? 0.0));
        _stamp++;
        // Entering the active state again (Restart, To a parent) keeps a push it is the root of.
        _reentered = IsActive(target) ? target : null;
        ExitTo(lca, in record);
        _reentered = null;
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
            try
            {
                state.Suspend();
            }
            catch (Exception error)
            {
                Fault(error);
            }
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
            try
            {
                state.Resume();
            }
            catch (Exception error)
            {
                Fault(error);
            }
        }
        Finish(in record);
        return SendResult.Transitioned;
    }

    /// <summary>Remove(): leave the state if it is active, and exit every stacked frame it is suspended in.</summary>
    private void LeaveRemoved(State<TContext> state)
    {
        // A push that entered the removed part from outside it ends with a Pop: what it suspended
        // resumes (a cutscene injected with Push() and removed gives the player back as it was).
        while (IsActive(state) && _stack.Count > 0 && IsUnder(_stack[^1].PushedRoot, state)
               && !IsUnder(_stack[^1].Leaf, state))
        {
            if (PopFrame("removed") != SendResult.Transitioned)
                break;
        }
        if (IsActive(state))
            Transition(state.Parent?.InitialChild ?? _initial, TransitionKind.Change, "removed");
        // Exiting one frame can drop others (their pushed root exits too), so the index is re-clamped.
        for (int i = _stack.Count - 1; i >= 0; i = Math.Min(i, _stack.Count) - 1)
        {
            Frame frame = _stack[i];
            if (!IsUnder(frame.Leaf, state))
                continue;
            _stack.RemoveAt(i);
            var record = new TransitionRecord(++_seq, Clock, state.Id, Leaf?.Id ?? "", TransitionKind.Removed,
                "removed", Ms(state.TimeInState));
            _stamp++;
            ExitSuspended(frame, in record);
            Finish(in record);
        }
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
        AbortLoop(to);
        return false;
    }

    private void AbortLoop(string to)
    {
        State<TContext> from = Leaf;
        var record = new TransitionRecord(++_seq, Clock, from?.Id ?? "", to, TransitionKind.LoopAborted, "loop",
            Ms(from?.TimeInState ?? 0.0));
        Finish(in record);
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
        try
        {
            state.Exit(in record);
        }
        catch (Exception error)
        {
            Fault(error);
        }
        // Leaving the state a push entered drops that push: the states it suspended exit too,
        // innermost first, so their cleanup runs (death while Hurt is pushed over Attack). Any
        // frame can be the one, not only the top (a removed state with pushes above and below).
        for (int i = _stack.Count - 1; i >= 0; i = Math.Min(i, _stack.Count) - 1)
        {
            Frame frame = _stack[i];
            if (frame.PushedRoot.ExitStamp != _stamp || frame.PushedRoot == _reentered)
                continue;
            _stack.RemoveAt(i);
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
        try
        {
            state.Enter(in record);
        }
        catch (Exception error)
        {
            Fault(error);
        }
    }

    private void Finish(in TransitionRecord record)
    {
        Log.Add(in record);
        Metrics.Record(in record);
        ITransitionObserver[] observers = _listening;   // one that leaves now still hears this record
        for (int i = 0; i < observers.Length; i++)
        {
            ITransitionObserver observer = observers[i];
            try
            {
                foreach (string id in _exited)
                    observer.OnExited(id);
                foreach (string id in _entered)
                    observer.OnEntered(id);
                observer.OnTransition(in record);
            }
            catch (Exception error)
            {
                Fault(error);
            }
        }
        _exited.Clear();
        _entered.Clear();
        try
        {
            Transitioned?.Invoke(record);
        }
        catch (Exception error)
        {
            Fault(error);
        }
    }

    // --- Helpers ----------------------------------------------------------------------------

    private void Between(string what)
    {
        if (_draining)
            throw new InvalidOperationException($"{Name}: {what} while a transition was being applied; change the states between steps");
    }

    private bool IsActive(State<TContext> state) => state.Depth < _path.Count && _path[state.Depth] == state;

    private bool CanTarget(State<TContext> state) => !IsActive(state) && !state.Suspended;

    private bool SourceActive(EntryRule<TContext> rule)
    {
        State<TContext>[] sources = rule.SourceStates;
        if (sources == null)
            return true;
        for (int i = 0; i < sources.Length; i++)
        {
            if (IsActive(sources[i]))
                return true;
        }
        return false;
    }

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
        if (_guards.TryGetValue(state.Id, out var composer))
        {
            foreach (var (allow, why) in composer)
            {
                if (!allow(_context))
                {
                    reason = why;
                    return false;
                }
            }
        }
        reason = null;
        return true;
    }

    /// <summary>Strict: the source or a parent of it lists the target, or an entry of the target holds a source.</summary>
    private bool Declared(State<TContext> source, State<TContext> target)
    {
        for (State<TContext> s = source; s != null; s = s.Parent)
        {
            if (s.ExitIds.Contains(target.Id))
                return true;
        }
        foreach (EntryRule<TContext> rule in target.Rules)
        {
            if (SourceActive(rule))
                return true;
        }
        return false;
    }

    private static bool IsUnder(State<TContext> state, State<TContext> ancestor)
    {
        for (State<TContext> s = state; s != null; s = s.Parent)
        {
            if (s == ancestor)
                return true;
        }
        return false;
    }

    private static void Collect(State<TContext> state, List<State<TContext>> into)
    {
        into.Add(state);
        foreach (var child in state.Children)
            Collect(child, into);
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

    private IEnumerable<EntryRule<TContext>> AllRules()
    {
        foreach (var rule in _tickRules)
            yield return rule;
        foreach (var rule in _eventRules)
            yield return rule;
    }

    // --- Describe() ---------------------------------------------------------------------------

    /// <summary>Every state, parents before children, in the order they were added.</summary>
    private List<State<TContext>> Composition()
    {
        var all = new List<State<TContext>>();
        foreach (State<TContext> state in _top)
            Collect(state, all);
        return all;
    }

    private static EntryInfo Info(EntryRule<TContext> rule) =>
        new(rule.Target.Id, rule.Sources, rule.EventId, rule.Priority, rule.Push, rule.Cause, rule.Order);

    /// <summary>Same priority, overlapping sources (and the same event), different targets.</summary>
    private static void AddTies(EntryRule<TContext>[] rules, List<EntryTie> ties)
    {
        for (int i = 0; i < rules.Length; i++)
        {
            for (int j = i + 1; j < rules.Length && rules[j].Priority == rules[i].Priority; j++)
            {
                EntryRule<TContext> a = rules[i];
                EntryRule<TContext> b = rules[j];
                if (a.Target != b.Target && a.EventType == b.EventType && Overlap(a, b))
                    ties.Add(new EntryTie(Info(a), Info(b)));
            }
        }
    }

    private static bool Overlap(EntryRule<TContext> a, EntryRule<TContext> b)
    {
        if (a.SourceStates == null || b.SourceStates == null)
            return true;
        foreach (State<TContext> x in a.SourceStates)
        {
            foreach (State<TContext> y in b.SourceStates)
            {
                if (x != null && y != null && (IsUnder(x, y) || IsUnder(y, x)))
                    return true;
            }
        }
        return false;
    }

    /// <summary>The states the initial chain, entries and exits lead to, as a graph (conditions ignored).</summary>
    private HashSet<State<TContext>> Reachable()
    {
        var reached = new HashSet<State<TContext>>();
        void Enter(State<TContext> state)
        {
            for (State<TContext> s = state; s != null; s = s.Parent)
                reached.Add(s);
            for (State<TContext> s = state.InitialChild; s != null; s = s.InitialChild)
                reached.Add(s);
        }
        if (_initial == null)
            return reached;
        Enter(_initial);
        List<State<TContext>> states = Composition();
        for (int count = -1; count != reached.Count;)
        {
            count = reached.Count;
            foreach (State<TContext> state in states)
            {
                foreach (EntryRule<TContext> rule in state.Rules)
                {
                    if (rule.SourceStates == null || Array.Exists(rule.SourceStates, source => source != null && reached.Contains(source)))
                        Enter(state);
                }
                if (!reached.Contains(state))
                    continue;
                foreach (string exit in state.ExitIds)
                {
                    if (_byId.TryGetValue(exit, out var to))
                        Enter(to);
                }
            }
        }
        return reached;
    }

    // --- Checks -----------------------------------------------------------------------------

    private static void CheckId(string id, List<string> errors)
    {
        if (string.IsNullOrWhiteSpace(id))
            errors.Add("a state needs an id");
        else if (id.IndexOfAny(Forbidden) >= 0)
            errors.Add($"the id \"{id}\" contains '/', '>' or a space");
    }

    /// <summary>Start(): every reference between the states, all problems in one exception.</summary>
    private void Validate()
    {
        var errors = new List<string>();
        if (_top.Count == 0)
            errors.Add("no states: call Add() at least once");
        foreach (var state in _byId.Values)
        {
            foreach (var rule in state.Rules)
            {
                if (rule.Sources == null)
                    continue;
                foreach (string source in rule.Sources)
                {
                    if (source == null || !_byId.ContainsKey(source))
                        errors.Add($"\"{state.Id}\" enters from \"{source}\", which is not in this machine");
                }
            }
            foreach (string exit in state.ExitIds)
            {
                if (!_byId.ContainsKey(exit))
                    errors.Add($"\"{state.Id}\" exits to \"{exit}\", which is not in this machine");
            }
        }
        if (errors.Count > 0)
            throw new FsmConfigException(Name, errors);
    }

    /// <summary>Sorts every entry by priority (then by the order the states were added) and resolves its sources.</summary>
    private void RebuildRules()
    {
        var ticks = new List<EntryRule<TContext>>();
        var events = new List<EntryRule<TContext>>();
        foreach (var state in _byId.Values)
        {
            foreach (var rule in state.Rules)
            {
                if (rule.Sources != null)
                {
                    rule.SourceStates = new State<TContext>[rule.Sources.Length];
                    for (int i = 0; i < rule.Sources.Length; i++)
                        rule.SourceStates[i] = rule.Sources[i] != null && _byId.TryGetValue(rule.Sources[i], out var s) ? s : null;
                }
                (rule.EventType == null ? ticks : events).Add(rule);
            }
        }
        Comparison<EntryRule<TContext>> order = (a, b) =>
            a.Priority != b.Priority ? b.Priority.CompareTo(a.Priority) : a.Order.CompareTo(b.Order);
        ticks.Sort(order);
        events.Sort(order);
        _tickRules = ticks.ToArray();
        _eventRules = events.ToArray();
    }
}
