---
name: godot-csharp-state-machines
description: >
  Godot 4 C# state machines with all the logic outside the node: an engine-free core (generic
  StateMachine, one class per state, typed events, guards, any-state rules, pushdown and nested
  states, a validating builder), a model and a Step(input, senses) per actor, and a thin actor
  that only applies orders, plus a StateMachineNode that emits [Signal]s, xUnit tests and
  telemetry. Use when a Godot .NET project wants one tested FSM for player, enemies and game
  flow, player rules tested with dotnet test without the engine, a C# enum and switch controller
  grown into a god class, or state changes sent to animation, HUD and audio through signals. Not
  for GDScript or node-per-state machines (`godot-state-machines`), FSM versus behaviour tree
  (`game-ai`) or AnimationTree graphs (`godot-animation`).
---

# Godot C# State Machines (4.x .NET)

Put every rule of an actor in plain C# and keep only the coupling in the node. Three layers: the
engine-free core (`State`, `StateMachine`, builder, log, metrics); the actor's logic, also free of
Godot (a model, its states and a `Step()` that turns controls and measurements into orders); and
the actor node, which reads, applies the orders and moves. A `StateMachineNode` turns every
transition into Godot signals. `dotnet test` runs everything but the node without the engine. Targets **Godot 4.8 .NET** with **.NET 10**; read
the `.csproj` first and keep an older project on its own toolchain.

## When to use

- Several actors (player, enemies, a boss, game flow, menus) should share one tested machine.
- Transitions and the rules around them (buffers, cooldowns, invulnerability, health) must be
  unit-tested in milliseconds, without scenes or fakes.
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
3. **Write the actor's IO and model** in its `logic/` folder, with no Godot types (vectors come
   from `System.Numerics`): `PlayerInput` (controls this tick), `PlayerSenses` (what the body
   measured, hits recorded by physics callbacks), `PlayerOrders` (what the body must do) and
   `PlayerModel`, the context of every state. The model holds everything that crosses states
   (health, cooldowns, buffers, facing, push) and the orders states give (`Walk()`,
   `BeginDash()`), which only change data.
4. **One class per state**, in `logic/` too. `Enter()` sets up, `Exit()` undoes (it runs on every
   way out), `Tick()` and `Handle()` return the next state. States never read `Input`.
5. **One director and one core per actor:** `PlayerBrain.Define()` lists states, rules, guards
   and triggers; `PlayerCore.Step(input, senses, dt)` senses (buffers, timers, the intent to move
   reset), turns measurements into events (hits that count, landing), ticks the machine and
   returns the orders. The game and the tests use the same two classes.
6. **Make the actor a thin coupling.** Its `_PhysicsProcess()` reads the controls, measures,
   calls `Step()`, applies the orders and calls `MoveAndSlide()` once. Physics callbacks only
   record (a list of hits passed in the next senses). In `_Ready()` call
   `StateMachineNode.Run(core.Brain)` with `Mode = Manual`, so the node emits the signals and
   `Step()` ticks.
7. **Connect listeners with `Connect()`**, and wire editor signals or data commands to
   `StateMachineNode.Fire(name)`.
8. **Test first:** a failing xUnit test that drives the core (Pattern 7), then the state or rule.
9. **Check before you finish:** `dotnet build` exits 0; `dotnet test tests/Unit` prints
   `Failed: 0`; `grep -rn "using Godot" fsm/core actors/*/logic` prints nothing;
   `godot --headless --path . --script res://tests/GodotTestRunner.cs` prints
   `Results: N passed, 0 failed`; the run log has no `ERROR:` (a loop logs
   `stopped a transition loop`).

## Patterns

### 1. Input, senses and orders

