---
name: godot-csharp-state-machines
description: >
  Godot 4 C# state machines where the machine manages states it does not know: an engine-free
  core (generic StateMachine; states injected by id that declare their own entries, guards and
  priorities; typed events, pushdown and nested states; states added and removed while the game
  runs), a model and a Step(input, senses) per actor, a thin actor that only applies orders, a
  StateMachineNode that emits [Signal]s, an optional stats module (modifiers, timed boosts,
  features), xUnit tests and telemetry. Use when a Godot .NET project
  wants one tested FSM for player, enemies and game flow, abilities or levels that add states at
  run time, player rules tested with dotnet test without the engine, a C# enum and switch
  controller grown into a god class, or state changes sent to animation, HUD and audio through
  signals. Not for GDScript or node-per-state machines (`godot-state-machines`), FSM versus
  behaviour tree (`game-ai`) or AnimationTree graphs (`godot-animation`).
---

# Godot C# State Machines (4.x .NET)

Every rule of an actor lives in plain C#; the node keeps only the coupling. The machine only
manages: it knows no state class. Each state is injected with `Add(id, state)` and declares its
own entries, so a new state, or an ability a pickup grants mid-game, touches no other state.
Layers: the engine-free core; the actor's logic (model, states, the composition that injects
them, a `Step()` from controls and measurements to orders); the actor node, which applies the
orders; a `StateMachineNode` that turns transitions into signals. `dotnet test` runs all but the
node without the engine. Targets **Godot 4.8 .NET** with **.NET 10**; read the `.csproj` first.

## When to use

- Player, enemies, a boss, game flow or menus should share one machine, unit-tested in
  milliseconds with their rules (buffers, cooldowns, health), without scenes or fakes.
- A C# controller grew an `enum State` plus a `switch`, with cleanup scattered through
  `SetState()` and hit handlers, timers per state, and states nobody can test.
- Abilities, levels or pickups add states or timed modifiers while the game runs (a double jump,
  a speed boost for 10 s, an enemy put to sleep from a debug button).
- Animation, HUD, audio and telemetry must follow states and stats through signals.

**Not this skill:** GDScript, or node states edited in the scene tree → `godot-state-machines` (with
a C# twin); three to five tightly coupled states stay an `enum` + `switch` (its Pattern 1). FSM
versus behaviour tree → `game-ai`; which clip plays and how it blends → `godot-animation`.

## Workflow

1. **Write the transition table first:** from, cause, to, then group the rows by their target:
   each group becomes that state's entries. Mark the exits every state shares (death → an entry
   from any state), the interruptions that must return where they were (stun, pause → a pushed
   entry), the states that share exits (Grounded with Idle and Run → a composite state) and the
   states that come and go (abilities).
2. **Copy the templates** (paths relative to this skill): `assets/core/` to `res://fsm/core/`,
   `assets/godot/StateMachineNode.cs` (plus `StateDebugLabel.cs`, and `FsmTelemetry.cs` only with
   `godot-telemetry`) to `res://fsm/godot/`, all in `namespace Fsm`.
3. **Write the actor's IO and model** in its `logic/` folder, with no Godot types (vectors from
   `System.Numerics`): input, senses, orders (Pattern 1) and the model, which holds everything
   that crosses states and the orders states give, which only change data (Pattern 2).
4. **One class per state**, in `logic/` too. `Entries()` says how it is entered and its `Exits()`,
   `Enter()` sets up, `Exit()` undoes (on every way out), `Tick()` and `Handle()` return the next.
   States name other states only by id constants, and only states that always exist; they never
   read `Input`.
5. **One composition and one core per actor:** the composition injects every state with its id
   and parent; `PlayerCore.Step(input, senses, dt)` senses, turns measurements into events, ticks
   the machine and returns the orders; abilities come and go through the core (Pattern 4).
6. **Make the actor a thin coupling:** read, measure, `Step()`, apply, `MoveAndSlide()` once;
   physics callbacks only record. `_Ready()` calls `StateMachineNode.Run(core.Brain)` with
   `Mode = Manual` (Pattern 5).
7. **Connect listeners with `Connect()`**, and wire editor signals or data commands to
   `StateMachineNode.Fire(name)`.
