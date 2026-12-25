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
| `enum State { Normal, Attack, Dash, Hurt, Dead }` and a `switch` in `_PhysicsProcess` | one class per state, injected with `Add(id, state)`; `Tick()` returns the next |
| `StartAttack()`, `StartDash()` called before setting the state | `Enter()` |
| cleanup in `SetState()` (`if (CurrentState == State.Dash) restore the mask`) and in hit handlers (`AttackHitbox.Active = false`) | `Exit()`, which runs on every way out |
| `_stateTime` reset by hand | `TimeInState`, compared with `Lasted(seconds)` |
| `CurrentState = State.X` written from helpers all over the class | the entry of `XState` (`From(...).When(...)`), or `return To(Ids.X)` from one place |
| a stun handled in the base class before the AI runs, its timers frozen meanwhile | StunnedState's entry with `.Push()`: the AI state is suspended with its time frozen, then resumed |
| `if (DialogueManager.Instance.IsBusy()) return;` inside a state | a sense the actor fills (`DialogueBusy`), read from the model in an entry, a guard or the state |
| `GD.RandRange` inside a state | a `Random` in the model; a test passes a seed |
| timers, buffers and health kept as fields of the controller | model data, counted down in `Sense()` |
| a dialogue command string (`"boss_fight"`) calling a method on the boss | `Fire("boss_fight")` with `Trigger("boss_fight", new StartFight())` |
| tests that read `enemy.CurrentState == Enemy.State.Sleep` | `machine.Current == "sleep"` or `machine.Log.Path()` |

## A boss with a dozen states

An eleven-case `switch` in one 300-line class usually hides two levels: sleeping or at peace
versus fighting, and inside the fight a cycle of chase, wind-up, attack and recovery. The fight
composite gathers the states that share exits; a stagger pushes a stun inside the fight, so the
attack it interrupted resumes with its timer where it stopped. A charge that crashes into a wall
enters the same stun plainly, and with nothing to resume it goes back to the chase. The cycle's
own steps return `To(id)`; the entries carry what comes from outside (the fight starting, peace,
the stun).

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
public readonly record struct Crashed;         // sent by the core when the body hit a wall

public static class BossIds
{
    public const string Dormant = "dormant", Fight = "fight", Chase = "chase", Windup = "windup",
        Charge = "charge", Recover = "recover", Stunned = "stunned", Peace = "peace";
}

public sealed class DormantState : State<BossModel>
{
}

/// <summary>The fight composite: entered on StartFight, left as a whole on MadePeace.</summary>
public sealed class FightState : State<BossModel>
{
    protected override void Entries(StateEntries<BossModel> enter) =>
        enter.From(BossIds.Dormant).On<StartFight>();
}

public sealed class ChaseState : State<BossModel>
{
    protected override void Entries(StateEntries<BossModel> enter) => enter.Exits(BossIds.Windup);

    public override Next Tick(double dt)
    {
        Ctx.ChasePlayer();
        double delay = Ctx.Enraged ? 0.9 : 1.5;
        return Lasted(delay) && Ctx.PlayerNear ? To(BossIds.Windup) : Stay;
    }
}

public sealed class WindupState : State<BossModel>
{
    protected override void Entries(StateEntries<BossModel> enter) => enter.Exits(BossIds.Charge);

    public override void Enter(in TransitionRecord t) => Ctx.Halt();

    public override Next Tick(double dt) => Lasted(0.6) ? To(BossIds.Charge) : Stay;
}

public sealed class ChargeState : State<BossModel>
{
    protected override void Entries(StateEntries<BossModel> enter) => enter.Exits(BossIds.Recover);

    public override void Enter(in TransitionRecord t) => Ctx.BeginCharge();

    public override void Suspend() => Ctx.Halt();          // stunned mid-charge: stop, keep the timer

    public override Next Tick(double dt)
    {
        Ctx.ChargeStep();
        return Lasted(1.2) ? To(BossIds.Recover) : Stay;
    }
}

public sealed class RecoverState : State<BossModel>
{
    protected override void Entries(StateEntries<BossModel> enter) => enter.Exits(BossIds.Chase);

    public override void Enter(in TransitionRecord t) => Ctx.Halt();

    public override Next Tick(double dt) => Lasted(0.6) ? To(BossIds.Chase) : Stay;
}

/// <summary>Pushed by a stagger (resume the interrupted state) or entered from a crash (chase again).</summary>
public sealed class StunnedState : State<BossModel>
{
    private bool _pushed;

    protected override void Entries(StateEntries<BossModel> enter)
    {
        enter.From(BossIds.Charge).On<Crashed>().Priority(10);   // the charge is over: nothing to resume
        enter.From(BossIds.Fight).On<Staggered>().Push();
        enter.Exits(BossIds.Chase);
    }

    public override void Enter(in TransitionRecord t)
    {
        _pushed = t.Kind == TransitionKind.Push;
        Ctx.Halt();
    }

    public override Next Tick(double dt)
    {
        if (!Lasted(0.5))
            return Stay;
        return _pushed ? Pop() : To(BossIds.Chase);
    }
}

