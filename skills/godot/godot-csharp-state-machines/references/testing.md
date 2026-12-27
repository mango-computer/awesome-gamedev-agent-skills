# Testing state machines: xUnit without the engine, GodotTestRunner with it (Godot 4.8 .NET)

Contents: two layers · the unit project · a first test of the whole player · a simulated body · more player tests · driving time ·
checking coverage · the engine tests · CI order · proving a test can fail · playing it with a bot

## Two layers

| What | Where | Runner |
|---|---|---|
| The core (`fsm/core/`) | `FsmCoreTests.cs`, copied from `assets/tests/` | `dotnet test tests/Unit` |
| Each actor's logic: model, states, rules, `Step()` (`actors/*/logic/`) | `tests/Unit/*Tests.cs`, driving the real core | `dotnet test tests/Unit` |
| `StateMachineNode`, signals, editor connections, pausing | `StateMachineNodeTests.cs` + `SignalLog.cs` | `GodotTestRunner.cs` |
| The actor's coupling: input, measurements, orders applied, `MoveAndSlide()` | `tests/*Tests.cs` with the real scene | `GodotTestRunner.cs` |

Most tests belong in the first two rows: they run in milliseconds and need no scene. With every
rule in the logic, the engine tests only have to prove the coupling: the controls reach the core,
the measurements are right, the orders are applied.

## The unit project

```
res://fsm/core/*.cs                 copied from assets/core/
res://actors/player/logic/*.cs      IO, ids, model, states, PlayerCore (with the composition): no Godot
tests/Unit/Fsm.Unit.csproj          copied from assets/tests/
tests/Unit/FsmCoreTests.cs          copied from assets/tests/
tests/Unit/PlayerCoreTests.cs       the first test below
tests/Unit/PlayerSim.cs             the simulated body below
tests/Unit/.gdignore                empty
```

`Fsm.Unit.csproj` links the files instead of referencing the game project, so the test build
contains only engine-free code and a stray `using Godot` fails the build. The game `.csproj`
must leave the unit tests out:

```xml
<ItemGroup>
  <Compile Remove="tests/Unit/**" />
</ItemGroup>
```

**`dotnet test` says "Test host process crashed"** → a state or the model touched a Godot type
(`GD.Print`, a `Node`, `Godot.Vector2`). Keep `logic/` free of Godot: use `System.Numerics` and
convert in the actor.

When a project's `NuGet.Config` clears nuget.org (an offline Godot feed), give `tests/Unit/` its
own `NuGet.Config` that adds it back: xUnit is not in the editor's feed. The logic uses
`System.Numerics` vectors, so it needs no Godot package; anything that calls the engine would
crash the test host anyway.

## A first test of the whole player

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

## A simulated body

No fake: the test feeds the real `PlayerCore` the way the actor does, and moves a position with the
orders it gets back.

```csharp
// tests/Unit/PlayerSim.cs: plays the body for PlayerCore. Controls, hits and a moved position.
using System.Collections.Generic;
using System.Numerics;

public sealed class PlayerSim
{
    public const double Frame = 1.0 / 60.0;
    public readonly PlayerCore Core = new();
    public readonly List<HitInfo> Hits = new();
    public Vector2 Position;
    public Vector2 Move;
    public PlayerOrders Last;
    private bool _attack;
    private bool _dash;

    public void Attack() => _attack = true;
    public void Dash() => _dash = true;
    public void HitFrom(Vector2 from, int damage = 1) => Hits.Add(new HitInfo(damage, from));

    public PlayerOrders Step()
    {
        Last = Core.Step(new PlayerInput(Move, _attack, _dash), new PlayerSenses(Position, Hits), Frame);
        _attack = _dash = false;
        Hits.Clear();
        Position = Last.Teleport ? Last.TeleportTo : Position + Last.Velocity * (float)Frame;
        return Last;
    }

    public void Run(double seconds)
    {
        for (int i = 0; i < (int)System.Math.Round(seconds / Frame); i++)
            Step();
    }
}
```

The simulation stays small: a position, and a floor when the game has gravity. It exists to close
the loop (orders become the next senses), not to copy the physics engine.

## More player tests