8. **Test first:** a failing xUnit test that drives the core (Pattern 7), then the state or rule.
9. **Check before you finish:** `dotnet build` exits 0; `dotnet test tests/Unit` prints
   `Failed: 0`, a composition test included (`Describe()`: no ties, nothing unreachable);
   `grep -rn "using Godot" fsm/core actors/*/logic` prints nothing;
   `godot --headless --path . --fixed-fps 60 --script res://tests/GodotTestRunner.cs` prints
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

    private double _attackBuffer, _dashBuffer;
    private Vector2 _move, _wished;          // _wished: what this tick's state asked for
    private bool _teleport, _healthChanged;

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
    public void Revive() => (Health, _teleport, _healthChanged) = (MaxHealth, true, true);

    /// <summary>Start of a step: controls, buffers, timers. The intent to move lasts one tick.</summary>
    internal void Sense(in PlayerInput input, in PlayerSenses senses, double dt)
    {
        _move = input.Move;
        Position = senses.Position;
        _attackBuffer = input.Attack ? BufferTime : Countdown(_attackBuffer, dt);
        _dashBuffer = input.Dash ? BufferTime : Countdown(_dashBuffer, dt);
        DashCooldownLeft = Countdown(DashCooldownLeft, dt);
        InvulnerableLeft = Countdown(InvulnerableLeft, dt);
        _wished = Vector2.Zero;
    }

    // 0 on the step the time is up: subtracting steps rounds, and Max(left - dt, 0) lingers a step.
    private static double Countdown(double left, double dt) => left - dt > 1e-9 ? left - dt : 0.0;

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

### 3. States bring their own entries

```csharp
// actors/player/logic/PlayerStates.cs (one file per state in a real project)
using Fsm;

/// <summary>The ids the states are injected under. Constants: a typo does not compile.</summary>
public static class PlayerIds
{
    public const string Move = "move", Attack = "attack", Dash = "dash", Hurt = "hurt", Dead = "dead";
}

public sealed class MoveState : State<PlayerModel>
{
    public override Next Tick(double dt)
    {
        if (Ctx.HasMoveInput)
            Ctx.Walk();                      // no Walk() this tick: the body stands still
        return Stay;
    }
}

public sealed class AttackState : State<PlayerModel>
{
    private bool _comboQueued;

    // How to get here; MoveState does not know it. Attack 20 beats dash 10 in the same tick.
    protected override void Entries(StateEntries<PlayerModel> enter) =>
        enter.From(PlayerIds.Move).When(p => p.ConsumeAttack()).Priority(20);

    public override void Enter(in TransitionRecord t)
    {
        _comboQueued = false;                // per-visit data starts over on every entry
        Ctx.SetAttackHitbox(true);
    }

    public override Next Tick(double dt)
    {
        if (Lasted(0.12))                    // the active window is over (Lasted: TimeInState, rounding allowed)
        {
            Ctx.SetAttackHitbox(false);
            _comboQueued |= Ctx.ConsumeAttack();
        }
        if (!Lasted(0.28))
            return Stay;
        return _comboQueued ? Restart() : Done;   // Done: back to the initial state
    }

    public override void Exit(in TransitionRecord t) => Ctx.SetAttackHitbox(false);   // also when hit mid-swing
}

/// <summary>An ability: only in the machine after PlayerCore.Unlock().</summary>
public sealed class DashState : State<PlayerModel>
{
    protected override void Entries(StateEntries<PlayerModel> enter)
    {
        enter.From(PlayerIds.Move).When(p => p.ConsumeDash()).Priority(10);
        enter.Guard(p => p.DashCooldownLeft <= 0.0, "cooldown");
    }

    public override void Enter(in TransitionRecord t) => Ctx.BeginDash();

    public override Next Tick(double dt)
    {
        Ctx.DashStep();
        return Lasted(0.18) ? Done : Stay;
    }

    public override void Exit(in TransitionRecord t) => Ctx.EndDash();
}

public sealed class HurtState : State<PlayerModel>
{
    protected override void Entries(StateEntries<PlayerModel> enter) =>
        enter.FromAny().On<Hurt>((p, hit) => p.Health > 0).Because("hit");

    public override void Enter(in TransitionRecord t)
    {
        if (TryGetEvent(out Hurt hit))           // the event that caused this transition
            Ctx.Push(hit.Push);
    }

    public override Next Tick(double dt) => Lasted(0.22) ? Done : Stay;
}

public sealed class DeadState : State<PlayerModel>, IHandles<Respawned>
{
    protected override void Entries(StateEntries<PlayerModel> enter)
    {
        enter.FromAny().When(p => p.Health <= 0).Because("hp_zero").Priority(100);   // checked first, holds
        enter.Exits(PlayerIds.Move);                 // where its own To() may lead
    }

    public Next Handle(in Respawned e) => To(PlayerIds.Move, "respawn");

    public override void Exit(in TransitionRecord t) => Ctx.Revive();   // or hp_zero sends it straight back
}
```

