// godot-csharp-state-machines godot layer v2 (Godot 4.8 .NET). Needs the files in fsm/core/.
using System;
using System.Collections.Generic;
using Godot;

namespace Fsm;

public enum TickMode
{
    /// <summary>Tick in _PhysicsProcess: gameplay machines that do not move a body themselves.</summary>
    Physics,
    /// <summary>Tick in _Process: menus and UI flow.</summary>
    Process,
    /// <summary>The actor calls Tick() itself, between reading input and MoveAndSlide().</summary>
    Manual,
}

/// <summary>
/// Hosts one engine-free machine in the scene tree. It ticks the machine, re-emits every step as
/// Godot signals, and lets editor connections and data call Fire(). The actor composes the machine
/// and calls Run(); this node holds no game logic. It is not generic, so it can be added in the
/// editor and connected like any node. Pausing follows its Process Mode.
///
/// Signals come out after a step, never in the middle of one: what the node observes while a
/// Hold() is open (the actor's whole tick: its core's Step(), Apply() and MoveAndSlide()) is kept
/// in order and emitted when the hold ends, so listeners see the body after it moved and the stats
/// after their Flush(), and a listener's Send() is an ordinary send between steps. The node's own
/// Tick(), Send(), Fire() and Run() hold the same way.
/// </summary>
[GlobalClass]
public partial class StateMachineNode : Node, ITransitionObserver
{
    /// <summary>A state became active: one emission per level, outermost first.</summary>
    [Signal] public delegate void StateEnteredEventHandler(StringName state);

    /// <summary>A state stopped being active: one emission per level, innermost first.</summary>
    [Signal] public delegate void StateExitedEventHandler(StringName state);

    /// <summary>One per transition, after its exits and entries; "" for from on start and for to on stop.</summary>
    [Signal] public delegate void StateChangedEventHandler(StringName from, StringName to, StringName cause);

    /// <summary>
    /// A transition was refused: a guard's reason, "missing", "undeclared", "done_in_initial",
    /// "empty_stack", "already_active", "suspended" or "loop".
    /// </summary>
    [Signal] public delegate void TransitionBlockedEventHandler(StringName from, StringName to, StringName reason);

    /// <summary>One signal kept while a Hold() is open: an exit, an entry, a record, or a stats change.</summary>
    private struct Held
    {
        public byte What;                            // HeldExited, HeldEntered, HeldRecord; 10 and up: the stats facet
        public string Id;
        public TransitionRecord Record;
        // Set only by the stats facet (StateMachineNode.Stats.cs). Without that module nothing assigns
        // them, and CS0649 would fail a project that treats warnings as errors.
#pragma warning disable CS0649
        public object Payload;                       // the stats facet's Modifier
        public string Text;
        public double Number;
        public float First;
        public float Second;
#pragma warning restore CS0649
    }

    private const byte HeldExited = 0;
    private const byte HeldEntered = 1;
    private const byte HeldRecord = 2;
    // A listener that answers every signal with a change would otherwise keep a publication going forever.
    private const int MaxPublished = 1024;

    private readonly Dictionary<string, StringName> _names = new();
    private readonly List<Held> _held = new();
    private Action<TransitionRecord>[] _transitioned = Array.Empty<Action<TransitionRecord>>();
    private TickMode _mode = TickMode.Physics;
    private int _holds;

    [Export]
    public TickMode Mode
    {
        get => _mode;
        set
        {
            _mode = value;
            UpdateProcessing();                      // outside the tree too: the flags wait for it to come back
        }
    }

    /// <summary>Path of the active state. Read-only in the Inspector; watch it in the Remote tree while the game runs.</summary>
    [Export] public string CurrentState { get; private set; } = "";

    public IStateMachine Machine { get; private set; }

    /// <summary>
    /// Every record with all its fields, for C# listeners such as FsmTelemetry (a record is not a
    /// Variant). Each listener runs on its own: one that throws is reported through ListenerError
    /// and the others still hear the record.
    /// </summary>
    public event Action<TransitionRecord> Transitioned
    {
        add => _transitioned = With(_transitioned, value);
        remove => _transitioned = Without(_transitioned, value);
    }

