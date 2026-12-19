using Godot;

/// <summary>
/// Runs one child <see cref="State"/> at a time and forwards the engine callbacks to it
/// (Godot 4.8 .NET). Copy next to State.cs, add it under the node it controls, and add State
/// nodes under it.
/// </summary>
public partial class StateMachine : Node
{
    [Signal] public delegate void StateChangedEventHandler(State from, State to);

    /// <summary>Entered by Start(). Must be a direct child of this machine.</summary>
    [Export] public State InitialState { get; set; }
    /// <summary>The node the states control. Empty means this machine's parent.</summary>
    [Export] public Node Actor { get; set; }
    /// <summary>Enter InitialState on its own once the scene is ready. Off for a machine nested in a state.</summary>
    [Export] public bool Autostart { get; set; } = true;
    /// <summary>Tick the current state every physics frame. Off when the actor calls PhysicsUpdate() itself.</summary>
    [Export] public bool DrivePhysics { get; set; } = true;

    public State Current { get; private set; }
    public State Previous { get; private set; }
    /// <summary>Seconds of physics time since the current state was entered.</summary>
    public double TimeInState { get; private set; }
    /// <summary>While true, TransitionTo() ignores requests that are not forced (cutscenes, knockback).</summary>
    public bool Locked { get; set; }

    private State _queued;
    private bool _changing;

    public override void _Ready()
    {
        Actor ??= GetParent();
        foreach (Node child in GetChildren())
        {
            if (child is State state)
                state.Machine = this;
        }
        if (Autostart)
            CallDeferred(MethodName.Start);     // after the actor and its other children are ready
    }

    /// <summary>Enters InitialState through the same path as every other transition.</summary>
    public void Start()
    {
        if (InitialState == null)
        {
            GD.PushError($"{GetPath()}: set InitialState to one of its child states");
            return;
        }
        TransitionTo(InitialState, force: true);
    }

    /// <summary>Leaves the current state without entering another one.</summary>
    public void Stop()
    {
        Current?.Exit(null);
        Previous = Current;
        Current = null;
    }

    /// <summary>
    /// Switches to next now. Called from inside Enter() or Exit(), the switch waits until that
    /// call returns. Ignored when next is already current or the machine is locked, unless forced.
    /// </summary>
    public void TransitionTo(State next, bool force = false)
    {
        if (next == null || next.GetParent() != this)
        {
            GD.PushError($"{GetPath()}: {next?.Name ?? "null"} is not a child state of this machine");
            return;
        }
        if ((Locked || next == Current) && !force)
            return;
        _queued = next;
        if (_changing)
            return;
        _changing = true;
        while (_queued != null)                 // Enter() may queue again; apply in order, never recurse
        {
            State target = _queued;
            _queued = null;
            State from = Current;
            from?.Exit(target);
            Previous = from;
            Current = target;
            TimeInState = 0.0;
            target.Enter(from);
            EmitSignal(SignalName.StateChanged, from, target);
        }
        _changing = false;
    }

    /// <summary>One physics tick of the current state, then the transition it returned.</summary>
    public void PhysicsUpdate(double delta)
    {
        if (Current == null)
            return;
        TimeInState += delta;
        State next = Current.PhysicsUpdate(delta);
        if (next != null)
            TransitionTo(next);
    }

    public override void _PhysicsProcess(double delta)
    {
        if (DrivePhysics)
            PhysicsUpdate(delta);
    }

    public override void _Process(double delta) => Current?.Update(delta);

    public override void _UnhandledInput(InputEvent inputEvent)
    {
        State next = Current?.HandleInput(inputEvent);
        if (next != null)
            TransitionTo(next);
    }
}