```csharp
// actors/player/logic/PlayerIO.cs: what the body reads and measures, and what it must do.
using System.Collections.Generic;
using System.Numerics;

public readonly record struct PlayerInput(Vector2 Move, bool Attack, bool Dash);    // pressed this tick
public readonly record struct HitInfo(int Damage, Vector2 From);                   // recorded by the hurtbox
public readonly record struct PlayerSenses(Vector2 Position, IReadOnlyList<HitInfo> Hits);

// What the body must do this tick; Teleport and HealthChanged go out once.
public readonly record struct PlayerOrders(
    Vector2 Velocity, bool HitboxOn, bool Dashing, bool Teleport, Vector2 TeleportTo, bool HealthChanged);

public readonly record struct Hurt(int Damage, Vector2 Push);
public readonly record struct Respawned;
```

### 2. The model: everything that crosses states

```csharp
// actors/player/logic/PlayerModel.cs: the player without Godot, and the context of every state.
// The states' orders only change data; PlayerCore turns the data into PlayerOrders.
using System;
using System.Numerics;

public sealed class PlayerModel
{
    public const float WalkSpeed = 160f, DashSpeed = 470f, PushSpeed = 300f, PushDecay = 1500f;
    public const double BufferTime = 0.15, DashCooldown = 0.55, InvulnerableTime = 0.8;
    public const int MaxHealth = 3;

    private double _attackBuffer;
    private double _dashBuffer;
    private Vector2 _move;
    private Vector2 _wished;                 // what this tick's state asked for
    private bool _teleport;
    private bool _healthChanged;

    public int Health { get; private set; } = MaxHealth;
    public double DashCooldownLeft { get; private set; }
    public double InvulnerableLeft { get; private set; }
    public bool Dashing { get; private set; }
    public bool HitboxOn { get; private set; }
    public Vector2 Facing { get; private set; } = Vector2.UnitX;
    public Vector2 Knockback { get; private set; }
    public Vector2 Position { get; private set; }
    public Vector2 RespawnPoint { get; set; }
    public bool HasMoveInput => _move != Vector2.Zero;

    public bool ConsumeAttack() => Consume(ref _attackBuffer);
    public bool ConsumeDash() => Consume(ref _dashBuffer);

    public void Walk()
    {
        Facing = Vector2.Normalize(_move);
        _wished = _move * WalkSpeed;
    }

    public void BeginDash()
    {
        Dashing = true;
        DashCooldownLeft = DashCooldown;
    }

    public void DashStep() => _wished = Facing * DashSpeed;
    public void EndDash() => Dashing = false;
    public void SetAttackHitbox(bool on) => HitboxOn = on;
    public void Push(Vector2 direction) => Knockback = direction * PushSpeed;

    public void Revive()
    {
        Health = MaxHealth;
        _teleport = _healthChanged = true;
    }

    /// <summary>Start of a step: controls, buffers, timers. The intent to move lasts one tick.</summary>
    internal void Sense(in PlayerInput input, in PlayerSenses senses, double dt)
    {
        _move = input.Move;
        Position = senses.Position;
        _attackBuffer = input.Attack ? BufferTime : Math.Max(_attackBuffer - dt, 0.0);
        _dashBuffer = input.Dash ? BufferTime : Math.Max(_dashBuffer - dt, 0.0);
        DashCooldownLeft = Math.Max(DashCooldownLeft - dt, 0.0);
        InvulnerableLeft = Math.Max(InvulnerableLeft - dt, 0.0);
        _wished = Vector2.Zero;
    }

    /// <summary>A hit that counts lowers Health and returns the push direction; null if it does not count.</summary>
    internal Vector2? TakeHit(in HitInfo hit)
    {
        if (Health <= 0 || Dashing || InvulnerableLeft > 0.0)
            return null;
        Health = Math.Max(Health - hit.Damage, 0);
        InvulnerableLeft = InvulnerableTime;
        _healthChanged = true;
        Vector2 away = Position - hit.From;
        return away == Vector2.Zero ? -Facing : Vector2.Normalize(away);
    }

    /// <summary>End of a step: the orders for the body. One-off orders given since the last step go out once.</summary>
    internal PlayerOrders TakeOrders(double dt)
    {
        float push = Math.Max(Knockback.Length() - PushDecay * (float)dt, 0f);
        Knockback = Knockback == Vector2.Zero ? Vector2.Zero : Vector2.Normalize(Knockback) * push;
        var orders = new PlayerOrders(_wished + Knockback, HitboxOn, Dashing, _teleport, RespawnPoint, _healthChanged);
        _teleport = _healthChanged = false;
        return orders;
    }

    private static bool Consume(ref double buffer)
    {
        bool pressed = buffer > 0.0;
        buffer = 0.0;
        return pressed;
    }
}
```