    /// <summary>Where a C# listener's exception goes: the default logs it with GD.PushError (a crash reporter may take it).</summary>
    public static Action<StateMachineNode, Exception> ListenerError { get; set; } =
        (node, error) => GD.PushError($"{node.GetPath()}: a listener of machine '{node.Machine?.Name}' threw {error}");

    /// <summary>
    /// Keeps this node's signals until the returned scope is disposed, then emits them in order.
    /// The actor wraps its tick: <c>using StateMachineNode.HoldScope hold = Machine.Hold();</c>.
    /// Holds nest; the outermost one publishes. A struct: holding allocates nothing.
    /// </summary>
    public HoldScope Hold()
    {
        _holds++;
        return new HoldScope(this);
    }

    /// <summary>The scope Hold() returns: Dispose() (the end of a using) publishes what was kept.</summary>
    public readonly struct HoldScope : IDisposable
    {
        private readonly StateMachineNode _node;

        internal HoldScope(StateMachineNode node) => _node = node;

        public void Dispose() => _node?.Release();
    }

    /// <summary>
    /// Observes the machine and starts it if it is stopped: at its initial state, or at `snapshot`
    /// (a loaded save; see StateMachine.Start(snapshot)), so listeners hear the restored states.
    /// Call it from the actor's _Ready().
    /// </summary>
    public void Run(IStateMachine machine, MachineSnapshot snapshot = null)
    {
        ArgumentNullException.ThrowIfNull(machine);
        if (Machine != null && Machine != machine)
            Machine.Unobserve(this);
        Machine = machine;
        machine.Observe(this);
        CurrentState = machine.CurrentPath;
        using HoldScope hold = Hold();
        if (machine.Running)
            return;
        if (snapshot != null)
            machine.Start(snapshot);
        else
            machine.Start();
    }

    /// <summary>For Mode = Manual: the actor's _PhysicsProcess calls this once per tick.</summary>
    public void Tick(double delta)
    {
        using HoldScope hold = Hold();
        Machine?.Tick(delta);
    }

    /// <summary>Sends the event registered with Trigger(name). Connect signals to it in the editor, with the name as an extra argument.</summary>
    public SendResult Fire(StringName trigger)
    {
        using HoldScope hold = Hold();
        return Machine?.Fire(trigger) ?? SendResult.Ignored;
    }

    public override void _Ready() => UpdateProcessing();

    public override void _EnterTree()
    {
        Machine?.Observe(this);
        OnEnterTreeExtension();
    }

    public override void _ExitTree()
    {
        Machine?.Unobserve(this);
        OnExitTreeExtension();
    }

    /// <summary>
    /// Sends a typed event to the machine: world objects use this as triggers (a pickup sends
    /// HealFound and is consumed only if a state handled it).
    /// </summary>
    public SendResult Send<TEvent>(in TEvent e) where TEvent : struct
    {
        using HoldScope hold = Hold();
        return Machine?.Send(in e) ?? SendResult.Ignored;
    }

    // Extension points for optional parts in other files of this partial class (the stats module).
    partial void OnEnterTreeExtension();

    partial void OnExitTreeExtension();

    partial void EmitHeldExtension(Held held);

    public override void _PhysicsProcess(double delta) => Tick(delta);

    public override void _Process(double delta) => Tick(delta);

    public override void _ValidateProperty(Godot.Collections.Dictionary property)
    {
        if (property["name"].AsStringName() == PropertyName.CurrentState)
            property["usage"] = (int)(PropertyUsageFlags.Editor | PropertyUsageFlags.ReadOnly);   // shown, never saved
    }

    void ITransitionObserver.OnExited(string state)
    {
        if (_holds > 0)
            _held.Add(new Held { What = HeldExited, Id = state });
        else
            EmitExited(state);
    }

    void ITransitionObserver.OnEntered(string state)
    {
        if (_holds > 0)
            _held.Add(new Held { What = HeldEntered, Id = state });
        else
            EmitEntered(state);
    }

