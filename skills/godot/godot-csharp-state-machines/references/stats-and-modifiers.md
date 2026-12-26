# Stats and modifiers beside the machine

Contents: why a separate module · the value of a stat · what owns a modifier · a runner with
stats · testing the stats · the machine as the hub · objects as triggers · bars that listen ·
saving the sheet · telemetry · C# and decorators · gotchas

`assets/stats/` is an optional module that sits next to the machine, not inside it: copy
`assets/stats/core/*.cs` to `res://stats/core/` (no Godot, `namespace GameStats`) and
`assets/stats/godot/StateMachineNode.Stats.cs` (plus `StatsTelemetry.cs` with `godot-telemetry`) to
`res://stats/godot/`. `assets/tests/StatSheetTests.cs` is its xUnit suite. Its formula follows the
`rpg` skill (base plus a modifier stack, removed by source), which owns the numbers.

## Why a separate module

The machine manages states; a `StatSheet` holds numbers. The model owns one sheet, the states
read it and put modifiers on it, and the core flushes it once per step. Enemies use the same
module without touching the machine, and a machine without stats needs none of it.

| Piece | What it is |
|---|---|
| `StatSheet` | stats (`Add(id, base, min, max)`) and pools with a current value and a max stat `{id}_max` (`AddPool(id, max)`), by id |
| `Modifier` | id, stat, kind, value, seconds (0 = until removed), source, HUD label |
| `StatFeature<TContext>` | an optional part injected by id: its stats, a rule per step, its modifiers (`StatFeatures.Add/Remove`) |
| `StatMetrics` | times applied and seconds in effect per modifier, lowest value and times emptied per pool |
| `StateMachineNode.Stats.cs` | a partial part of the machine's node: re-emits the sheet's changes as its signals |
| `StatsTelemetry` | writes the changes to `godot-telemetry` from under the machine's node |

## The value of a stat

`(base + flats) × (1 + percents) × each (1 + more)`, then each `Decorate` function in the order
applied, then the stat's `[min, max]`.

| Kind | Example | Value |
|---|---|---|
| `Flat` | protection +1 | added to the base |
| `Percent` | boots +50% and a song +20% | summed, then ×1.7 once |
| `More` | running ×1.7 (`0.7`), crouching ×0.45 (`-0.55`) | each multiplies on its own |
| `Decorate` | carrying: `v => MathF.Min(v, 2.7f)` | a function that wraps the value |

Applying a modifier whose id is already there replaces it and restarts its time: a second speed
pickup refreshes the boost instead of stacking it. Give two modifiers different ids to stack them.

## What owns a modifier

| Owner | Adds it | Removes it |
|---|---|---|
| A state (running, crouching, carrying) | `Enter()`, with `Source: Id` | `Exit()`: `Stats.RemoveSource(Id)`, on every way out |
| A pickup (speed, strength, protection) | the core, between steps (`Stats.Apply(...)`) | `Tick()` when its seconds run out |
| A feature (panic from low sanity) | its `Tick()` rule, with `Source: Id` | its rule, or `Uninstall()` when the feature leaves |
| Equipment, a level | the composition, with `Source: "level"` | `RemoveSource("level")` |

A state that owns its modifier needs no cleanup anywhere else: a hit that cuts a run short exits
`run`, and the speed is back to base in the same step.

## A runner with stats