### 3. One class per state

```csharp
// actors/player/logic/PlayerStates.cs (one file per state in a real project)
using Fsm;

public sealed class MoveState : State<PlayerModel>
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

public sealed class AttackState : State<PlayerModel>
{
    private bool _comboQueued;

    public override void Enter(in TransitionRecord t)
    {
        _comboQueued = false;                // per-visit data starts over on every entry
        Ctx.SetAttackHitbox(true);
    }

    public override Next Tick(double dt)
    {
        if (TimeInState >= 0.12)             // the active window is over
        {
            Ctx.SetAttackHitbox(false);
            _comboQueued |= Ctx.ConsumeAttack();
        }
        if (TimeInState < 0.28)
            return Stay;
        return _comboQueued ? Restart() : To<MoveState>();
    }

    public override void Exit(in TransitionRecord t) => Ctx.SetAttackHitbox(false);   // also when hit mid-swing
}

public sealed class DashState : State<PlayerModel>
{
    public override void Enter(in TransitionRecord t) => Ctx.BeginDash();

    public override Next Tick(double dt)
    {
        Ctx.DashStep();
        return TimeInState >= 0.18 ? To<MoveState>() : Stay;
    }

    public override void Exit(in TransitionRecord t) => Ctx.EndDash();
}

public sealed class HurtState : State<PlayerModel>
{
    private double _stagger;

    public override void Enter(in TransitionRecord t)
    {
        TryGetEvent(out Hurt hit);
        Ctx.Push(hit.Push);
        _stagger = hit.Damage >= 2 ? 0.4 : 0.22;   // heavy hits stagger longer
    }

    public override Next Tick(double dt) => TimeInState >= _stagger ? To<MoveState>() : Stay;
}

public sealed class DeadState : State<PlayerModel>, IHandles<Respawned>
{
    public Next Handle(in Respawned e) => To<MoveState>();

    public override void Exit(in TransitionRecord t) => Ctx.Revive();   // or hp_zero sends it straight back
}
```

### 4. The director and the core

```csharp
// actors/player/logic/PlayerBrain.cs and PlayerCore.cs
using Fsm;
using System.Numerics;

public static class PlayerBrain
{
    public static StateMachineBuilder<PlayerModel> Define() => new StateMachineBuilder<PlayerModel>("player")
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

/// <summary>The whole player without Godot: one Step() per physics tick.</summary>
public sealed class PlayerCore
{
    public PlayerCore() => Brain = PlayerBrain.Define().Build(Model);

    public PlayerModel Model { get; } = new();
    public StateMachine<PlayerModel> Brain { get; }

    public PlayerOrders Step(in PlayerInput input, in PlayerSenses senses, double dt)
    {
        if (!Brain.Running)
            Brain.Start();
        Model.Sense(in input, in senses, dt);
        foreach (HitInfo hit in senses.Hits)
        {
            if (Model.TakeHit(in hit) is Vector2 push)
                Brain.Send(new Hurt(hit.Damage, push));   // Health is already lower: hp_zero decides
        }
        Brain.Tick(dt);
        return Model.TakeOrders(dt);
    }
}
```

`Build()` creates new states each time and lists every configuration problem at once. Ids come
from class names (`DashState` → `"dash"`); signals, logs and telemetry carry them.

### 5. The actor: only the coupling

