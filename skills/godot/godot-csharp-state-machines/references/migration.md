# Migrating to the core: enum controllers, god-state bosses, node states

Contents: the order of work · from an enum and a switch · a boss with a dozen states · testing the
boss · from godot-state-machines node states · from a hand-made generic core

## The order of work

1. **Pin today's behaviour first.** Write engine tests for what the actor does now (attack,
   dash, getting hit, dying) with the real scene; they must pass before and after.
2. **Extract the model and the IO.** List every field, node, singleton, `Input` call and random
   call the state code touches. Each becomes model data (`Health`, a cooldown), an input or
   sense field the actor fills (`Move`, `OnFloor`, `DialogueBusy`), or an order the actor applies
   (velocity, hitbox on). What is left in the actor is reading, measuring and applying.
3. **Move one state at a time** into `logic/`, with an xUnit test per transition. The old
   `switch` can call into the new machine for the states already moved.
4. **Delete the enum** when the last state moved, and point tests and listeners at ids.

## From an enum and a switch

| In the enum controller | In the core |
|---|---|
| `enum State { Normal, Attack, Dash, Hurt, Dead }` and a `switch` in `_PhysicsProcess` | one class per state; `Tick()` returns the next |
| `StartAttack()`, `StartDash()` called before setting the state | `Enter()` |
| cleanup in `SetState()` (`if (CurrentState == State.Dash) restore the mask`) and in hit handlers (`AttackHitbox.Active = false`) | `Exit()`, which runs on every way out |
| `_stateTime` reset by hand | `TimeInState` |
| `CurrentState = State.X` written from helpers all over the class | `return To<XState>()` from one place |
| a stun handled in the base class before the AI runs, its timers frozen meanwhile | `Push<StunnedState>()`: the AI state is suspended with its time frozen, then resumed |
| `if (DialogueManager.Instance.IsBusy()) return;` inside a state | a sense the actor fills (`DialogueBusy`), read from the model in a rule, a guard or the state |
| `GD.RandRange` inside a state | a `Random` in the model; a test passes a seed |
| timers, buffers and health kept as fields of the controller | model data, counted down in `Sense()` |
| a dialogue command string (`"boss_fight"`) calling a method on the boss | `Fire("boss_fight")` with `Trigger<StartFight>("boss_fight")` |
| tests that read `enemy.CurrentState == Enemy.State.Sleep` | `machine.Current == "sleep"` or `machine.Log.Path()` |

## A boss with a dozen states

An eleven-case `switch` in one 300-line class usually hides two levels: sleeping or at peace
versus fighting, and inside the fight a cycle of chase, wind-up, attack and recovery. The fight
composite owns the exits all fight states share; a stagger pushes a stun inside the fight, so the
attack it interrupted resumes with its timer where it stopped. A charge that crashes into a wall
enters the same stun with a plain `To`, and with nothing to resume it goes back to the chase.

```csharp
// actors/boss/logic/BossLogic.cs (one file per type in a real project)
using Fsm;

public enum BossMove
{
    Stand,
    Chase,
    Charge,
}

/// <summary>The boss without Godot. Its core sets the senses; the states set the move.</summary>
public sealed class BossModel
{
    public bool PlayerNear { get; set; }
    public bool Enraged { get; set; }                  // a phase is data, not more states
    public BossMove Move { get; private set; }
    public int Charges { get; private set; }

    public void ChasePlayer() => Move = BossMove.Chase;
    public void Halt() => Move = BossMove.Stand;
    public void ChargeStep() => Move = BossMove.Charge;

    public void BeginCharge()
    {
        Charges++;
        Move = BossMove.Charge;
    }
}

public readonly record struct StartFight;
public readonly record struct MadePeace;
public readonly record struct Staggered;       // a heavy hit landed
public readonly record struct Crashed;         // sent by the body after MoveAndSlide() hit a wall

public sealed class DormantState : State<BossModel>, IHandles<StartFight>
{
    public Next Handle(in StartFight e) => To<FightState>();
}

/// <summary>Exits shared by every fight state, written once.</summary>
public sealed class FightState : State<BossModel>, IHandles<MadePeace>, IHandles<Staggered>
{
    public Next Handle(in MadePeace e) => To<PeaceState>();

    public Next Handle(in Staggered e) => Push<StunnedState>();
}

public sealed class ChaseState : State<BossModel>
{
    public override Next Tick(double dt)
    {
        Ctx.ChasePlayer();
        double delay = Ctx.Enraged ? 0.9 : 1.5;
        return TimeInState >= delay && Ctx.PlayerNear ? To<WindupState>() : Stay;
    }
}

public sealed class WindupState : State<BossModel>
{
    public override void Enter(in TransitionRecord t) => Ctx.Halt();

    public override Next Tick(double dt) => TimeInState >= 0.6 ? To<ChargeState>() : Stay;
}

public sealed class ChargeState : State<BossModel>, IHandles<Crashed>
{
    public override void Enter(in TransitionRecord t) => Ctx.BeginCharge();

    public override void Suspend() => Ctx.Halt();          // stunned mid-charge: stop, keep the timer

    public override Next Tick(double dt)
    {
        Ctx.ChargeStep();
        return TimeInState >= 1.2 ? To<RecoverState>() : Stay;
    }

    public Next Handle(in Crashed e) => To<StunnedState>();   // the charge is over: nothing to resume
}

public sealed class RecoverState : State<BossModel>
{
    public override void Enter(in TransitionRecord t) => Ctx.Halt();

    public override Next Tick(double dt) => TimeInState >= 0.6 ? To<ChaseState>() : Stay;
}

/// <summary>Pushed by a stagger (resume the interrupted state) or entered from a crash (chase again).</summary>
public sealed class StunnedState : State<BossModel>
{
    private bool _pushed;

    public override void Enter(in TransitionRecord t)
    {
        _pushed = t.Kind == TransitionKind.Push;
        Ctx.Halt();
    }

    public override Next Tick(double dt)
    {
        if (TimeInState < 0.5)
            return Stay;
        return _pushed ? Pop() : To<ChaseState>();
    }
}

public sealed class PeaceState : State<BossModel>
{
    public override void Enter(in TransitionRecord t) => Ctx.Halt();
}

public static class BossBrain
{
    public static StateMachineBuilder<BossModel> Define() => new StateMachineBuilder<BossModel>("boss")
        .Add<DormantState>()
        .Add<FightState>(fight => fight
            .Add<ChaseState>()
            .Add<WindupState>()
            .Add<ChargeState>()
            .Add<RecoverState>()
            .Add<StunnedState>()
            .Initial<ChaseState>())
        .Add<PeaceState>()
        .Trigger<StartFight>("boss_fight")
        .Trigger<MadePeace>("boss_peace")
        .Initial<DormantState>();
}
```

