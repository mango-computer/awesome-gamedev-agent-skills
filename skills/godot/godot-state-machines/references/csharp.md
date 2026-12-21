# godot-state-machines in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` and `references/advanced-states.md` in C#, under the same
headings. For plain C# states without a node per state, unit-tested with xUnit, use the
`godot-csharp-state-machines` skill instead. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; build with `dotnet build` before every headless run, because Godot loads the
last compiled assembly.

Contents: templates · 1. enum and switch · 2. reusable node states · 3. a typed family of
player states · 4. headless test · the full player · pushdown interruptions · a nested
machine · timed steps with await · a debug label · C# gotchas

## Templates

Copy `assets/State.cs` and `assets/StateMachine.cs` (paths relative to this skill) into the
project. They mirror the GDScript templates member for member:

| GDScript | C# |
|---|---|
| `initial_state`, `actor`, `autostart`, `drive_physics` | `InitialState`, `Actor`, `Autostart`, `DrivePhysics` (`[Export]`) |
| `current`, `previous`, `time_in_state`, `locked` | `Current`, `Previous`, `TimeInState`, `Locked` |
| `start()`, `stop()`, `transition_to(state, force)` | `Start()`, `Stop()`, `TransitionTo(state, force)` |
| `physics_update(delta) -> State` | `State PhysicsUpdate(double delta)` |
| `enter(previous)`, `exit(next)`, `update(delta)`, `handle_input(event)` | `Enter(previous)`, `Exit(next)`, `Update(delta)`, `HandleInput(inputEvent)` |
| `state_changed(from, to)` | `StateChanged` event (`[Signal] StateChangedEventHandler`) |

`State` is `abstract`, so the editor cannot attach it directly; every concrete state derives
from it. `assets/check_state_machine.gd` reads both naming styles, so run it unchanged on a C#
project after `dotnet build`.

## 1. A few states with enum and switch

```csharp
using Godot;

public partial class SimplePlayer : CharacterBody2D
{
    [Signal] public delegate void StateChangedEventHandler(State to);

    public enum State { Idle, Run, Jump, Fall }

    [Export] public float Speed { get; set; } = 200f;
    [Export] public float JumpVelocity { get; set; } = -400f;

    public State Current { get; private set; } = State.Fall;   // the first MoveAndSlide() lands it

    public override void _PhysicsProcess(double delta)
    {
        State next = UpdateState((float)delta);
        if (next != Current)
            ChangeState(next);
        MoveAndSlide();
    }

    // Runs the current state for one tick and returns the state for the next tick.
    private State UpdateState(float delta)
    {
        float axis = Input.GetAxis("move_left", "move_right");
        Vector2 velocity = Velocity with { X = axis * Speed };   // work every state shares
        if (!IsOnFloor())
            velocity += GetGravity() * delta;
        Velocity = velocity;
        switch (Current)
        {
            case State.Idle:
            case State.Run:
                if (!IsOnFloor())
                    return State.Fall;
                if (Input.IsActionJustPressed("jump"))
                    return State.Jump;
                return axis == 0f ? State.Idle : State.Run;
            case State.Jump:
                return Velocity.Y >= 0f ? State.Fall : State.Jump;   // apex; Jump never asks for the floor
            default:
                return IsOnFloor() ? (axis == 0f ? State.Idle : State.Run) : State.Fall;
        }
    }

    private void ChangeState(State next)
    {
        // Exit work for the old state goes here, in a switch on Current.
        Current = next;
        if (Current == State.Jump)                     // enter work
            Velocity = Velocity with { Y = JumpVelocity };
        EmitSignal(SignalName.StateChanged, Variant.From(Current));
    }
}
```

## 2. Reusable node states

The scene layout is the same as in `SKILL.md`: a `StateMachine` (StateMachine.cs) under the
player, one node per state under it, each marked Access as Unique Name, with `InitialState`
set to Fall and `DrivePhysics` off.

## 3. A typed family of player states