```csharp
// actors/runner/logic/Runner.cs: a small actor with stats, state-owned modifiers, boosts and a feature.
using System;
using Fsm;
using GameStats;

public static class RunnerStats
{
    public const string Speed = "speed", Protection = "protection", Health = "health", Stamina = "stamina";
    public const string Sanity = "sanity", Panic = "panic";
}

public sealed class RunnerModel
{
    public RunnerModel()
    {
        Stats.Add(RunnerStats.Speed, 4.5f, min: 0f);      // always there
        Stats.Add(RunnerStats.Protection, 0f, min: 0f);
        Stats.AddPool(RunnerStats.Health, 5f);
        Stats.AddPool(RunnerStats.Stamina, 100f);
        Features = new StatFeatures<RunnerModel>(Stats, this);
    }

    public StatSheet Stats { get; } = new();
    public StatFeatures<RunnerModel> Features { get; }
    public bool SprintHeld { get; set; }
    public bool Carrying { get; set; }
    public bool Threatened { get; set; }
    public bool Exhausted { get; private set; }
    public bool CanSprint => SprintHeld && !Exhausted && Stats.Current(RunnerStats.Stamina) > 0f;

    public void SpendStamina(float amount)
    {
        Stats.Drain(RunnerStats.Stamina, amount);
        Exhausted |= Stats.Current(RunnerStats.Stamina) <= 0f;
    }

    /// <summary>Not running: stamina comes back; empty, it waits for 30 before running again.</summary>
    public void Rest(double dt)
    {
        Stats.Restore(RunnerStats.Stamina, 25f * (float)dt);
        if (Exhausted && Stats.Current(RunnerStats.Stamina) >= 30f)
            Exhausted = false;
    }

    /// <summary>Protection takes points off; a hit it stops completely does nothing.</summary>
    public int TakeHit(int damage)
    {
        int taken = Math.Max(damage - (int)MathF.Round(Stats[RunnerStats.Protection]), 0);
        Stats.Drain(RunnerStats.Health, taken);
        return taken;
    }
}

public sealed class WalkState : State<RunnerModel>
{
}

public sealed class RunState : State<RunnerModel>
{
    private static readonly Modifier Running = new("run", RunnerStats.Speed, ModifierKind.More, 0.7f, Source: "run");

    protected override void Entries(StateEntries<RunnerModel> enter) =>
        enter.From("walk").When(m => m.CanSprint && !m.Carrying);

    public override void Enter(in TransitionRecord t) => Ctx.Stats.Apply(Running);

    public override Next Tick(double dt)
    {
        Ctx.SpendStamina(20f * (float)dt);
        return Ctx.CanSprint ? Stay : Done;
    }

    public override void Exit(in TransitionRecord t) => Ctx.Stats.RemoveSource(Id);
}

/// <summary>A crate in the arms caps the speed: a decorator, so a speed boost does not lift it.</summary>
public sealed class CarryState : State<RunnerModel>
{
    private static readonly Modifier Cap = Modifier.Decorate("carry", RunnerStats.Speed, v => MathF.Min(v, 2.7f), source: "carry");

    protected override void Entries(StateEntries<RunnerModel> enter) =>
        enter.From("walk", "run").When(m => m.Carrying).Priority(10);

    public override void Enter(in TransitionRecord t) => Ctx.Stats.Apply(Cap);

    public override Next Tick(double dt) => Ctx.Carrying ? Stay : Done;

    public override void Exit(in TransitionRecord t) => Ctx.Stats.RemoveSource(Id);
}

/// <summary>An optional stat: sanity drains near danger; below 30 panic slows, above 50 it leaves.</summary>
public sealed class SanityFeature : StatFeature<RunnerModel>
{
    private static readonly Modifier Panic = new(RunnerStats.Panic, RunnerStats.Speed, ModifierKind.More, -0.3f,
        Source: RunnerStats.Sanity, Label: "Panic");

    public override string Id => RunnerStats.Sanity;

    public override void Install(StatSheet stats) => stats.AddPool(RunnerStats.Sanity, 100f);

    public override void Tick(RunnerModel runner, StatSheet stats, double dt)
    {
        if (runner.Threatened)
            stats.Drain(RunnerStats.Sanity, 12f * (float)dt);
        else
            stats.Restore(RunnerStats.Sanity, 6f * (float)dt);
        float sanity = stats.Current(RunnerStats.Sanity);
        if (sanity < 30f && !stats.IsActive(RunnerStats.Panic))
            stats.Apply(Panic);
        else if (sanity >= 50f)
            stats.Remove(RunnerStats.Panic);
    }

    public override void Uninstall(StatSheet stats)
    {
        base.Uninstall(stats);
        stats.Unregister(RunnerStats.Sanity);
    }
}

public static class RunnerBoosts
{
    public static Modifier Speed(double seconds = 10.0) =>
        new("boost_speed", RunnerStats.Speed, ModifierKind.Percent, 0.5f, seconds, "pickup", "Speed");

    public static Modifier Protection(double seconds = 10.0) =>
        new("boost_protection", RunnerStats.Protection, ModifierKind.Flat, 1f, seconds, "pickup", "Protection");
}

/// <summary>One Step() per tick: expire boosts, rest, feature rules, the machine, then one report.</summary>
public sealed class RunnerCore
{
    public RunnerCore()
    {
        Model.Features.Add(new SanityFeature());
        Brain = new StateMachine<RunnerModel>("runner", Model);
        Brain.Add("walk", new WalkState());
        Brain.Add("run", new RunState());
        Brain.Add("carry", new CarryState());
    }

    public RunnerModel Model { get; } = new();
    public StateMachine<RunnerModel> Brain { get; }

    public float Step(double dt)
    {
        if (!Brain.Running)
            Brain.Start();
        Model.Stats.Tick(dt);
        if (!Brain.IsIn("run"))
            Model.Rest(dt);
        Model.Features.Tick(dt);
        Brain.Tick(dt);
        Model.Stats.Flush();                         // the machine's node emits its stats signals here, once
        return Model.Stats[RunnerStats.Speed];
    }
}
```