`Staggered` reaches `FightState` because no child handles it; while dormant or at peace nobody
does, so it is simply `Unhandled`. Making peace during a stun leaves the pushed `StunnedState`,
so the suspended `ChargeState` exits too. A `BossCore.Step()` like the player's sets
`PlayerNear` and `Enraged` from the body's senses and turns `Move` into a velocity; the boss node
only measures and applies.

## Testing the boss

```csharp
// tests/Unit/BossTests.cs: the real model, no fake.
using Fsm;
using Xunit;

public class BossTests
{
    private static void Run(StateMachine<BossModel> boss, double seconds)
    {
        for (int i = 0; i < (int)System.Math.Round(seconds * 60.0); i++)
            boss.Tick(1.0 / 60.0);
    }

    [Fact]
    public void AStaggerFreezesTheChargeAndItResumes()
    {
        var model = new BossModel { PlayerNear = true };
        StateMachine<BossModel> boss = BossBrain.Define().Build(model);
        boss.Start();
        boss.Fire("boss_fight");
        Run(boss, 2.2);                                    // chase 1.5 s, wind up 0.6 s
        Assert.Equal("fight/charge", boss.CurrentPath);
        Run(boss, 0.5);
        double charged = boss.Get<ChargeState>().TimeInState;
        boss.Send(new Staggered());
        Assert.Equal(("stunned", 1), (boss.Current, boss.StackDepth));
        Run(boss, 0.3);
        Assert.Equal(charged, boss.Get<ChargeState>().TimeInState);   // frozen while stunned
        Run(boss, 0.3);
        Assert.Equal("charge", boss.Current);              // resumed, not restarted
        Assert.Equal((1, BossMove.Charge), (model.Charges, model.Move));
        Assert.True(boss.Get<ChargeState>().TimeInState > charged);
        boss.Fire("boss_peace");
        Assert.Equal("peace", boss.Current);
    }

    [Fact]
    public void ACrashStunsWithoutAPushAndTheChaseStartsAgain()
    {
        StateMachine<BossModel> boss = BossBrain.Define().Build(new BossModel { PlayerNear = true });
        boss.Start();
        boss.Fire("boss_fight");
        Run(boss, 2.2);
        Assert.Equal(SendResult.Transitioned, boss.Send(new Crashed()));
        Assert.Equal(("stunned", 0), (boss.Current, boss.StackDepth));
        Run(boss, 0.6);
        Assert.Equal("chase", boss.Current);
        Assert.False(boss.Metrics.Blocked.ContainsKey("empty_stack"));
    }
}
```

## From godot-state-machines node states

| `godot-state-machines` (C# templates) | This core |
|---|---|
| `State : Node`, one child node per state | `State<TContext>`, a plain class; no node per state |
| `[Export] InitialState` | `.Initial<T>()` per level |
| `PhysicsUpdate(delta)` returning a `State` node | `Tick(dt)` returning a `Next` |
| `HandleInput(InputEvent)` | the actor reads the controls into a `PlayerInput`; the model buffers them |
| `TransitionTo(state, force)` called from outside | `Send(event)`, `Fire(name)` or an any-state rule |
| `Locked` for cutscenes | an any-state rule into a scripted state, or a guard |
| `StackStateMachine.Push()` / `PopState()` | `Push<T>()` / `Pop()`, with `Suspend()` and `Resume()` |
| a nested `StateMachine` inside a Grounded state | `Add<GroundedState>(children => ...)` |
| `StateChanged(State from, State to)` | `StateChanged(StringName from, StringName to, StringName cause)` |
| `check_state_machine.gd` | `Build()` validation and `FsmCoreTests.cs` |

Keep the node states if designers edit them in the scene tree or the project is mostly GDScript.

## From a hand-made generic core

Projects often grow their own `StateMachine<TOwner>` with `Add(state)`, string events and global
transitions. The concepts map one to one:

| Hand-made | This core |
|---|---|
| `machine.Add(new PatrolState())` on a live machine | `.Add<PatrolState>()` in a director; the built machine cannot change |
| `Send("heard", position)` with an `object` payload | `Send(new Heard(position))`, a typed struct handled through `IHandles<Heard>` |
| `AddGlobal<DeadState>(() => hp <= 0)` | `AnyState<DeadState>(e => e.Health <= 0, "hp_zero")` |
| `Force<StunnedState>()` from a hit handler | `Send(new Staggered())` with `AnyStateOn<Staggered, StunnedState>(..., push: true)` |
| `Changed` C# event with state objects | `Transitioned` with records, plus signals on `StateMachineNode` |
| a state that holds the owner `Node` | a state that sees only `Ctx`, the model, with no Godot in it |