```csharp
// tests/Unit/PlayerRulesTests.cs: rules that used to hide in the actor, tested in milliseconds.
using System.Numerics;
using Fsm;
using Xunit;

public class PlayerRulesTests
{
    [Fact]
    public void TheCompositionStarts() => PlayerComposition.Compose(new PlayerModel()).Start();

    [Fact]
    public void TheDashExistsOnlyWhileUnlockedAndLeavesMidDash()
    {
        var sim = new PlayerSim();
        sim.Dash();
        sim.Step();
        Assert.Equal("move", sim.Core.Brain.Current);       // no dash state yet: the press does nothing
        Assert.True(sim.Core.Unlock(Ability.Dash));
        sim.Dash();
        sim.Step();
        Assert.Equal("dash", sim.Core.Brain.Current);
        Assert.True(sim.Core.Forget(Ability.Dash));          // taken away mid-dash
        Assert.Equal(("move", false), (sim.Core.Brain.Current, sim.Core.Model.Dashing));   // Exit() ran
        Assert.False(sim.Core.Brain.Has(PlayerIds.Dash));
    }

    [Fact]
    public void ADashIgnoresHitsAndItsCooldownRefusesTheNextOne()
    {
        var sim = new PlayerSim();
        sim.Core.Unlock(Ability.Dash);
        sim.Dash();
        sim.Step();
        sim.HitFrom(new Vector2(10f, 0f));
        sim.Step();
        Assert.Equal(("dash", 3), (sim.Core.Brain.Current, sim.Core.Model.Health));
        sim.Run(0.3);
        sim.Dash();
        sim.Step();
        Assert.Equal(("move", 1), (sim.Core.Brain.Current, sim.Core.Brain.Metrics.Blocked["cooldown"]));
    }

    [Fact]
    public void AHitWhileWalkingLeavesOnlyThePushAndTurnsTheHitboxOff()
    {
        var sim = new PlayerSim { Move = Vector2.UnitX };
        sim.Step();                                        // walking
        sim.Attack();
        sim.Step();
        Assert.True(sim.Last.HitboxOn);
        sim.HitFrom(sim.Position + new Vector2(10f, 0f));
        sim.Step();
        Assert.Equal("hurt", sim.Core.Brain.Current);
        Assert.False(sim.Last.HitboxOn);                   // AttackState.Exit() ran
        Assert.Equal(-275f, sim.Last.Velocity.X, 1);        // the push (300, one tick of decay), no walk
    }

    [Fact]
    public void OnlyOneHitCountsDuringTheInvulnerability()
    {
        var sim = new PlayerSim();
        sim.HitFrom(Vector2.Zero);
        sim.Step();
        sim.Run(0.3);
        sim.HitFrom(Vector2.Zero);
        sim.Step();
        Assert.Equal(2, sim.Core.Model.Health);
    }

    [Fact]
    public void ARespawnFiredBetweenStepsTeleportsOnTheNextOne()
    {
        var sim = new PlayerSim { Position = new Vector2(50f, 0f) };
        for (int i = 0; i < 3; i++)
        {
            sim.HitFrom(Vector2.Zero);
            sim.Run(1.0);
        }
        Assert.Equal("dead", sim.Core.Brain.Current);
        Assert.Equal(SendResult.Transitioned, sim.Core.Brain.Fire("respawn"));   // a button, between steps
        sim.Step();
        Assert.True(sim.Last.Teleport && sim.Last.HealthChanged);
        Assert.Equal((Vector2.Zero, 3), (sim.Position, sim.Core.Model.Health));
    }
}
```

## Driving time

- Sixty `Step()` calls of `1.0 / 60.0` are one second at the default physics rate. Count steps
  with an integer loop; adding 1/60 in a `double` loop drifts by a tick at some lengths.
- Timed states ask `Lasted(seconds)`, so a test can also jump: one `Step()` with `dt = 0.3` ends a
  0.28 s attack. The next state still ticks only on the following call. Count the steps a timer
  takes at 1/60 in a test: the plain `TimeInState >= x` is a step late at many lengths.
- Nothing in the logic reads a clock, a random generator or `Input`: the same controls give the
  same path every run. Randomness belongs to the model (`new Random(seed)` passed in), so a test
  picks the seed.

## Checking coverage

`brain.Log.Path()` is the visited path, for one scenario. `brain.Metrics.Edges` counts every
transition taken since the machine was created; after a scripted run, a test can assert that the edges it cares
about were taken, and `brain.ToMermaid()` draws them for a review. `Metrics.Unhandled` lists
events nobody handled, which often means a missing `IHandles<T>`.