```csharp
using Godot;

/// <summary>What every player state shares.</summary>
public abstract partial class PlayerState : State
{
    /// <summary>The machine's actor, typed, so the compiler checks player members.</summary>
    protected Player Player => (Player)Machine.Actor;

    // Sibling states by unique name: a typo throws when the scene loads, not mid-jump.
    protected State Idle { get; private set; }
    protected State Run { get; private set; }
    protected State Jump { get; private set; }
    protected State Fall { get; private set; }
    protected State Dash { get; private set; }

    public override void _Ready()
    {
        Idle = GetNode<State>("%Idle");
        Run = GetNode<State>("%Run");
        Jump = GetNode<State>("%Jump");
        Fall = GetNode<State>("%Fall");
        Dash = GetNode<State>("%Dash");
    }

    protected void ApplyGravity(double delta) => Player.Velocity += Player.GetGravity() * (float)delta;

    /// <summary>Exits every grounded and airborne state shares, written once.</summary>
    protected State CommonExits() => Input.IsActionJustPressed("dash") ? Dash : null;
}
```

```csharp
using Godot;

public partial class JumpState : PlayerState
{
    public override void Enter(State previous)
    {
        Player.Velocity = Player.Velocity with { Y = Player.JumpVelocity };
        Player.CoyoteLeft = 0.0;                     // this jump used up the grace period
    }

    public override State PhysicsUpdate(double delta)
    {
        Player.Velocity = Player.Velocity with { X = Player.MoveAxis() * Player.Speed };
        ApplyGravity(delta);
        return Player.Velocity.Y >= 0f ? Fall : CommonExits();   // apex: Fall watches for the floor
    }
}
```

## 4. Headless test of a transition path

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` to `res://tests/`, build, then run
`godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter PlayerStateTests`.

```csharp
using System.Collections.Generic;
using System.Threading.Tasks;
using Godot;

public class PlayerStateTests
{
    [GodotTest]
    public static async Task JumpFallsAndLands(TestContext t)
    {
        Node level = t.Load<PackedScene>("res://tests/flat_floor.tscn").Instantiate();  // a player on a floor
        t.Scratch.AddChild(level);
        var machine = level.GetNode<StateMachine>("Player/StateMachine");
        var path = new List<string>();
        machine.StateChanged += (from, to) => path.Add(to.Name);
        await t.PhysicsFrames(30);                   // spawn in Fall, land in Idle
        path.Clear();
        Input.ActionPress("jump");
        await t.PhysicsFrames(2);                    // the press is read on the next tick
        Input.ActionRelease("jump");
        await t.PhysicsFrames(90);
        t.Equal("Jump,Fall,Idle", string.Join(",", path), "transition path");
    }
}
```

## The full player

```csharp
using Godot;

/// <summary>The actor owns what every state shares, and moves once per tick.</summary>
public partial class Player : CharacterBody2D
{
    [Export] public float Speed { get; set; } = 200f;
    [Export] public float JumpVelocity { get; set; } = -400f;
    [Export] public float DashSpeed { get; set; } = 600f;
    [Export] public double DashTime { get; set; } = 0.15;
    [Export] public double CoyoteTime { get; set; } = 0.1;

    public float Facing { get; private set; } = 1f;
    public double CoyoteLeft { get; set; }          // counts on across state changes, so it lives here

    private StateMachine _machine;                  // DrivePhysics is off in the scene

    public override void _Ready() => _machine = GetNode<StateMachine>("StateMachine");

    public override void _PhysicsProcess(double delta)
    {
        CoyoteLeft = IsOnFloor() ? CoyoteTime : Mathf.Max(CoyoteLeft - delta, 0.0);
        _machine.PhysicsUpdate(delta);               // the state sets Velocity and picks the next state
        MoveAndSlide();                              // then the body moves, once per tick
    }

    public float MoveAxis()
    {
        float axis = Input.GetAxis("move_left", "move_right");
        if (axis != 0f)
            Facing = Mathf.Sign(axis);
        return axis;
    }
}
```