## Testing the stats

```csharp
// tests/Unit/RunnerTests.cs: stats, modifiers and features through the real core.
using System.Linq;
using GameStats;
using Xunit;

public class RunnerTests
{
    private static float Run(RunnerCore core, double seconds)
    {
        float speed = 0f;
        for (int i = 0; i < (int)System.Math.Round(seconds * 60.0); i++)
            speed = core.Step(1.0 / 60.0);
        return speed;
    }

    [Fact]
    public void ABoostCombinesWithTheRunAndExpires()
    {
        var core = new RunnerCore();
        core.Model.Stats.Apply(RunnerBoosts.Speed(seconds: 1.0));
        core.Model.SprintHeld = true;
        Assert.Equal(4.5f * 1.5f * 1.7f, Run(core, 0.5), 2);
        Assert.Equal(4.5f * 1.7f, Run(core, 1.0), 2);
        Assert.Equal(1, core.Model.Stats.Metrics.Applied("boost_speed"));
    }

    [Fact]
    public void AnEmptyStaminaStopsTheRunUntilItIsBackAt30()
    {
        var core = new RunnerCore();
        core.Model.SprintHeld = true;
        Run(core, 5.2);
        Assert.Equal(("walk", 4.5f), (core.Brain.Current, core.Model.Stats[RunnerStats.Speed]));
        Run(core, 1.0);
        Assert.Equal("walk", core.Brain.Current);
        Run(core, 0.3);
        Assert.Equal("run", core.Brain.Current);
    }

    [Fact]
    public void CarryingCapsTheSpeedEvenWithABoost()
    {
        var core = new RunnerCore();
        core.Model.Stats.Apply(RunnerBoosts.Speed());
        core.Model.Carrying = true;
        Assert.Equal(2.7f, Run(core, 0.1), 3);
        core.Model.Carrying = false;
        Assert.Equal(6.75f, Run(core, 0.1), 3);
    }

    [Fact]
    public void ProtectionStopsWeakHits()
    {
        var core = new RunnerCore();
        core.Model.Stats.Apply(RunnerBoosts.Protection());
        Assert.Equal((0, 2), (core.Model.TakeHit(1), core.Model.TakeHit(3)));
        Assert.Equal(3f, core.Model.Stats.Current(RunnerStats.Health));
    }

    [Fact]
    public void SanityPanicsNearDangerAndTheFeatureCanLeave()
    {
        var core = new RunnerCore();
        core.Model.Threatened = true;
        Assert.Equal(4.5f * 0.7f, Run(core, 6.0), 2);
        Assert.Equal("Panic", core.Model.Stats.Active.Single(a => a.Modifier.Id == RunnerStats.Panic).Modifier.Label);
        Assert.True(core.Model.Features.Remove(RunnerStats.Sanity));
        Assert.Equal((false, 4.5f), (core.Model.Stats.Has(RunnerStats.Sanity), Run(core, 0.1)));
    }
}
```

`StatSheetTests.cs` covers the sheet itself: the formula, ranges, decorators, expiry and refresh,
removal by source, pools, one report per flush, `Unregister`, features, metrics and no allocation
per step.

## The machine as the hub

