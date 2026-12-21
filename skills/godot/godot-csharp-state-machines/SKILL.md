---
name: godot-csharp-state-machines
description: >
  Godot 4 C# state machines on an engine-free core: one class per state over a context interface,
  typed events, guards, any-state rules, pushdown and nested states, a validating builder, a
  StateMachineNode that emits [Signal]s, xUnit tests and telemetry. Use when a Godot .NET project
  wants one tested FSM for player, enemies and game flow, transitions tested with dotnet test
  without the engine, a C# enum and switch grown into a god class, or state changes sent to
  animation, HUD and audio through signals. Not for GDScript or node-per-state machines
  (`godot-state-machines`), FSM versus behaviour tree (`game-ai`) or AnimationTree graphs
  (`godot-animation`).
---

# Godot C# State Machines (4.x .NET)

Build state machines in C# as two layers: an engine-free core (`State`, `StateMachine`, builder,
log, metrics) that `dotnet test` runs without Godot, and a thin `StateMachineNode` that ticks it
and turns every transition into Godot signals. Targets **Godot 4.8 .NET** with **.NET 10**; read
the `.csproj` first and keep an older project on its own toolchain.

## When to use

- Several actors (player, enemies, a boss, game flow, menus) should share one tested machine.
- Transitions must be unit-tested quickly, without scenes, with a fake actor.
- A C# controller grew an `enum State` plus a `switch`, with exit cleanup scattered through
  `SetState()` and hit handlers, timers per state, and states nobody can test.
- Animation, HUD, audio, debug views and telemetry must follow state changes without the states
  knowing about them.