```csharp
using Godot;

public partial class IdleState : PlayerState
{
    public override State PhysicsUpdate(double delta)
    {
        Player.Velocity = Player.Velocity with { X = Mathf.MoveToward(Player.Velocity.X, 0f, Player.Speed) };
        ApplyGravity(delta);
        if (!Player.IsOnFloor())
            return Fall;
        if (Input.IsActionJustPressed("jump"))
            return Jump;
        if (Player.MoveAxis() != 0f)
            return Run;
        return CommonExits();
    }
}
```

```csharp
using Godot;

public partial class RunState : PlayerState
{
    public override State PhysicsUpdate(double delta)
    {
        float axis = Player.MoveAxis();
        Player.Velocity = Player.Velocity with { X = axis * Player.Speed };
        ApplyGravity(delta);
        if (!Player.IsOnFloor())
            return Fall;
        if (Input.IsActionJustPressed("jump"))
            return Jump;
        if (axis == 0f)
            return Idle;
        return CommonExits();
    }
}
```

```csharp
using Godot;

public partial class FallState : PlayerState
{
    public override State PhysicsUpdate(double delta)
    {
        float axis = Player.MoveAxis();
        Player.Velocity = Player.Velocity with { X = axis * Player.Speed };
        ApplyGravity(delta);
        if (Input.IsActionJustPressed("jump") && Player.CoyoteLeft > 0.0)
            return Jump;                             // coyote time: just walked off a ledge
        if (Player.IsOnFloor())
            return axis == 0f ? Idle : Run;
        return CommonExits();
    }
}
```

```csharp
using Godot;

public partial class DashState : PlayerState
{
    public override void Enter(State previous) =>
        Player.Velocity = new Vector2(Player.Facing * Player.DashSpeed, 0f);

    public override State PhysicsUpdate(double delta)
    {
        if (Machine.TimeInState < Player.DashTime)
            return null;                             // no gravity or steering mid-dash
        return Player.IsOnFloor() ? Idle : Fall;
    }
}
```

## Pushdown interruptions (pause on top of play)

```csharp
using System.Collections.Generic;
using Godot;

/// <summary>Interruptions that return to whatever they interrupted.</summary>
public partial class StackStateMachine : StateMachine
{
    private readonly Stack<State> _stack = new();

    /// <summary>Enters next now and remembers the current state to come back to.</summary>
    public void Push(State next)
    {
        if (Current != null && Current != next)
            _stack.Push(Current);
        TransitionTo(next, force: true);
    }

    /// <summary>The state to return to: the last one Push() interrupted, or InitialState.</summary>
    public State PopState() => _stack.Count > 0 ? _stack.Pop() : InitialState;
}
```

```csharp
using Godot;

public partial class PlayingState : State
{
    [Export(PropertyHint.File, "*.tscn")] public string LevelPath { get; set; } = "res://levels/level_1.tscn";

    private State _paused;

    public override void _Ready() => _paused = GetNode<State>("%Paused");

    public override void Enter(State previous)
    {
        if (previous == _paused)
            return;                                  // resuming: the level is still loaded
        GetTree().ChangeSceneToFile(LevelPath);
    }

    public override State HandleInput(InputEvent inputEvent)
    {
        if (inputEvent.IsActionPressed("ui_cancel"))
            ((StackStateMachine)Machine).Push(_paused);   // switches now
        return null;
    }
}
```

```csharp
using Godot;

public partial class PausedState : State
{
    public override void Enter(State previous) => GetTree().Paused = true;

    public override void Exit(State next) => GetTree().Paused = false;

    public override State HandleInput(InputEvent inputEvent) =>
        inputEvent.IsActionPressed("ui_cancel") ? ((StackStateMachine)Machine).PopState() : null;
}
```

## A nested machine inside a Grounded state

