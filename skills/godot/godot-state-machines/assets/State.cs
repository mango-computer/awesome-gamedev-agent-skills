using Godot;

/// <summary>
/// One state of a <see cref="StateMachine"/> (Godot 4.8 .NET). Copy next to StateMachine.cs.
/// Override only what the state needs. The machine calls these methods; a state never calls
/// its own Enter() or Exit(), and never overrides _PhysicsProcess(), _Process() or _Input(),
/// because those would keep running while the state is inactive.
/// </summary>
public abstract partial class State : Node
{
    /// <summary>The machine that owns this state. Set in the machine's _Ready(), before any Enter().</summary>
    public StateMachine Machine { get; set; }

    /// <summary>The state became active. previous is null for the first state.</summary>
    public virtual void Enter(State previous) { }

    /// <summary>The state is about to be left for next (null when the machine stops).</summary>
    public virtual void Exit(State next) { }

    /// <summary>One physics tick while active. Return the state to switch to, or null to stay.</summary>
    public virtual State PhysicsUpdate(double delta) => null;

    /// <summary>One rendered frame while active. For visuals only; gameplay belongs in PhysicsUpdate().</summary>
    public virtual void Update(double delta) { }

    /// <summary>Unhandled input while active. Return the state to switch to, or null to stay.</summary>
    public virtual State HandleInput(InputEvent inputEvent) => null;
}