    void ITransitionObserver.OnTransition(in TransitionRecord record)
    {
        if (_holds > 0)
            _held.Add(new Held { What = HeldRecord, Record = record });
        else
            EmitRecord(in record);
    }

    private void Release()
    {
        if (_holds == 0 || --_holds > 0)
            return;
        Publish();
    }

    /// <summary>
    /// Emits what was kept, in order. What listeners cause meanwhile (a Send, a stat change) is kept
    /// too and emitted in the same loop, after what caused it.
    /// </summary>
    private void Publish()
    {
        _holds++;
        try
        {
            for (int i = 0; i < _held.Count; i++)
            {
                if (i == MaxPublished)
                {
                    GD.PushError($"{GetPath()}: listeners kept changing machine '{Machine?.Name}' while its signals went out; "
                        + $"{_held.Count - i} signals dropped");
                    break;
                }
                if (!IsInstanceValid(this))
                    break;                               // a listener freed the actor: nothing left to tell
                Emit(_held[i]);
            }
        }
        finally
        {
            _held.Clear();
            _holds--;
        }
    }

    private void Emit(Held held)
    {
        switch (held.What)
        {
            case HeldExited:
                EmitExited(held.Id);
                break;
            case HeldEntered:
                EmitEntered(held.Id);
                break;
            case HeldRecord:
                EmitRecord(in held.Record);
                break;
            default:
                EmitHeldExtension(held);
                break;
        }
    }

    // When observers hear a step it has finished, so CurrentState is already the path it left:
    // held signals see the path after the whole tick.
    private void EmitExited(string state)
    {
        CurrentState = Machine?.CurrentPath ?? "";
        EmitSignalStateExited(Cached(state));
    }

    private void EmitEntered(string state)
    {
        CurrentState = Machine?.CurrentPath ?? "";
        EmitSignalStateEntered(Cached(state));
    }

    private void EmitRecord(in TransitionRecord record)
    {
        CurrentState = Machine?.CurrentPath ?? "";
        switch (record.Kind)
        {
            case TransitionKind.Blocked:
                EmitSignalTransitionBlocked(Cached(record.From), Cached(record.To), Cached(record.Cause));
                break;
            case TransitionKind.Removed:
                break;                                   // its exits were emitted; the active state did not change
            case TransitionKind.LoopAborted:
                GD.PushError($"{GetPath()}: machine '{Machine?.Name}' stopped a transition loop at " +
                    $"{record.From} -> {record.To}; read its Log to see the chain");
                EmitSignalTransitionBlocked(Cached(record.From), Cached(record.To), Cached(record.Cause));
                break;
            default:
                EmitSignalStateChanged(Cached(record.From), Cached(record.To), Cached(record.Cause));
                break;
        }
        foreach (Action<TransitionRecord> listener in _transitioned)
        {
            try
            {
                listener(record);
            }
            catch (Exception error)
            {
                ListenerError?.Invoke(this, error);
            }
        }
    }

    private void UpdateProcessing()
    {
        SetPhysicsProcess(_mode == TickMode.Physics);
        SetProcess(_mode == TickMode.Process);
    }

    private StringName Cached(string id)
    {
        if (!_names.TryGetValue(id, out StringName name))
            _names[id] = name = new StringName(id);
        return name;
    }

    /// <summary>A copy with one more listener: the arrays are walked while listeners may come and go.</summary>
    private static T[] With<T>(T[] listeners, T listener) where T : Delegate
    {
        if (listener == null)
            return listeners;
        var more = new T[listeners.Length + 1];
        listeners.CopyTo(more, 0);
        more[^1] = listener;
        return more;
    }

    private static T[] Without<T>(T[] listeners, T listener) where T : Delegate
    {
        int index = Array.IndexOf(listeners, listener);
        if (index < 0)
            return listeners;
        var fewer = new T[listeners.Length - 1];
        Array.Copy(listeners, 0, fewer, 0, index);
        Array.Copy(listeners, index + 1, fewer, index, listeners.Length - index - 1);
        return fewer;
    }
}
