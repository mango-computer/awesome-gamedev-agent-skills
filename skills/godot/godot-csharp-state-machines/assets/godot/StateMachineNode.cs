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
/// </summary>
public partial class StateMachineNode : Node, ITransitionObserver
{
    /// <summary>A state became active: one emission per level, outermost first.</summary>
    [Signal] public delegate void StateEnteredEventHandler(StringName state);

    /// <summary>A state stopped being active: one emission per level, innermost first.</summary>
    [Signal] public delegate void StateExitedEventHandler(StringName state);

    /// <summary>One per transition, after its exits and entries; "" for from on start and for to on stop.</summary>
    [Signal] public delegate void StateChangedEventHandler(StringName from, StringName to, StringName cause);

    /// <summary>A transition was refused: a guard's reason, "empty_stack", "already_active", "suspended", "missing" or "loop".</summary>
    [Signal] public delegate void TransitionBlockedEventHandler(StringName from, StringName to, StringName reason);

    private readonly Dictionary<string, StringName> _names = new();
    private TickMode _mode = TickMode.Physics;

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

    /// <summary>Every record with all its fields, for C# listeners such as FsmTelemetry (a record is not a Variant).</summary>
    public event Action<TransitionRecord> Transitioned;

    /// <summary>Observes the machine and starts it if it is stopped. Call it from the actor's _Ready().</summary>
    public void Run(IStateMachine machine)
    {
        ArgumentNullException.ThrowIfNull(machine);
        if (Machine != null && Machine != machine)
            Machine.Unobserve(this);
        Machine = machine;
        machine.Observe(this);
        CurrentState = machine.CurrentPath;
        if (!machine.Running)
            machine.Start();
    }

    /// <summary>For Mode = Manual: the actor's _PhysicsProcess calls this once per tick.</summary>
    public void Tick(double delta) => Machine?.Tick(delta);

    /// <summary>Sends the event registered with Trigger(name). Connect signals to it in the editor, with the name as an extra argument.</summary>
    public SendResult Fire(StringName trigger) => Machine?.Fire(trigger) ?? SendResult.Ignored;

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
    public SendResult Send<TEvent>(in TEvent e) where TEvent : struct => Machine?.Send(in e) ?? SendResult.Ignored;

    // Extension points for optional parts in other files of this partial class (the stats module).
    partial void OnEnterTreeExtension();

    partial void OnExitTreeExtension();

    public override void _PhysicsProcess(double delta) => Machine?.Tick(delta);

    public override void _Process(double delta) => Machine?.Tick(delta);

    public override void _ValidateProperty(Godot.Collections.Dictionary property)
    {
        if (property["name"].AsStringName() == PropertyName.CurrentState)
            property["usage"] = (int)(PropertyUsageFlags.Editor | PropertyUsageFlags.ReadOnly);   // shown, never saved
    }

    // The step has finished when observers hear it, so CurrentState is already the new path for
    // the handlers of state_exited and state_entered.
    void ITransitionObserver.OnExited(string state)
    {
        CurrentState = Machine?.CurrentPath ?? "";
        EmitSignalStateExited(Cached(state));
    }

    void ITransitionObserver.OnEntered(string state)
    {
        CurrentState = Machine?.CurrentPath ?? "";
        EmitSignalStateEntered(Cached(state));
    }

    void ITransitionObserver.OnTransition(in TransitionRecord record)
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
        Transitioned?.Invoke(record);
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
}