## Checking the composition

One test per actor builds the real composition, injects every ability (as the game does at run
time) and asserts what `Describe()` finds: no ambiguous ties, every state reachable, no guard for
an id the machine does not have. It fails when a new state shares a priority with another entry
from the same states, or when a state nobody can reach is added.

```csharp
// tests/Unit/CompositionTests.cs
using System;
using Fsm;
using Xunit;

public class CompositionTests
{
    private static void AssertSound(MachineDescription d)
    {
        Assert.True(d.Ties.Count == 0, "ambiguous ties:\n" + d);       // the table explains the failure
        Assert.True(d.Unreachable.Count == 0, "unreachable:\n" + d);
        Assert.True(d.UnknownIds.Count == 0, "guards or handlers for unknown ids:\n" + d);
    }

    [Fact]
    public void ThePlayerWithEveryAbilityIsSound()
    {
        var core = new PlayerCore();
        foreach (Ability ability in Enum.GetValues<Ability>())
            core.Unlock(ability);                        // as pickups do while the game runs
        AssertSound(core.Brain.Describe());
    }
}
```

## The engine tests

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` and this skill's
`assets/tests/StateMachineNodeTests.cs` and `SignalLog.cs` to `res://tests/`. They check the node
itself. Test each actor's coupling with its real scene:

```csharp
// tests/PlayerSceneTests.cs: the controls, the orders and the node together.
using System.Threading.Tasks;
using Fsm;
using Godot;

public class PlayerSceneTests
{
    private static async Task<Player> Spawn(TestContext t)
    {
        var player = t.Load<PackedScene>("res://actors/player/player.tscn").Instantiate<Player>();
        t.Scratch.AddChild(player);
        await t.PhysicsFrames(2);
        return player;
    }

    [GodotTest]
    public static async Task AnAttackPressReachesTheMachineAndTheHitbox(TestContext t)
    {
        Player player = await Spawn(t);
        Input.ActionPress("attack");
        await t.PhysicsFrames(2);                       // the press is read on the next tick
        Input.ActionRelease("attack");
        t.Equal("attack", player.Brain.Current, "state");
        t.Check(player.GetNode<Area2D>("AttackHitbox").Monitoring, "hitbox on");
        await t.PhysicsFrames(30);
        t.Equal("move>attack>move", player.Brain.Log.Path(), "path");
    }

    [GodotTest]
    public static async Task AStateThatNeverMovesLeavesTheBodyStill(TestContext t)
    {
        Player player = await Spawn(t);
        Input.ActionPress("move_right");
        await t.PhysicsFrames(5);                       // walking right
        Input.ActionPress("attack");                    // swing while still holding right
        await t.PhysicsFrames(2);
        Input.ActionRelease("attack");
        Vector2 start = player.Position;
        await t.PhysicsFrames(5);
        Input.ActionRelease("move_right");
        t.Equal("attack", player.Brain.Current, "state");
        t.Equal(start, player.Position, "AttackState never calls Walk(), so the body stands still");
    }
}
```

xUnit already proves the rule behind the second test (the model resets the wish every step); the
engine test proves the actor applies the orders' velocity on every tick instead of keeping its own.

## CI order

```bash
set -euo pipefail
dotnet build --disable-build-servers
dotnet test tests/Unit --disable-build-servers
if grep -rn "using Godot" fsm/core actors/*/logic; then exit 1; fi
godot --headless --path . --import 2>&1 | tee import.log
godot --headless --path . --fixed-fps 60 --script res://tests/GodotTestRunner.cs 2>&1 | tee test.log
if grep -E '^[[:space:]]*(SCRIPT ERROR:|ERROR:)' import.log test.log; then exit 1; fi
```

`godot-dev-cycle`'s `run_gate.py` runs the same stages in one command. `--fixed-fps 60` runs the
engine tests in game time: the runner waits in frames, so it need not wait for the clock (47 tests
in about 3 s instead of 90).

## Proving a test can fail

Before trusting a new test, break the thing it checks and watch it fail:

| Break this | This test must fail |
|---|---|
| Delete `Ctx.SetAttackHitbox(false)` from `AttackState.Exit()` | `AHitWhileWalkingLeavesOnlyThePushAndTurnsTheHitboxOff` |
| Delete `_wished = Vector2.Zero;` from `PlayerModel.Sense()` | `AHitWhileWalkingLeavesOnlyThePushAndTurnsTheHitboxOff` |
| Remove the `enter.Guard(...)` line from `DashState.Entries()` | `ADashIgnoresHitsAndItsCooldownRefusesTheNextOne` |
| Make `Forget()` return `Brain.Has(...)` instead of removing the state | `TheDashExistsOnlyWhileUnlockedAndLeavesMidDash` |
| Clear `_teleport` in `Sense()` instead of `TakeOrders()` | `ARespawnFiredBetweenStepsTeleportsOnTheNextOne` |
| In `Player._PhysicsProcess()`, set `Velocity` only when the order is not zero | `AStateThatNeverMovesLeavesTheBodyStill` |

Restore the code and see it pass. For the core, `FsmCoreTests.cs` already covers the semantics;
run it after any change to `fsm/core/`.

Kept as a script (each break: a file, the exact code, its replacement, the tests that must fail),
the breaks rot: a later change rewrites the code a break looks for, and the run stops halfway. On
the test bench four of 351 had gone stale (the refusal rule, recording a command, teleporting,
removing an ability). Check every break's code is still there before breaking anything, and list
all the missing ones at once. When you point a stale break at the new code, run it alone and see
its tests fail: one re-pointed at the wrong line (the core's hold lives in the "target already
active" check, not in the result check after it) survived the whole run without a sound.

## Playing it with a bot

Tests check what someone thought of. A seeded bot that plays the real level with real input
(`godot-agent-playtest` has the harness: routes, seeds, reports), with an oracle that checks the
machines at the end of every tick, finds what nobody did. On the test bench it found six faults
that 300 tests missed. The checks that paid off:

- **The machine itself:** each leaf's path is the composition's; no stack where nothing pushes;
  no `LoopAborted`; a `Blocked` record only with the reasons the guards give.
- **Timers:** each timed state's own `TimeInState` stays within its time (time suspended under a
  pushed state does not count), and the exit's `InStateMs` is at most the whole steps that cover
  it.
- **The model's flags against the active state:** dashing ⇔ `dash`, gliding ⇔ `glide` and the
  glider shown, the hands counter ⇔ any state that holds the hands, the crate in the hands ⇔
  `carry`, dead ⇔ no health.
- **The engine:** in `grounded` with no floor for three ticks, or in the air standing on it; each
  state's speed within what its stats allow; the body inside the level and not inside a wall.
- **The world and the interface:** a lever toggles only when its use finishes; each HUD text
  equals the model; with no input for a while, the body settles in `idle`.
- **A replay every few seconds:** the actor's recording, through JSON, in a fresh core, step by
  step against what was seen live. It also checks saving in the middle of an action.

**Every pair of actions in every situation, without the engine.** A bot leaves combinations out
and cannot say which. On the simulated body, a recipe reaches each situation (each state, and
moments inside it: a swing's active window, the coyote time, exhausted, just respawned, armed,
switching); the core is saved there, and each branch continues from the save (so it also checks
saving), takes one action, then another, and settles. The same checks run on every step, plus
"settles in `idle` with no input" and "a saved copy goes on the same". On the test bench, 34
situations × 37 actions (inputs and world events) × 14 seconds took 6 s and found two faults
the bot had not: a refused entry freezing the step, and removing a state before a loaded machine
started. Its reachable transitions, body×arms pairs and state×action pairs are the list the bot's
coverage is measured against.

**A pair only the game reaches is a question, not a fault.** Compare the bot's pairs with the
explorer's both ways. A pair the explorer never makes can be legal: on the test bench the second
swing with the arms still in `firing` was the shotgun's 0.8 s wait between shots, longer than a
swing (firing again still needs free hands, and the guard refused it). The explorer only handed
out the rifle and the pistol; giving the shotgun and a "just fired the shotgun" situation made it
reach the pair. Give the explorer every value whose timing differs (each weapon, each tuning).

Test the oracle the same way as the tests: break one thing at a time on purpose and see it fire.
Expect most early alarms to be the oracle's own (a heal made by code, damage clamped at zero
health, time under a pushed state): tune each rule against real runs before trusting it.