```csharp
// actors/player/Player.cs: reads, measures, steps, applies, moves. It decides nothing.
using System.Collections.Generic;
using Fsm;
using Godot;
using NVector2 = System.Numerics.Vector2;

public partial class Player : CharacterBody2D
{
    [Signal] public delegate void HealthChangedEventHandler(int health);

    private readonly PlayerCore _core = new();
    private readonly List<HitInfo> _hits = new();
    private Area2D _hitbox;

    public StateMachine<PlayerModel> Brain => _core.Brain;
    public int Health => _core.Model.Health;

    public override void _Ready()
    {
        _core.Model.RespawnPoint = ToNumerics(GlobalPosition);
        _hitbox = GetNode<Area2D>("AttackHitbox");
        GetNode<StateMachineNode>("StateMachine").Run(_core.Brain);   // Mode = Manual: Step() ticks it
        GetNode<Area2D>("Hurtbox").AreaEntered += OnHurtboxEntered;
    }

    public override void _PhysicsProcess(double delta)
    {
        Vector2 move = Input.GetVector("move_left", "move_right", "move_up", "move_down");
        var input = new PlayerInput(ToNumerics(move), Input.IsActionJustPressed("attack"),
            Input.IsActionJustPressed("dash"));
        PlayerOrders orders = _core.Step(input, new PlayerSenses(ToNumerics(GlobalPosition), _hits), delta);
        _hits.Clear();
        if (orders.Teleport)
            GlobalPosition = ToGodot(orders.TeleportTo);
        Velocity = ToGodot(orders.Velocity);
        _hitbox.SetDeferred(Area2D.PropertyName.Monitoring, orders.HitboxOn);
        SetCollisionMaskValue(3, !orders.Dashing);   // pass through enemies (layer 3) while dashing
        if (orders.HealthChanged)
            EmitSignalHealthChanged(Health);
        MoveAndSlide();
    }

    // A physics callback only records; PlayerCore applies the rules in the next Step().
    private void OnHurtboxEntered(Area2D attacker) => _hits.Add(new HitInfo(1, ToNumerics(attacker.GlobalPosition)));

    private static NVector2 ToNumerics(Vector2 v) => new(v.X, v.Y);

    private static Vector2 ToGodot(NVector2 v) => new(v.X, v.Y);
}
```

Everything the body does is reading, measuring and applying; a rule in it (a timer, a health
check, "if dashing, ignore the hit") belongs in the model, where xUnit can test it.

### 6. Signals out

Listeners `Connect()` to the node's `StateChanged` (play the clip named like the state) or
`TransitionBlocked` (say "Dash not ready" on `cooldown`); editor signals and data commands call
`Fire("respawn")`. `references/godot-layer.md` has the listeners and the editor connection.

### 7. Unit test of the whole player, without the engine