public sealed class PeaceState : State<BossModel>
{
    protected override void Entries(StateEntries<BossModel> enter) =>
        enter.From(BossIds.Fight).On<MadePeace>();

    public override void Enter(in TransitionRecord t) => Ctx.Halt();
}

public static class BossComposition
{
    public static StateMachine<BossModel> Compose(BossModel model)
    {
        var boss = new StateMachine<BossModel>("boss", model);
        boss.Add(BossIds.Dormant, new DormantState());
        boss.Add(BossIds.Fight, new FightState());
        boss.Add(BossIds.Chase, new ChaseState(), parent: BossIds.Fight);
        boss.Add(BossIds.Windup, new WindupState(), parent: BossIds.Fight);
        boss.Add(BossIds.Charge, new ChargeState(), parent: BossIds.Fight);
        boss.Add(BossIds.Recover, new RecoverState(), parent: BossIds.Fight);
        boss.Add(BossIds.Stunned, new StunnedState(), parent: BossIds.Fight);
        boss.Add(BossIds.Peace, new PeaceState());
        boss.Trigger("boss_fight", new StartFight());
        boss.Trigger("boss_peace", new MadePeace());
        return boss;
    }
}
```

A stagger while dormant or at peace matches no entry and no handler, so it is simply
`Unhandled`. Making peace during a stun leaves the pushed `StunnedState`, so the suspended
`ChargeState` exits too. A `BossCore.Step()` like the player's sets `PlayerNear` and `Enraged`
from the body's senses, sends `Crashed` when the body reports a wall, and turns `Move` into a
velocity; the boss node only measures and applies.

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
        StateMachine<BossModel> boss = BossComposition.Compose(model);
        boss.Start();
        boss.Fire("boss_fight");
        Run(boss, 2.2);                                    // chase 1.5 s, wind up 0.6 s
        Assert.Equal("fight/charge", boss.CurrentPath);
        Run(boss, 0.5);
        double charged = boss.Get<ChargeState>(BossIds.Charge).TimeInState;
        boss.Send(new Staggered());
        Assert.Equal(("stunned", 1), (boss.Current, boss.StackDepth));
        Run(boss, 0.3);
        Assert.Equal(charged, boss.Get<ChargeState>(BossIds.Charge).TimeInState);   // frozen while stunned
        Run(boss, 0.3);
        Assert.Equal("charge", boss.Current);              // resumed, not restarted
        Assert.Equal((1, BossMove.Charge), (model.Charges, model.Move));
        Assert.True(boss.Get<ChargeState>(BossIds.Charge).TimeInState > charged);
        boss.Fire("boss_peace");
        Assert.Equal("peace", boss.Current);
    }

    [Fact]
    public void ACrashStunsWithoutAPushAndTheChaseStartsAgain()
    {
        StateMachine<BossModel> boss = BossComposition.Compose(new BossModel { PlayerNear = true });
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
| `State : Node`, one child node per state | `State<TContext>`, a plain class injected with `Add(id, state)`; no node per state |
| `[Export] InitialState` | the first `Add()` of each level, or `initial: true` |
| `PhysicsUpdate(delta)` returning a `State` node | `Tick(dt)` returning a `Next` (`To(id)`, `Done`) |
| `HandleInput(InputEvent)` | the actor reads the controls into a `PlayerInput`; the model buffers them |
| `TransitionTo(state, force)` called from outside | `Send(event)`, `Fire(name)` or the target's entry |
| `Locked` for cutscenes | a scripted state injected while the cutscene lasts, or a guard |
| `StackStateMachine.Push()` / `PopState()` | `Push(id)` or an entry with `.Push()` / `Pop()`, with `Suspend()` and `Resume()` |
| a nested `StateMachine` inside a Grounded state | `Add(id, state, parent: "grounded")` |
| `StateChanged(State from, State to)` | `StateChanged(StringName from, StringName to, StringName cause)` |
| `check_state_machine.gd` | `Add()` and `Start()` validation, and `FsmCoreTests.cs` |

Keep the node states if designers edit them in the scene tree or the project is mostly GDScript.

## From a hand-made generic core

Projects often grow their own `StateMachine<TOwner>` with `Add(state)`, string events and global
transitions. The concepts map one to one:

| Hand-made | This core |
|---|---|
| `machine.Add(new PatrolState())` on a live machine | `Add("patrol", new PatrolState())`, also on a live machine, checked on the spot |
| `Send("heard", position)` with an `object` payload | `Send(new Heard(position))`, a typed struct, handled through `IHandles<Heard>` or an `On<Heard>()` entry |
| `AddGlobal<DeadState>(() => hp <= 0)` | DeadState's own `enter.FromAny().When(e => e.Health <= 0)` |
| `Force<StunnedState>()` from a hit handler | `Send(new Staggered())` with StunnedState's `enter.FromAny().On<Staggered>().Push()` |
| `Changed` C# event with state objects | `Transitioned` with records, plus signals on `StateMachineNode` |
| a state that holds the owner `Node` | a state that sees only `Ctx`, the model, with no Godot in it |