**Not this skill:** a GDScript project, or node states edited in the scene tree →
`godot-state-machines` (it also has the C# twin of its node states). Three to five tightly coupled
states in one actor stay an `enum` + `switch` (that skill's Pattern 1). FSM versus behaviour tree
or utility AI → `game-ai`. Which clip plays and how it blends → `godot-animation`.

## Workflow

1. **Write the transition table first:** from, cause, to. Mark the exits every state shares
   (death → an any-state rule), the interruptions that must return where they were (stun, pause →
   a push), and the states that share exits (Grounded with Idle and Run → a composite state).
2. **Copy the templates** (paths relative to this skill): every file in `assets/core/` to
   `res://fsm/core/`, and `assets/godot/StateMachineNode.cs` (plus `StateDebugLabel.cs`, and
   `FsmTelemetry.cs` only with `godot-telemetry`) to `res://fsm/godot/`. Everything lives in
   `namespace Fsm`.
3. **Write the context interface** (`IPlayer`): every query and command the states need, with no
   Godot types. The actor node implements it; unit tests fake it. Input arrives as intent
   (`HasMoveInput`, `ConsumeDash()`), timers that cross states (cooldowns, buffers) live on the
   actor, and randomness or global queries go through it too.
4. **One class per state**, all engine-free, in the actor's `logic/` folder. `Enter()` sets up,
   `Exit()` undoes (it runs on every way out), `Tick()` and `Handle()` return the next state.
5. **One director per actor** (`PlayerBrain.Define()`): the builder that lists the states, rules,
   guards and triggers. The game and the tests build from the same definition.
6. **Host it.** Add a `StateMachineNode` under the actor; in `_Ready()` build the machine and call
   `Run()`. A body that moves sets `Mode = Manual` and ticks in this order: read input, deliver
   what physics signals stored since the last tick (hits), zero the velocity the states own,
   `Tick()`, one `MoveAndSlide()`, then send what the move found (landed, hit a wall) as events.
   Physics callbacks only store; they never send to the machine.
7. **Connect listeners with `Connect()`**, send events with `Send()`, and wire editor signals or
   data commands to `Fire(name)`.
8. **Test first:** a failing xUnit test for each new transition (Pattern 6), then the state.
9. **Check before you finish:** `dotnet build` exits 0; `dotnet test tests/Unit` prints
   `Failed: 0`; `grep -rn "using Godot" fsm/core actors/*/logic` prints nothing;
   `godot --headless --path . --script res://tests/GodotTestRunner.cs` prints
   `Results: N passed, 0 failed`; the run log has no `ERROR:` (a loop logs
   `stopped a transition loop`).

## How a step runs

| Rule | What it means |
|---|---|
| One decision per `Tick()` | Any-state rules first (the first true one decides), then the states from the outermost down until one returns a transition. The new state ticks next frame. |
| Events | Any-state event rules first, then the innermost state, then its parents (`Pass` bubbles up). Unhandled → `SendResult.Unhandled`, counted. |
| Run to completion | Anything sent, started or stopped from a hook or a listener is queued and runs after the current step. |
| Exits and entries | Innermost first up to the common parent, then outermost first down to the target's initial child. |
| Guards | `Guard<T>` must allow every way into T. Refused → `TransitionBlocked` with the reason. |
| Push and pop | `Push<T>()` suspends (no `Exit`, frozen `TimeInState`); `Pop()` resumes (no `Enter`). Leaving the pushed state any other way exits the suspended ones. |
| Loops | More than 16 transitions in one step stop with `LoopAborted` and an error; the machine keeps working. |

## Patterns

### 1. The context and the player states

```csharp
// actors/player/logic/IPlayer.cs: everything the states read or do. Player.cs implements it.
public interface IPlayer
{
    bool HasMoveInput { get; }
    bool ConsumeAttack();              // a buffered press: true once
    bool ConsumeDash();
    double DashCooldownLeft { get; }   // ticked by the actor, so it survives state changes
    int Health { get; }
    void Walk();                       // moves this tick only: the actor zeroes Velocity first
    void BeginDash();
    void DashStep();
    void EndDash();
    void SetAttackHitbox(bool on);
    void Revive();
}

public readonly record struct Hurt(int Damage);

public readonly record struct Respawned;
```

```csharp
// actors/player/logic/PlayerStates.cs (one file per state in a real project)
using Fsm;

public sealed class MoveState : State<IPlayer>
{
    public override Next Tick(double dt)
    {
        if (Ctx.ConsumeAttack())
            return To<AttackState>();
        if (Ctx.ConsumeDash())
            return To<DashState>();          // refused during the cooldown (a guard)
        if (Ctx.HasMoveInput)
            Ctx.Walk();                      // no Walk() this tick: the body stands still
        return Stay;
    }
}

public sealed class AttackState : State<IPlayer>
{
    public const double ActiveTime = 0.12;
    public const double TotalTime = 0.28;
    private bool _comboQueued;

    public override void Enter(in TransitionRecord t)
    {
        _comboQueued = false;                // per-visit data starts over on every entry
        Ctx.SetAttackHitbox(true);
    }

    public override Next Tick(double dt)
    {
        if (TimeInState >= ActiveTime)
        {
            Ctx.SetAttackHitbox(false);
            _comboQueued |= Ctx.ConsumeAttack();
        }
        if (TimeInState < TotalTime)
            return Stay;
        return _comboQueued ? Restart() : To<MoveState>();
    }

    public override void Exit(in TransitionRecord t) => Ctx.SetAttackHitbox(false);   // also when hit mid-swing
}

public sealed class DashState : State<IPlayer>
{
    public const double Duration = 0.18;

    public override void Enter(in TransitionRecord t) => Ctx.BeginDash();

    public override Next Tick(double dt)
    {
        Ctx.DashStep();
        return TimeInState >= Duration ? To<MoveState>() : Stay;
    }

    public override void Exit(in TransitionRecord t) => Ctx.EndDash();
}

public sealed class HurtState : State<IPlayer>
{
    private double _stagger;

    public override void Enter(in TransitionRecord t) =>
        _stagger = TryGetEvent(out Hurt hit) && hit.Damage >= 2 ? 0.4 : 0.22;   // heavy hits stagger longer

    public override Next Tick(double dt) => TimeInState >= _stagger ? To<MoveState>() : Stay;
}

public sealed class DeadState : State<IPlayer>, IHandles<Respawned>
{
    public Next Handle(in Respawned e) => To<MoveState>();

    public override void Exit(in TransitionRecord t) => Ctx.Revive();   // or hp_zero sends it straight back
}
```

### 2. The director: one builder definition

```csharp
// actors/player/logic/PlayerBrain.cs: the only place that lists the states and how they connect.
using Fsm;

public static class PlayerBrain
{
    public static StateMachineBuilder<IPlayer> Define() => new StateMachineBuilder<IPlayer>("player")
        .Add<MoveState>()
        .Add<AttackState>()
        .Add<DashState>()
        .Add<HurtState>()
        .Add<DeadState>()
        .AnyState<DeadState>(p => p.Health <= 0, "hp_zero")
        .AnyStateOn<Hurt, HurtState>("hit", (p, hit) => p.Health > 0)
        .Guard<DashState>(p => p.DashCooldownLeft <= 0.0, "cooldown")
        .Trigger<Respawned>("respawn")
        .Initial<MoveState>();
}
```

`Build(context)` creates new state instances every time and throws `FsmConfigException` listing
every problem at once (missing `Initial`, a state added twice, a rule toward a state that was
never added). Ids come from class names (`DashState` → `"dash"`) and are what signals, logs and
telemetry carry.

### 3. The actor hosts the machine

```csharp
// actors/player/Player.cs: reads input, owns the timers that cross states, moves once per tick.
// The IPlayer members (Walk, BeginDash, ConsumeDash...) are one-liners in Player.Actions.cs.
using Fsm;
using Godot;

public partial class Player : CharacterBody2D, IPlayer
{
    [Export] public float WalkSpeed { get; set; } = 160f;
    [Export] public float DashSpeed { get; set; } = 470f;
    [Export] public double DashCooldown { get; set; } = 0.55;
    [Export] public double BufferTime { get; set; } = 0.15;
    [Export] public int MaxHealth { get; set; } = 3;

    public StateMachine<IPlayer> Brain { get; private set; }
    public int Health { get; private set; }
    public double DashCooldownLeft { get; private set; }
    public bool HasMoveInput => _input != Vector2.Zero;

    private StateMachineNode _machine;      // Mode = Manual in the scene
    private Area2D _hitbox;
    private Vector2 _input;
    private Vector2 _facing = Vector2.Right;
    private Vector2 _dashDirection;
    private double _attackBuffer;
    private double _dashBuffer;
    private int _pendingDamage;

    public override void _Ready()
    {
        Health = MaxHealth;
        _hitbox = GetNode<Area2D>("AttackHitbox");
        _machine = GetNode<StateMachineNode>("StateMachine");
        Brain = PlayerBrain.Define().Build(this);
        _machine.Run(Brain);
    }

    public override void _PhysicsProcess(double delta)
    {
        _input = Input.GetVector("move_left", "move_right", "move_up", "move_down");
        _attackBuffer = Input.IsActionJustPressed("attack") ? BufferTime : Mathf.Max(_attackBuffer - delta, 0.0);
        _dashBuffer = Input.IsActionJustPressed("dash") ? BufferTime : Mathf.Max(_dashBuffer - delta, 0.0);
        DashCooldownLeft = Mathf.Max(DashCooldownLeft - delta, 0.0);
        DeliverHits();                       // what the hurtbox stored since the last tick
        Velocity = Vector2.Zero;             // the intent to move lasts one tick
        _machine.Tick(delta);                // the state sets Velocity and picks the next state
        MoveAndSlide();                      // then the body moves, once
    }

    /// <summary>The hurtbox calls this from a physics callback: store the hit, deliver it in the tick.</summary>
    public void TakeHit(int damage) => _pendingDamage += damage;

    private void DeliverHits()
    {
        int damage = _pendingDamage;
        _pendingDamage = 0;
        if (damage == 0 || Health <= 0 || Brain.IsIn<DashState>())
            return;                          // dashing is invulnerable
        Health = Mathf.Max(Health - damage, 0);
        Brain.Send(new Hurt(damage));        // damage first, then the event: the rules read Health
    }
}
```

### 4. Signals out: animation and HUD

```csharp
// Plays the clip named like the state. It listens only; gameplay never waits for a clip.
using Fsm;
using Godot;

public partial class PlayerAnimation : AnimatedSprite2D
{
    [Export] public StateMachineNode Machine { get; set; }

    public override void _Ready() => Machine.Connect(StateMachineNode.SignalName.StateChanged,
        Callable.From<StringName, StringName, StringName>(OnStateChanged));

    private void OnStateChanged(StringName from, StringName to, StringName cause)
    {
        if (SpriteFrames != null && SpriteFrames.HasAnimation(to))
            Play(to);
    }
}
```

`Connect()` to a method of the listener is removed by Godot when the listener is freed; `+=` on a
`[Signal]` is a plain C# event and is not (see Gotchas). `TransitionBlocked` works the same way:
a label can say "Dash not ready" when the reason is `cooldown` (`references/godot-layer.md`).

### 5. Events in: signals, triggers and data

```csharp
// Wiring in the player scene's root, or anywhere that knows both nodes.
using Fsm;
using Godot;

public partial class PlayerWiring : Node
{
    private Player _player;

    public override void _Ready()
    {
        _player = GetNode<Player>("Player");
        GetNode<Area2D>("Player/Hurtbox").AreaEntered += OnHurtboxEntered;   // engine signal: removed with this node
    }

    private void OnHurtboxEntered(Area2D attacker) => _player.TakeHit(1);

    /// <summary>A dialogue or level script hands over a command string such as "respawn".</summary>
    public SendResult RunCommand(string command) => GetNode<StateMachineNode>("Player/StateMachine").Fire(command);
}
```

In the editor, connect any signal (a Respawn button's `pressed`) to the `StateMachine` node's
`Fire` method and add the trigger name as an extra call argument. `Fire` with a name that no
`Trigger<T>(name)` registered returns `Unhandled` and is counted in `Metrics.Unhandled`.

### 6. Unit test of the player, without the engine

```csharp
// tests/Unit/PlayerStatesTests.cs: compiled by Fsm.Unit.csproj, with no Godot package. FakePlayer
// (references/testing.md) records what the states asked for instead of moving a body.
using Fsm;
using Xunit;

public class PlayerStatesTests
{
    private const double Frame = 1.0 / 60.0;

    private static (StateMachine<IPlayer> Brain, FakePlayer Player) Start()
    {
        var player = new FakePlayer();
        StateMachine<IPlayer> brain = PlayerBrain.Define().Build(player);
        brain.Start();
        return (brain, player);
    }

    private static void Run(StateMachine<IPlayer> brain, double seconds)
    {
        for (int i = 0; i < (int)System.Math.Round(seconds / Frame); i++)
            brain.Tick(Frame);
    }

    [Fact]
    public void APressDuringTheSwingChainsTheCombo()
    {
        var (brain, player) = Start();
        player.AttackPressed = true;
        Run(brain, 0.15);                    // into the swing, past the active window
        player.AttackPressed = true;
        Run(brain, 0.6);
        Assert.Equal("move>attack>attack>move", brain.Log.Path());
        Assert.False(player.HitboxOn);
    }
}
```

## Gotchas

- **A transition requested in `Enter()` does nothing** → `Enter()` returns nothing on purpose.
  Return the transition from the state's first `Tick()`, or `Send()` an event (it is queued and
  runs right after the current step).
- **Cleanup is skipped when the state is interrupted** (a hitbox stays on after a hit) → the undo
  lives at the end of `Tick()` or in a hit handler. Put it in `Exit()`: it runs on every way out,
  including a dropped push and `Stop()`.
- **A state that never moves keeps the last state's speed** (a hurt player walks on and cancels
  the knockback) → `Velocity` lives on the body and survives the transition; xUnit cannot see it
  (the fake has no velocity). The intent to move lasts one tick: the actor zeroes the velocity the
  states own before `Tick()` (only the horizontal part with gravity; knockback stays on the actor),
  so the body moves only when this tick's state asks. With acceleration, zero the wished velocity
  and steer `Velocity` toward it after `Tick()`.
- **`ERROR: Can't change this state while flushing queries`** (or `Function blocked during in/out
  signal`) when a hit lands → the hurtbox's `area_entered` sent the event at once, so `Exit()` and
  `Enter()` changed shapes, areas or a carried body while Godot was flushing collisions. Store the
  hit in the callback and deliver it at the start of the next tick (Pattern 3).
- **One press triggers two transitions** → two states read the same "just pressed" input. States
  never read `Input`; the actor buffers presses and the state that acts calls `ConsumeX()`. The
  state a transition enters ticks only on the next frame.
- **A buffered press vanishes without doing anything** → the state consumed it before a check
  that said no: `ConsumeInteract() && Nearby == Lever` eats the press when no lever is near.
  Consume last, only when the transition will be tried: `Nearby == Lever && ConsumeInteract()`. A
  guard refuses after the consume, so a dash pressed during its cooldown is lost; keep that when a
  `TransitionBlocked` listener says why, or test the cooldown first to let the press wait.
- **`TransitionBlocked` fires every frame** → an any-state rule's target has a guard that keeps
  refusing. Put that condition in the rule's `when` instead.
- **`dotnet test` says "Test host process crashed"** → a state or the context interface touched a
  Godot type (`GD.Print`, a `Node`). Keep `logic/` free of Godot. `Vector2` and other math structs
  work only if `Fsm.Unit.csproj` references the `GodotSharp` package.
- **`ObjectDisposedException` in a signal handler after a HUD was freed** → it subscribed with `+=`
  to a `StateMachineNode` signal, a plain C# event that Godot does not clean up. Use `Connect()`, or
  pair `+=` in `_EnterTree()` with `-=` in `_ExitTree()`.
- **The machine never moves** → `Mode = Manual` and the actor never calls `Tick()`, `Run()` was
  never called, or the run used the previous build (run `dotnet build` first).
- **The machine keeps running in the pause menu** → the `StateMachineNode` (or a parent) has
  Process Mode `Always`. Leave it `Inherit` or `Pausable`; give the pause menu its own machine.
- **Telemetry or a save file breaks after renaming a state class** → ids come from class names.
  Override `Id` with the old id when renaming.
- **`InvalidCastException`, or GD0402, from a `StateMachine<T> : Node`** → Godot cannot attach a
  generic node script. Keep generics in the core and use the non-generic `StateMachineNode`.
- **`stopped a transition loop` in the log** → states or listeners keep bouncing between each other.
  Read `machine.Log` (or the `StateDebugLabel`) to see the chain; the machine stays usable.
- **`Push` is refused with `suspended`** → the target sits inside a state that an earlier push
  suspended. Pop first, or use `To<T>()`, which exits the suspended states.
- **A state ends when its animation ends, and sometimes never** → looping clips never emit
  `animation_finished`. Time states with `TimeInState`; animation only follows `StateChanged`.

## References

- Read `references/core-semantics.md` for the exact step order, event bubbling, rule priority,
  pushdown edge cases, the loop limit, exceptions, `TryGetEvent`, snapshots and the Mermaid diagram.
- Read `references/godot-layer.md` when wiring the node: signal timing and payloads, listener
  patterns, editor connections to `Fire`, the debug label, pausing, and `FsmTelemetry` with its
  `fsm_transition` and `fsm_summary` events.
- Read `references/testing.md` to set up `tests/Unit` (linked files, no Godot package), fakes,
  frame stepping, coverage from `Metrics`, the engine tests and the CI order.
- Read `references/design-rules.md` before growing a machine: patterns used and rejected,
  adding a state, splitting a god state, ids and versioning, file layout and naming.
- Read `references/migration.md` to move an `enum` + `switch` controller, a boss with a dozen
  states, or `godot-state-machines` node states onto this core.
- `assets/core/` and `assets/godot/` are the templates for step 2; `assets/tests/` holds
  `Fsm.Unit.csproj`, the core's own xUnit suite (`FsmCoreTests.cs`), and the node's engine tests
  (`StateMachineNodeTests.cs` with `SignalLog.cs`).

## Related skills

- `godot-state-machines`: node states and GDScript; the simpler shapes.
- `godot-csharp`: C# scripts, the `.csproj`, `[Signal]` and build errors.
- `godot-csharp-headless-testing`: the `GodotTestRunner.cs` and xUnit setup these tests use.
- `godot-signals-groups`: connection flags, one-shot connections and event buses.
- `godot-telemetry`: the `Telemetry` autoload that `FsmTelemetry` writes through.
- `godot-dev-cycle`: one tested element per iteration; a state is one element.
- `game-ai`: choosing FSM, behaviour tree or utility AI for an enemy.

## Version notes

Last verified 2026-12-22 on Godot 4.8-stable .NET (Linux x86_64), .NET SDK 10.0.405, xUnit 2.9.3.
The core's suite (`FsmCoreTests.cs`), every C# block here and in the references, and the node's
engine tests run in `tests/test_csharp_fsm_core.py`; the core compiles there without any Godot
package.

- Since 4.3 a node script may derive from a generic `Node` base, but the attached script must be a
  closed non-generic class (GD0402 also rejects generic `[GlobalClass]`): hence `StateMachineNode`.
- `[Signal]` parameters must be Variant-compatible (GD0202), so signals carry `StringName` ids and
  the full `TransitionRecord` travels on a C# event. Typed `EmitSignalX()` exists since 4.4.
- `Connect()` to a listener's method is removed when the listener is freed (checked on 4.8).
- Inside `area_entered` (checked on 4.8): the emitting area's own `Monitoring`, any `Monitorable`,
  a shape's `Disabled`, a new area and a reparented body log `ERROR:`; another area's `Monitoring`
  does not. The same changes on the next physics tick log nothing.
- `CurrentState` updating live in the Remote tree was not checked headless.