```csharp
// tests/Unit/PlayerCoreTests.cs: no Godot package and no fake; the test plays the body.
using System.Collections.Generic;
using System.Numerics;
using Xunit;

public class PlayerCoreTests
{
    private static PlayerOrders Step(PlayerCore core, bool attack = false) => core.Step(
        new PlayerInput(Vector2.Zero, attack, false), new PlayerSenses(Vector2.Zero, new List<HitInfo>()), 1.0 / 60.0);

    [Fact]
    public void APressDuringTheSwingChainsTheCombo()
    {
        var core = new PlayerCore();
        Step(core, attack: true);
        for (int i = 0; i < 9; i++)
            Step(core);                      // past the active window
        Step(core, attack: true);
        PlayerOrders last = default;
        for (int i = 0; i < 36; i++)
            last = Step(core);
        Assert.Equal("move>attack>attack>move", core.Brain.Log.Path());
        Assert.False(last.HitboxOn);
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
  the push) → the wished velocity survived the transition. The model resets it in `Sense()`, so
  the body moves only when this tick's state asks.
- **`ERROR: Can't change this state while flushing queries`** (or `Function blocked during in/out
  signal`) when a hit lands → the hurtbox's `area_entered` sent the event at once, so `Exit()` and
  `Enter()` changed shapes, areas or a carried body while Godot was flushing collisions. The
  callback only records the hit; the next `Step()` delivers it (Pattern 5).
- **One press triggers two transitions** → two states read the same "just pressed" input. The
  model buffers presses and the state that acts calls `ConsumeX()`. The state a transition enters
  ticks only on the next frame.
- **A respawn or another order given between ticks never happens** (`Fire("respawn")` from a
  button) → the orders were cleared at the start of the next `Step()`. Keep one-off orders as
  pending flags in the model and clear them only when `Step()` hands them out (`TakeOrders()`).
- **A rule crept into the actor** (a cooldown timer, "ignore hits while dashing") → it cannot be
  unit-tested there. Move it into the model and pass the actor's measurement in the senses.
- **A buffered press vanishes without doing anything** → the state consumed it before a check
  that said no: `ConsumeInteract() && Nearby == Lever` eats the press when no lever is near.
  Consume last, only when the transition will be tried: `Nearby == Lever && ConsumeInteract()`. A
  guard refuses after the consume, so a dash pressed during its cooldown is lost; keep that when a
  `TransitionBlocked` listener says why, or test the cooldown first to let the press wait.
- **`TransitionBlocked` fires every frame** → an any-state rule's target has a guard that keeps
  refusing. Put that condition in the rule's `when` instead.
- **`dotnet test` says "Test host process crashed"** → a state or the model touched a Godot type
  (`GD.Print`, a `Node`, `Godot.Vector2`). Keep `logic/` free of Godot: use `System.Numerics` and
  convert in the actor.
- **`ObjectDisposedException` in a signal handler after a HUD was freed** → it subscribed with `+=`
  to a `StateMachineNode` signal, a plain C# event that Godot does not clean up. Use `Connect()`, or
  pair `+=` in `_EnterTree()` with `-=` in `_ExitTree()`.
- **The machine never moves, or the node emits nothing** → the actor never calls `Step()`,
  `Run(core.Brain)` was never called, or the run used the previous build (`dotnet build` first).
- **A state ends when its animation ends, and sometimes never** → looping clips never emit
  `animation_finished`. Time states with `TimeInState`; animation only follows `StateChanged`.

## References

- Read `references/core-semantics.md` for how a step runs: the exact step order, event bubbling, rule priority,
  pushdown edge cases, the loop limit, exceptions, `TryGetEvent`, snapshots and the Mermaid diagram.
- Read `references/godot-layer.md` when wiring the node: signal timing and payloads, listener
  patterns, editor connections to `Fire`, the debug label, pausing, and `FsmTelemetry` with its
  `fsm_transition` and `fsm_summary` events.
- Read `references/testing.md` to set up `tests/Unit` (linked files, no Godot package), a small
  simulated body for longer sequences, coverage from `Metrics`, the engine tests and the CI order.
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

Last verified 2026-12-22 on Godot 4.8-stable .NET (Linux x86_64), .NET SDK 10.0.405, xUnit 2.9.3:
`tests/test_csharp_fsm_core.py` runs the core's suite, every C# block here and in the references
(the logic without any Godot package) and the node's engine tests.

- Since 4.3 a node script may derive from a generic `Node` base, but the attached script must be a
  closed non-generic class (GD0402 also rejects generic `[GlobalClass]`): hence `StateMachineNode`.
- `[Signal]` parameters must be Variant-compatible (GD0202), so signals carry `StringName` ids and
  the full `TransitionRecord` travels on a C# event. Typed `EmitSignalX()` exists since 4.4.
- `Connect()` to a listener's method is removed when the listener is freed (checked on 4.8).
- Inside `area_entered` (4.8): changing `Monitorable`, a shape's `Disabled`, adding an area or
  reparenting a body logs `ERROR:`; the same change in the next tick does not.
- `CurrentState` updating live in the Remote tree was not checked headless.