Entries run before the states tick, highest `Priority()` first; the first one that holds decides
or, if its state is already active, keeps the machine there. A state leaves only toward states
that always exist and lists them in `Exits()`; the strict machine refuses an undeclared `To()`
(`undeclared`), and `Start()` checks every id (`references/core-semantics.md`).

### 4. The composition and the core

```csharp
// actors/player/logic/PlayerCore.cs: the only list of the player's states, and the player without Godot.
using System;
using System.Collections.Generic;
using System.Numerics;
using Fsm;

public enum Ability { Dash }

public static class PlayerComposition
{
    /// <summary>What each ability injects: its id and a new state. One row per ability.</summary>
    public static readonly Dictionary<Ability, (string Id, Func<State<PlayerModel>> Make)> Abilities = new()
    {
        [Ability.Dash] = (PlayerIds.Dash, () => new DashState()),
    };

    public static StateMachine<PlayerModel> Compose(PlayerModel model)
    {
        var brain = new StateMachine<PlayerModel>("player", model);
        brain.Add(PlayerIds.Move, new MoveState());       // the first one added is the initial state
        brain.Add(PlayerIds.Attack, new AttackState());
        brain.Add(PlayerIds.Hurt, new HurtState());
        brain.Add(PlayerIds.Dead, new DeadState());
        brain.Trigger("respawn", new Respawned());
        return brain;
    }
}

/// <summary>The whole player without Godot: one Step() per physics tick.</summary>
public sealed class PlayerCore
{
    public PlayerCore() => Brain = PlayerComposition.Compose(Model);

    public PlayerModel Model { get; } = new();
    public StateMachine<PlayerModel> Brain { get; }

    /// <summary>A pickup grants an ability: its state joins the machine. False if it was there.</summary>
    public bool Unlock(Ability ability)
    {
        var (id, make) = PlayerComposition.Abilities[ability];
        if (Brain.Has(id))
            return false;
        Brain.Add(id, make());
        return true;
    }

    /// <summary>Takes it away; in use, the machine leaves it for the initial state.</summary>
    public bool Forget(Ability ability) => Brain.Remove(PlayerComposition.Abilities[ability].Id);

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

`Add(id, state, parent: "grounded")` nests a state; the first one of each level is its initial
state unless another says `initial: true`. `Start()` checks every reference at once; while it runs,
each `Add()`/`Remove()` is checked on the spot, between steps only (`references/core-semantics.md`).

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
    private StateMachineNode _machine;
    private Area2D _hitbox;

    public StateMachine<PlayerModel> Brain => _core.Brain;
    public int Health => _core.Model.Health;

    /// <summary>A pickup calls this; the rule (already owned?) is the core's.</summary>
    public bool Unlock(Ability ability) => _core.Unlock(ability);

    public override void _Ready()
    {
        _core.Model.RespawnPoint = ToNumerics(GlobalPosition);
        _hitbox = GetNode<Area2D>("AttackHitbox");
        _machine = GetNode<StateMachineNode>("StateMachine");   // Mode = Manual: Step() ticks it
        _machine.Run(_core.Brain);
        GetNode<Area2D>("Hurtbox").AreaEntered += OnHurtboxEntered;
    }

    public override void _PhysicsProcess(double delta)
    {
        using StateMachineNode.HoldScope hold = _machine.Hold();   // its signals come out after MoveAndSlide()
        Vector2 move = Input.GetVector("move_left", "move_right", "move_up", "move_down");
        var input = new PlayerInput(ToNumerics(move), Input.IsActionJustPressed("attack"),
            Input.IsActionJustPressed("dash"));
        PlayerOrders orders = _core.Step(input, new PlayerSenses(ToNumerics(GlobalPosition), _hits), delta);
        _hits.Clear();                               // in a finally in a real game (godot-layer.md)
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

The node is the hub. Listeners `Connect()` to `StateChanged` (play the clip named like the state)
or `TransitionBlocked` (say "Dash not ready"); triggers call `Fire("respawn")` or `Send(new HealFound(2))`,
and a pickup is used up only if a state handled it. `godot-layer.md` and `stats-and-modifiers.md` show both.

### 7. Unit test of the whole player, without the engine

A test builds the real `PlayerCore`, feeds it controls and senses as the actor would, and checks
the orders, the model and `Brain.Log.Path()`: no fake and no Godot package. The first one (a combo
chained by a press during the swing) and a small simulated body are in `references/testing.md`.

## Gotchas

- **A transition requested in `Enter()` does nothing** → `Enter()` returns nothing on purpose.
  Return the transition from the state's first `Tick()`, or `Send()` an event (it is queued and
  runs right after the current step).
- **Cleanup is skipped when the state is interrupted** (a hitbox stays on after a hit) → the undo
  lives at the end of `Tick()` or in a hit handler. Put it in `Exit()`: it runs on every way out,
  including a dropped push and `Stop()`.
- **One press triggers two transitions** → two states read the same "just pressed" input. The
  model buffers presses and the entry that acts consumes it in its condition; the first true
  entry decides, so no later one sees the press.
- **Two states take turns every tick** (idle, crouch, idle, crouch) → two entries from the same
  source are both true and each fires while the other is active. Give the more specific one a
  higher `Priority()`: while it holds, it keeps the machine in its state.
- **A state that never moves keeps the last state's speed** (a hurt player walks on) → the wish
  survived the transition. The model resets it in `Sense()`: the body moves only when this
  tick's state asks. The state a transition enters ticks only on the next call, so a moving state
  also applies its velocity in `Enter()`; in the air, keep momentum as model data.
- **A respawn or another order given between ticks never happens** (`Fire("respawn")` from a
  button) → the orders were cleared at the start of the next `Step()`. Keep one-off orders as
  pending flags in the model and clear them only when `Step()` hands them out (`TakeOrders()`).
- **A buffered press vanishes without doing anything** → the entry consumed it before a check
  that said no: `When(p => p.ConsumeInteract() && p.Nearby == Lever)` eats the press when no
  lever is near. Consume last: `When(p => p.Nearby == Lever && p.ConsumeInteract())`. A guard
  refuses after the consume, so a dash pressed in its cooldown is lost (the next entry decides);
  keep that when a listener says why, or test the cooldown in `When()` to let the press wait.

## References

- `references/core-semantics.md`: how a step runs (entries, priority and holding, events, adding
  and removing while running, pushdown, the loop limit, exceptions, snapshots, refusals).
- `references/godot-layer.md`: signal timing, listeners, a body you can swap, editor connections
  to `Fire`, the debug label, pausing, `FsmTelemetry` (`fsm_transition`, `fsm_summary`), gotchas.
- `references/testing.md`: `tests/Unit` without Godot, the first player test, a simulated body,
  coverage from `Metrics`, the engine tests and the CI order.
- `references/design-rules.md`: patterns used and rejected, adding a state or an ability, two
  machines on one model, a family of states, ids and saves, file layout.
- `references/migration.md`: from an `enum` + `switch`, a boss with a dozen states, or node states.
- `references/stats-and-modifiers.md`: speed, health, stamina and any stat with modifiers that
  states own, timed boosts, function decorators, features by id, signals (`assets/stats/`).
- `assets/`: the templates (`core/`, `godot/`, `stats/`) and the suites in `tests/`.

## Related skills

- `godot-state-machines`: node states and GDScript; the simpler shapes.
- `godot-csharp`: C# scripts, the `.csproj`, `[Signal]` and build errors.
- `godot-csharp-headless-testing`: the `GodotTestRunner.cs` and xUnit setup these tests use.
- `godot-signals-groups`: connection flags, one-shot connections and event buses.
- `godot-telemetry`: the `Telemetry` autoload that `FsmTelemetry` writes through.
- `godot-dev-cycle`: one tested element per iteration; a state is one element.
- `game-ai`: choosing FSM, behaviour tree or utility AI for an enemy.
- `rpg`: the stat formulas and numbers the stats module computes.

## Version notes

Last verified 2026-12-25 on Godot 4.8-stable .NET, .NET SDK 10.0.405, xUnit 2.9.3: the test module
runs the core and stats suites, every C# block here and in the references, and the engine tests;
a 3D test bench ran them under 227 xUnit, 87 engine tests, 351 mutations, 14 h of bot play and 24 M explored steps. Godot facts: `references/godot-layer.md`.