Listeners and triggers talk to one node: the actor's `StateMachineNode`. Copying
`StateMachineNode.Stats.cs` adds the stats signals to it (a partial class; the node's own file has
two extension points for it), and the actor calls `machine.RunStats(core.Model.Stats)` in
`_Ready()` next to `machine.Run(core.Brain)`. Every `Flush()` (once per `Step()`) emits, in order
(held with the transitions until the actor's tick ends, `godot-layer.md`):

| Signal | Payload | When |
|---|---|---|
| `ModifierRemoved(id, stat, reason)` | ids, `expired`, `removed` or `replaced` | a modifier left |
| `StatRemoved(id)` | id | a feature took its stat or pool away |
| `ModifierAdded(id, stat, seconds)` | ids, seconds (0 = untimed) | a modifier came in, or was applied again |
| `StatChanged(stat, value)` | id, value | a stat's value changed |
| `PoolChanged(pool, current, max)` | id, values | a pool or its max changed |

They sit beside `StateChanged` and `TransitionBlocked`, so the HUD, the bars, audio and
telemetry connect to the machine and nothing else. C# listeners that need the whole `Modifier`
use the node's `StatModifierAdded` and `StatModifierRemoved` events.

- **A listener may change the sheet** while it is told (a rule that applies "winded" when stamina
  hits 0): the change goes to the next `Flush()`, nothing is lost and nothing throws. A `Flush()`
  called from a listener does nothing.
- **What came and went within one step is not reported:** a modifier applied and removed, expired
  or replaced before the `Flush()` leaves no `ModifierAdded`/`ModifierRemoved` pair, so a bar never
  appears for a boost nobody saw.
- **A listener that throws** does not silence the others; the first exception is thrown again when
  `Flush()` ends.
- **Mistakes the sheet refuses:** an amount that is NaN or infinite (`ArgumentOutOfRangeException`,
  so a NaN never poisons a pool), and unregistering the max of a live pool alone (unregister the
  pool, which takes its max).

## Objects as triggers

A pickup does not call the player: it sends an event to the player's machine and is used up only
if a state handled it. `StateMachineNode.Send(in e)` returns the `SendResult`, so the pickup's
check is `player.Machine.Send(new HealFound(Amount)) == SendResult.Handled` before it frees itself.

The events bubble up from the active state, so one root state that holds every living state
handles them for all of them, and a dead player (outside that root) picks nothing up. The root can
implement the handlers itself (below), or the composition can attach them to it with
`machine.Handle<HealFound>("alive", (hero, e) => hero.Heal(e.Amount))`, which keeps the root
empty and makes a new trigger a line in the composition:

```csharp
// actors/hero/logic/Hero.cs: a root "alive" state takes what the world offers; "dead" is outside it.
using Fsm;

public readonly record struct HealFound(int Amount);

public sealed class HeroModel
{
    public int Health { get; set; } = 3;
    public int MaxHealth => 5;
}

public sealed class AliveState : State<HeroModel>, IHandles<HealFound>
{
    /// <summary>Pass at the root means "not taken": full health leaves the pickup on the floor.</summary>
    public Next Handle(in HealFound e)
    {
        if (Ctx.Health >= Ctx.MaxHealth)
            return Pass;
        Ctx.Health = System.Math.Min(Ctx.Health + e.Amount, Ctx.MaxHealth);
        return Stay;
    }
}

public sealed class IdleState : State<HeroModel>
{
}

public sealed class DeadState : State<HeroModel>
{
    protected override void Entries(StateEntries<HeroModel> enter) =>
        enter.FromAny().When(h => h.Health <= 0).Because("hp_zero").Priority(100);
}

public static class HeroComposition
{
    public static StateMachine<HeroModel> Compose(HeroModel model)
    {
        var hero = new StateMachine<HeroModel>("hero", model);
        hero.Add("alive", new AliveState());
        hero.Add("idle", new IdleState(), parent: "alive");
        hero.Add("dead", new DeadState());
        return hero;
    }
}
```

```csharp
// tests/Unit/HeroTests.cs
using Fsm;
using Xunit;

public class HeroTests
{
    [Fact]
    public void ThePickupIsTakenOnlyByALivingInjuredHero()
    {
        var model = new HeroModel();
        StateMachine<HeroModel> hero = HeroComposition.Compose(model);
        hero.Start();
        Assert.Equal(SendResult.Handled, hero.Send(new HealFound(5)));
        Assert.Equal(SendResult.Unhandled, hero.Send(new HealFound(1)));   // full: it stays on the floor
        model.Health = 0;
        hero.Tick(0.1);
        Assert.Equal(("dead", SendResult.Unhandled), (hero.Current, hero.Send(new HealFound(1))));
    }
}
```

A handler runs inside the machine's step, so it changes data, not the machine: an ability pickup
records a request in the model and the core injects the state at the start of the next `Step()`.

## Bars that listen

Godot's own bars draw them; the code only feeds values and colours.

- **A bar over the player**: a `ProgressBar` with Fill Mode `End to Begin` for energy
  (`PoolChanged("stamina")`: set `MaxValue`, then `Value`) and the colour of its fill for a second
  pool by bands (sanity: mint, light blue, amber, burnt orange, crimson). Its look is a
  `StyleBoxFlat` in the HUD scene. Each frame it is placed with `camera.UnprojectPosition()` above
  the highest point of the model, plus a few pixels, so it never covers it; read the body's
  `GetGlobalTransformInterpolated()`, not `GlobalPosition`, or the bar runs a physics tick ahead of
  the drawn model on screens above 60 Hz.
- **Timers at the top of the screen**: one `TextureProgressBar` per modifier whose `seconds` is
  above 0, created on `ModifierAdded`, freed on `ModifierRemoved` (except `replaced`, which an add
  follows). Fill Mode `Bilinear Left and Right` shrinks it from both ends toward the centre, and
  `TintProgress` turns it from green to amber to red. Its value is `Stats.Remaining(id)`, read
  each frame: a bar that counts its own `delta` keeps running while a frozen player's boost does
  not.
- A HUD scene's children are ready before the HUD: the bars do not connect in their own
  `_Ready()`; the HUD hands them the player from its `_Ready()`.
- An engine test reads the controls (`FillMode`, `Ratio`, `GetGlobalRect()`), not pixels.

## Saving the sheet

`Snapshot()` returns a `SheetSnapshot`: every base, every pool's current value and the modifiers
in effect with their time left, in the order they were applied. `Restore(snapshot, decorator)`
puts a sheet with the same stats and pools back there (install the features first): a boost with
3 s left comes back with 3 s, not its full 10. A `Decorate` modifier is a function, so
`decorator` builds it again from its saved data, by id; without one, restoring it throws. The
checks run before anything changes, and the changes reach observers on the next `Flush()`.

## Telemetry

`StatsTelemetry`, a child of the machine's node, records through the `godot-telemetry` autoload with
the skill's `fsm_` prefix:

| Event | Detail | `data` fields |
|---|---|---|
| `fsm_modifier` | 2 (verbose, off unless `Modifiers`) | `actor`, `modifier`, `stat`, `kind`, `value`, `source`, `change` (`added`, `removed`), `reason`, `ms` |
| `fsm_stats` | 1 (standard) | `actor`, `modifiers` (`{id: {applied, ms}}`), `pools` (`{id: {lowest, emptied, end}}`) |

`fsm_stats` is written when the node leaves the tree; it answers "which boosts do players use,
for how long, and how often do they run out of stamina". Each row counts what happened since the
previous one (`lowest` is the lowest so far), so rows of a node moved to another parent add up.

## C# and decorators

C# has no `@decorator` that wraps a function. Attributes look like one but are metadata: something
must read them (reflection at start-up or a source generator), and they are fixed at compile
time, so they cannot switch a stat on for one level. The C# way to decorate a function is a
function that wraps it: `ModifierKind.Decorate` with a `Func<float, float>`. To switch stats on
and off, inject features by id, like states.

## Gotchas

- **A boost lasts one step longer than its seconds** → ten steps of `0.1` do not add up to `1.0`
  in floating point. The sheet expires within `1e-9`; keep it if you rewrite `Tick()`.
- **Two pickups of the same boost stack, or a refresh does nothing** → the ids decide: same id
  replaces and restarts, different ids stack.
- **A decorator reads a changing value and lags** → values are recomputed only when a modifier
  changes. A decorator must be a pure function of its input; a rule that follows other data
  belongs in a feature's `Tick()` that applies and removes modifiers.
- **The player flickers between running and walking at 0 stamina** → no threshold to run again.
  Wait for part of the pool (30%), and do the same for panic (in below 30, out above 50).
- **The HUD misses the first values** → it connected after the first flush; read them from the
  sheet once in `_Ready()`, then listen.
- **A bar from 0 to 1 jumps between empty and full** → a `Range` rounds `Value` to `Step`, which
  is 1 by default. Set `step = 0`.
- **A `TextureProgressBar` shows nothing** → without `NinePatchStretch` it draws its texture at the
  texture's own size. Turn it on, and a small white texture (a `GradientTexture2D`) tinted by
  `TintProgress` fills the bar.
- **Every player's bar turns the same colour** → the fill `StyleBoxFlat` of the scene is shared by
  all its instances. Duplicate it in `_Ready()` and set the copy as the override before changing
  its colour.
- **`InvalidOperationException` when a pickup grants an ability** → the handler tried to `Add()` a
  state during the send. Record the request in the model; the core adds it in the next `Step()`.
- **A state allocates a modifier on every entry** → keep it in a field (`??=`) or a static
  readonly when its value does not depend on tuning.