```csharp
using Godot;

/// <summary>Everything on the floor. Idle and Run only choose the horizontal speed.</summary>
public partial class GroundedState : PlayerState
{
    private StateMachine _sub;                       // AutoStart and DrivePhysics off in the scene

    public override void _Ready()
    {
        base._Ready();                               // keeps PlayerState's sibling lookups
        _sub = GetNode<StateMachine>("StateMachine");
    }

    public override void Enter(State previous)
    {
        _sub.Actor = Machine.Actor;
        _sub.Start();
    }

    public override void Exit(State next) => _sub.Stop();

    public override State PhysicsUpdate(double delta)
    {
        if (!Player.IsOnFloor())                     // exits every grounded state shares, once
            return Fall;
        if (Input.IsActionJustPressed("jump"))
            return Jump;
        _sub.PhysicsUpdate(delta);
        return CommonExits();
    }
}
```

```csharp
using Godot;

/// <summary>A child state. It returns only its siblings; GroundedState owns the rest.</summary>
public partial class GroundedIdleState : PlayerState
{
    public override State PhysicsUpdate(double delta)
    {
        Player.Velocity = Player.Velocity with { X = Mathf.MoveToward(Player.Velocity.X, 0f, Player.Speed) };
        return Player.MoveAxis() != 0f ? Run : null;
    }
}
```

The Grounded Run state mirrors it with `X = Player.MoveAxis() * Player.Speed` and
`return Player.MoveAxis() == 0f ? Idle : null;`.

## Timed steps with await

```csharp
using System.Threading.Tasks;
using Godot;

/// <summary>Wind up, then lunge. The waits stop if the state is left meanwhile.</summary>
public partial class ChargeState : PlayerState
{
    private int _visit;

    public override void Enter(State previous)
    {
        _visit++;
        _ = SequenceAsync(_visit);                   // fire and forget; see C# gotchas
    }

    private async Task SequenceAsync(int visit)
    {
        Player.Velocity = Vector2.Zero;
        await ToSignal(GetTree().CreateTimer(0.2, processAlways: false), SceneTreeTimer.SignalName.Timeout);
        if (visit != _visit || Machine.Current != this)
            return;                                  // left, or left and re-entered
        Player.Velocity = Player.Velocity with { X = Player.Facing * Player.DashSpeed };
    }

    public override State PhysicsUpdate(double delta) => Machine.TimeInState > 0.5 ? Fall : null;
}
```

## A debug label

```csharp
using Godot;

/// <summary>On a Label above the actor: shows the live state while testing.</summary>
public partial class StateLabel : Label
{
    [Export] public StateMachine Machine { get; set; }

    public override void _Ready() => Machine.StateChanged += (from, to) => Text = to.Name;
}
```

## C# gotchas

- **`Player.Velocity.X = 0` does not compile** → `Velocity` is a property returning a struct
  copy. Assign a whole vector: `Velocity = Velocity with { X = 0f };`.
- **A sibling lookup is null in one state** → a state overrode `_Ready()` without calling
  `base._Ready()`, so `PlayerState` never filled its properties.
- **A change to a state does nothing in a headless run** → the run loaded the previous
  assembly. Run `dotnet build` first; Godot never compiles C# by itself in `--headless`.
- **An exception inside `SequenceAsync` vanishes** → `_ = SequenceAsync(...)` discards the
  task. Catch inside the method and `GD.PushError()` the message if a wait can fail.
- **`GetNode<State>("%Idle")` throws `InvalidCastException`** → the node exists but its script
  is not a `State` (or the build is stale). Check the script on the node and rebuild.
- **`ObjectDisposedException` after `SetScript()` on a state node** → swapping the script of
  a live C# node disposes its C# object, and every reference to it (`InitialState`, a
  sibling property) now points at a dead wrapper. Free the node and add a new one instead.
- **`TransitionTo()` from a nested state reports "is not a child state"** → a child state
  returned a state of the parent machine. Return only siblings; the parent state owns the
  shared exits.
