# Testing state machines: xUnit without the engine, GodotTestRunner with it (Godot 4.8 .NET)

Contents: two layers · the unit project · a fake actor · more player tests · driving time ·
checking coverage · the engine tests · CI order · proving a test can fail

## Two layers

| What | Where | Runner |
|---|---|---|
| The core (`fsm/core/`) | `FsmCoreTests.cs`, copied from `assets/tests/` | `dotnet test tests/Unit` |
| The states, rules and guards of each actor (`actors/*/logic/`) | `tests/Unit/*Tests.cs` with a fake context | `dotnet test tests/Unit` |
| `StateMachineNode`, signals, editor connections, pausing | `StateMachineNodeTests.cs` + `SignalLog.cs` | `GodotTestRunner.cs` |
| The actor's body: input, `MoveAndSlide()`, hurtboxes | `tests/*Tests.cs` with the real scene | `GodotTestRunner.cs` |

Most tests belong in the first two rows: they run in milliseconds and need no scene.

## The unit project

```
res://fsm/core/*.cs                 copied from assets/core/
res://actors/player/logic/*.cs      IPlayer, events, states, PlayerBrain: no Godot
tests/Unit/Fsm.Unit.csproj          copied from assets/tests/
tests/Unit/FsmCoreTests.cs          copied from assets/tests/
tests/Unit/PlayerStatesTests.cs     SKILL.md Pattern 6 and the tests below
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

When a project's `NuGet.Config` clears nuget.org (an offline Godot feed), give `tests/Unit/` its
own `NuGet.Config` that adds it back: xUnit is not in the editor's feed. If the states need
`Vector2` and other math structs, add `<PackageReference Include="GodotSharp" Version="4.8.0" />`;
anything that calls the engine still crashes the test host.

## A fake actor

```csharp
// tests/Unit/FakePlayer.cs: scripted input and a record of what the states asked for.
public sealed class FakePlayer : IPlayer
{
    public bool HasMoveInput { get; set; }
    public bool AttackPressed { get; set; }
    public bool DashPressed { get; set; }
    public double DashCooldownLeft { get; set; }
    public int Health { get; set; } = 3;
    public bool HitboxOn { get; private set; }

    public bool ConsumeAttack()
    {
        bool pressed = AttackPressed;
        AttackPressed = false;
        return pressed;
    }

    public bool ConsumeDash()
    {
        bool pressed = DashPressed;
        DashPressed = false;
        return pressed;
    }

    public void Walk() { }
    public void BeginDash() => DashCooldownLeft = 0.55;
    public void DashStep() { }
    public void EndDash() { }
    public void SetAttackHitbox(bool on) => HitboxOn = on;
    public void Revive() => Health = 3;
}
```

Fakes stay dumb: properties the test sets and flags the states flip. A fake that computes physics
is a second implementation of the game to keep in sync.

## More player tests

```csharp
// tests/Unit/PlayerRulesTests.cs: guards, hits and death.
using Fsm;
using Xunit;

public class PlayerRulesTests
{
    private const double Frame = 1.0 / 60.0;

    private static (StateMachine<IPlayer> Brain, FakePlayer Player) Start()
    {
        var player = new FakePlayer();
        StateMachine<IPlayer> brain = PlayerBrain.Define().Build(player);
        brain.Start();
        return (brain, player);
    }

    [Fact]
    public void TheDefinitionBuilds() => PlayerBrain.Define().Build(new FakePlayer());

    [Fact]
    public void DashIsRefusedDuringItsCooldown()
    {
        var (brain, player) = Start();
        player.DashCooldownLeft = 0.3;
        player.DashPressed = true;
        brain.Tick(Frame);
        Assert.Equal("move", brain.Current);
        Assert.Equal(1, brain.Metrics.Blocked["cooldown"]);
    }

    [Fact]
    public void AHitMidSwingStillTurnsTheHitboxOff()
    {
        var (brain, player) = Start();
        player.AttackPressed = true;
        brain.Tick(Frame);
        Assert.True(player.HitboxOn);
        player.Health = 2;
        Assert.Equal(SendResult.Transitioned, brain.Send(new Hurt(1)));
        Assert.Equal("hurt", brain.Current);
        Assert.False(player.HitboxOn);       // AttackState.Exit() ran
    }

    [Fact]
    public void TheLastHitKillsOnTheNextTickAndRespawnRevives()
    {
        var (brain, player) = Start();
        player.Health = 0;
        Assert.Equal(SendResult.Unhandled, brain.Send(new Hurt(1)));   // the hit rule wants Health > 0
        brain.Tick(Frame);
        Assert.Equal("dead", brain.Current);
        Assert.Equal(SendResult.Transitioned, brain.Fire("respawn"));
        brain.Tick(Frame);
        Assert.Equal(("move", 3), (brain.Current, player.Health));
    }
}
```

## Driving time

- `Tick(1.0 / 60.0)` in a loop is one second of physics at the default rate. Count ticks with an
  integer loop; adding 1/60 in a `double` loop drifts by a tick at some lengths.
- Timed states compare `TimeInState`, so a test can also jump: `brain.Tick(0.3)` ends a 0.28 s
  attack in one step. The next state still ticks only on the following call.
- Nothing in the core reads a clock, a random generator or `Input`: the same ticks and the same
  fake give the same path every run. Randomness goes through the context (`Ctx.Roll()`), which
  the fake answers with a fixed sequence.

## Checking coverage

`brain.Log.Path()` is the visited path, for one scenario. `brain.Metrics.Edges` counts every
transition taken since `Build()`; after a scripted run, a test can assert that the edges it cares
about were taken, and `brain.ToMermaid()` draws them for a review. `Metrics.Unhandled` lists
events nobody handled, which often means a missing `IHandles<T>`.

## The engine tests

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` and this skill's
`assets/tests/StateMachineNodeTests.cs` and `SignalLog.cs` to `res://tests/`. They check the node
itself. Test each actor's body with its real scene:

```csharp
// tests/PlayerSceneTests.cs: the body, the input buffer and the node together.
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

The second test is one xUnit cannot write: the fake has no velocity, so only the real body shows
a state that keeps the speed of the state before it.

## CI order

```bash
set -euo pipefail
dotnet build --disable-build-servers
dotnet test tests/Unit --disable-build-servers
if grep -rn "using Godot" fsm/core actors/*/logic; then exit 1; fi
godot --headless --path . --import 2>&1 | tee import.log
godot --headless --path . --script res://tests/GodotTestRunner.cs 2>&1 | tee test.log
if grep -E '^[[:space:]]*(SCRIPT ERROR:|ERROR:)' import.log test.log; then exit 1; fi
```

`godot-dev-cycle`'s `run_gate.py` runs the same stages in one command.

## Proving a test can fail

Before trusting a new test, break the thing it checks and watch it fail: delete
`Ctx.SetAttackHitbox(false)` from `AttackState.Exit()` and `AHitMidSwingStillTurnsTheHitboxOff`
must fail; remove the `Guard<DashState>` line and `DashIsRefusedDuringItsCooldown` must fail;
delete `Velocity = Vector2.Zero;` from `Player._PhysicsProcess()` and
`AStateThatNeverMovesLeavesTheBodyStill` must fail.
Restore the code and see it pass. For the core, `FsmCoreTests.cs` already covers the semantics;
run it after any change to `fsm/core/`.
