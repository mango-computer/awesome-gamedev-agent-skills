# Design rules: patterns, growth, ids and layout

Contents: the patterns and why · where each line goes · patterns left out · adding a state ·
adding an ability while the game runs · two machines on one model · splitting a god state · a
family of similar states · movement and interaction as data · tuning as Resources · ids and
versioning · file layout and naming · when this core is too much

## The patterns and why

| Pattern | Where | What it buys |
|---|---|---|
| State | one class per state | the behaviour of a mode lives in one file; no `switch` to keep in sync |
| Template Method | `Enter` / `Tick` / `Exit` / `Suspend` / `Resume`, called by the machine in a fixed order | cleanup cannot be skipped by an early return or an interruption |
| Dependency injection by id, with a composition root | `PlayerComposition.Compose()` calls `Add(id, state)`; the machine holds no list of states | the machine manages states it does not know; a level, an ability or a test composes a different set |
| Open/closed through entries | each state declares how it is entered (`Entries()`) | a new state, or one injected at run time, touches no other state's code |
| Composite | `Add(id, state, parent: ...)` | shared exits written once on the parent, and one `From(parent)` covers every child |
| Observer | C# `Transitioned` and `ITransitionObserver` in the core, `[Signal]`s on the node | animation, audio, HUD and telemetry follow the machine without the states knowing them |
| Adapter | `StateMachineNode`, `FsmTelemetry` | the core stays engine-free; Godot sees a plain node with signals |
| Functional core, imperative shell | the model, the states and `PlayerCore.Step()` hold every rule; the actor reads, applies orders and moves | the whole actor's behaviour runs under xUnit with no fake; the node is too thin to hide a rule |

## Where each line goes

| In the model, the states or the core (no Godot) | In the actor node |
|---|---|
| Timers, cooldowns, press buffers, coyote time, invulnerability | Reading `Input` into a `PlayerInput` |
| Health, which hits count, the push direction | Measuring: position, floor, rays, what is in reach |
| The velocity: the state's wish, the push, gravity | Recording what physics callbacks report |
| Which interaction a press means | Applying orders: velocity, hitbox, reparenting a carried body |
| One-off orders (teleport, health changed) until handed out | Emitting signals for the HUD; `MoveAndSlide()` once |

A test for the left column is a few lines of xUnit; a rule in the right column needs a scene, the
physics server and real input to test. When the actor grows an `if` that is not about Godot, it
belongs on the left.

## Patterns left out

- **Command objects for input.** Events are already small typed messages, and buffering a press
  is the model's job (`ConsumeDash()`); `platformer` owns jump-buffer tuning.
- **Strategy for the tick source.** Three modes cover it, so `TickMode` is an enum.
- **A dependency-injection container.** The composition is a plain method, and the abilities a
  dictionary of factories; a container's keyed services add a package and nothing the dictionary
  does not do.
- **Transitions declared by the source** (MoveState returning `To("dash")`). Adding a dash would
  then edit every state it can start from; entries keep that knowledge in the dash.
- **A blackboard keyed by type or string.** It fails at run time when a key is missing; a typed
  context fails at compile time.
- **async states.** An `await` that outlives its state fires into the wrong state; tick-driven
  countdowns on `TimeInState` cannot.

## Adding a state

1. Write the failing test: which event or condition leads in, what the state does, how it leaves.
2. Add `XxxState.cs` in the actor's `logic/` folder with its `Entries()`: how it is entered, and
   in `Exits()` every state its own `To()` or `Push()` leads to. Touch no other state.
3. Add one `Add(XxxIds.Xxx, new XxxState())` line in the composition, and the id constant.
4. Run `dotnet test tests/Unit`; `Start()` fails fast if an entry or an exit names a state that is
   not there, and a strict machine refuses an exit nobody declared (`undeclared`).
5. If its entry can hold at the same time as another from the same states, give it its own
   `Priority()`: the more specific condition, or the action that should win when two buttons land
   in one tick, goes higher. The composition test (`Describe().Ties` empty, `testing.md`) fails
   on a shared number.
6. If listeners key on ids (animation names, HUD), name the clip or entry after the new id.

## Adding an ability while the game runs

An ability is a state that is in the machine only while the player has it. The core keeps one
row per ability (id, parent, a factory for a new state) and adds or removes it between steps:
a pickup's callback calls `Unlock()`, a level without dashing or a lost power-up calls `Forget()`.
Nothing else changes: the state's entries come with it and leave with it, its exits go to states
that always exist, and removing it mid-use leaves it for the initial state, running its `Exit()`.
A guard the composer sets on it (`Guard("dash", ...)`, a level without dashing) is kept by id, so
it can be set before the ability is unlocked and still holds after `Forget()` and `Unlock()`.
Save the unlocked abilities in the model or the save file and inject them again when loading.

## Two machines on one model

A player who can crouch-walk while shooting has two independent things going on. One machine
for both multiplies states (crouch-shooting, run-shooting...). Run two machines over the same
model instead (the body and the arms), ticked one after the other in `Step()`. They coordinate
through the model's data, never by naming each other's states: states that use the hands
increment a counter in `Enter()` and decrement it in `Exit()`, and the shot's guard reads
`HandsFree` (reason `hands_busy`). Tick the body first so the arms see this step's hands. Each
machine gets its own `StateMachineNode`, so animation and debug views follow both.

Give the second machine a narrow contract: `StateMachine<IArmsModel>` over the same model object,
where `IArmsModel` lists what the arms need (weapons, ammo, the trigger, the hands, the tuning).
`TContext` may be an interface, so the compiler stops an arms state from reaching movement or
health, and the contract says at a glance what the arms depend on. A composition test checks
that every arms state runs on the contract and that the contract holds nothing of the body.

## Splitting a god state

Signs: a state over about 150 lines, more than about 6 ways out, a boolean field that changes how
`Tick()` behaves (`_isCharging`), or comments that say "phase". Each flag is a missing state.

- Turn the flag's values into child states of a composite; the composite keeps the exits they
  share (`FightState` handles `MadePeace` for all its children).
- Move timers that must survive the split to the model.
- A fight phase (enraged below half health) is either data the states read (`Ctx.Enraged`) or a
  second composite; prefer data when only numbers change.

## A family of similar states

The hits of a combo, or the shots of a burst, behave the same and differ only in numbers and in
where they lead. With ids given at composition time, one class serves the whole family; each
member is an instance with its data:

```csharp
// actors/player/logic/SwingState.cs: one class for the three hits of a combo; the data is injected.
using Fsm;

public readonly record struct SwingTiming(double Active, double Total);

public sealed class SwingState : State<PlayerModel>
{
    private readonly SwingTiming _timing;
    private readonly string _next;           // where a press during this hit leads; null for the last
    private bool _queued;

    public SwingState(SwingTiming timing, string next)
    {
        _timing = timing;
        _next = next;
    }

    protected override void Entries(StateEntries<PlayerModel> enter)
    {
        enter.Exits(PlayerIds.Move);
        if (_next != null)
            enter.Exits(_next);                  // each member declares its own next one
    }

    public override void Enter(in TransitionRecord t)
    {
        _queued = false;
        Ctx.SetAttackHitbox(true);
    }

    public override Next Tick(double dt)
    {
        if (Lasted(_timing.Active))
        {
            Ctx.SetAttackHitbox(false);
            _queued |= _next != null && Ctx.ConsumeAttack();
        }
        if (!Lasted(_timing.Total))
            return Stay;
        return _queued ? To(_next) : To(PlayerIds.Move);
    }

    public override void Exit(in TransitionRecord t) => Ctx.SetAttackHitbox(false);
}

/// <summary>The family's composite: other code asks IsIn("combo"), and its entry starts the combo.</summary>
public sealed class ComboState : State<PlayerModel>
{
    protected override void Entries(StateEntries<PlayerModel> enter) =>
        enter.From(PlayerIds.Move).When(p => p.ConsumeAttack());
}

public static class ComboComposition
{
    public static void Add(StateMachine<PlayerModel> brain)
    {
        brain.Add("combo", new ComboState());
        brain.Add("swing1", new SwingState(new(0.10, 0.26), next: "swing2"), parent: "combo");
        brain.Add("swing2", new SwingState(new(0.10, 0.26), next: "swing3"), parent: "combo");
        brain.Add("swing3", new SwingState(new(0.16, 0.40), next: null), parent: "combo");   // the finisher
    }
}
```

- Each member has its own id (`swing1`, `swing2`, `swing3`), so animation, the log and telemetry
  tell the hits apart; `IsIn("combo")` answers "is it attacking" for the whole family.
- The members are siblings inside the composite, so a hit or death that leaves the combo exits
  the current member and the composite once.
- Tuning lives in the data (`SwingTiming`); a state that tests its own id to behave differently
  has lost the point of the family.

## Movement and interaction as data

Two places tend to grow a chain of flags that every new feature edits: how the core composes the
velocity, and what the body says is in reach.

- **Movement modes.** Each state that moves the body its own way declares a mode (an `IMoves`
  interface with a record: gravity scale, fastest fall, momentum or the step's wish, level), and
  the core composes the velocity from the innermost active state that has one, walking up from
  the leaf with `Get<T>(Current)` and `Parent`. Air, a glide and a dash are modes; a wall run, a
  ladder or a mount is a new state with its mode, and the core does not change. A mode read from
  the active path is also right after a load and under a pushed state, with no code for either.
- **What is in reach** is a kind from an open list (string constants) and a place, not an enum:
  `Nearby("lever", position)`. A world object says its kind; a new one (a button, a ladder) is a
  constant and a state whose entry tests it, with no enum to edit and no `switch` to extend.
- Test both with a state the game does not have (a hover, a button) added in the test: it must
  work through the same data, with no edit to the core.

## Tuning as Resources

The numbers live twice, on purpose: a plain class in `logic/` that the states read and the unit
tests use, and a `[GlobalClass]` Resource that the Inspector edits, one `.tres` per variant
(`godot-resources` covers Resources themselves). The resource takes its defaults from the logic:

```csharp
// logic/HeroTuning.cs: no Godot. The numbers the unit tests check.
public sealed class HeroTuning
{
    public int MaxHealth { get; init; } = 5;
    public float WalkSpeed { get; init; } = 4.5f;
    public double DashTime { get; init; } = 0.2;
}
```

```csharp
// data/HeroTuningData.cs: the same numbers for the Inspector, by group and with units.
using Godot;

[GlobalClass]
public partial class HeroTuningData : Resource
{
    private static readonly HeroTuning Defaults = new();

    [ExportGroup("Health")]
    [Export(PropertyHint.Range, "1,20,1,or_greater")] public int MaxHealth { get; set; } = Defaults.MaxHealth;

    [ExportGroup("Movement")]
    [Export(PropertyHint.Range, "0,15,0.1,or_greater,suffix:m/s")] public float WalkSpeed { get; set; } = Defaults.WalkSpeed;
    [Export(PropertyHint.Range, "0,1,0.01,or_greater,suffix:s")] public double DashTime { get; set; } = Defaults.DashTime;

    public HeroTuning ToTuning() => new() { MaxHealth = MaxHealth, WalkSpeed = WalkSpeed, DashTime = DashTime };
}
```

- A `.tres` stores only what it changes, the Inspector marks those values with its revert arrow,
  and the numbers the unit tests check are the ones that ship.
- The actor exports `HeroTuningData Tuning` and builds its core with `Tuning.ToTuning()` in
  `_Ready()`. Every node that uses a resource shares it: never write to it while the game runs. A
  variant is another `.tres`, and a change for one actor goes in a copy (`Duplicate()`).
- Two engine tests keep the pair honest: every property of the logic's class has an `[Export]` of
  the same name, and a different value in every export (a sentinel) reaches the field of the same
  name after `ToTuning()`. A missing line gives the default, so a test with default values passes.
  A third test loads every `.tres` the game ships and checks its class: with a stale build or a
  renamed class, Godot loads a plain `Resource` and the values are lost without an error.
- What a range cannot express (one value above another, a list with duplicates, a NaN from a
  hand-edited file) goes in a `Problems()` method of the logic's class; the actor reports it with
  `GD.PushError` when it loads the tuning.
- A difficulty is a resource that holds the player's and the enemies' tunings. The level exports
  it and hands it, in `_EnterTree()` (which runs before the children's `_Ready()`), to the actors
  that bring no tuning of their own; one that does (a boss) keeps it.

## Ids and versioning

Ids are public: listeners compare them, telemetry stores them, save files may hold a snapshot.
They belong to the composition, not to the class, so renaming a class never changes them; keep
them as constants (`PlayerIds`) and treat a changed id as a breaking change.

- Every template file starts with `// godot-csharp-state-machines core v2` (or `godot layer v2`),
  so a project can tell which version it copied. Keep `FsmCoreTests.cs` with the core: a change to
  `fsm/core/` is done when that suite still passes.
- Telemetry fields follow the event schema's rules: new optional fields are fine, renaming one is a
  new schema version.

## File layout and naming

```
res://fsm/core/              the core (copied, no Godot)
res://fsm/godot/             StateMachineNode, StateDebugLabel, FsmTelemetry
res://actors/player/         Player.cs (the coupling), player.tscn
res://actors/player/logic/   PlayerIO.cs, PlayerIds.cs, PlayerModel.cs, PlayerCore.cs (composition), MoveState.cs, ...
res://data/                  PlayerTuningData.cs and its .tres files (tuning as Resources)
tests/Unit/                  Fsm.Unit.csproj, FsmCoreTests.cs, PlayerSim.cs, PlayerCoreTests.cs
tests/                       GodotTestRunner.cs, StateMachineNodeTests.cs, SignalLog.cs
```

- `logic/` is the line the compiler checks: everything in it builds without Godot.
- The examples use no namespace. A project that adds one gives the logic a namespace that is not
  the actor's class name: `namespace FsmLab.Player` beside `class Player` fails with CS0101 when
  the class is in `FsmLab`, and with CS0118 (`'Player' is a namespace but is used like a type`) in
  any other `FsmLab.*` namespace when it is not. Use `FsmLab.PlayerLogic`.
- State classes end in `State` (`DashState`); ids are `lowercase_with_underscores` constants in
  `XxxIds` (`PlayerIds.DoubleJump = "double_jump"`).
- Events are `readonly record struct`s named for what happened (`Hurt`, `Landed`, `MadePeace`).
- The composition is one static method per machine (`PlayerComposition.Compose(model)`); machine
  names are short and lowercase (`"player"`, `"arms"`), because they appear in logs and telemetry.
- Causes and guard reasons are `lowercase_with_underscores` (`hp_zero`, `cooldown`), the same rule
  as telemetry identifiers.

## When this core is too much

- Up to five states that share most data and run in a strict order: an `enum` and a `switch` in
  the actor (`godot-state-machines`, Pattern 1).
- States a designer should see and tweak in the scene tree: node states (`godot-state-machines`).
- Hundreds of agents with a handful of states each and no need for signals per agent: keep the
  core but skip `StateMachineNode`, and tick the machines from one manager node.
- Scripted cutscenes: not player states. Feed `Step()` a scripted `PlayerInput` instead of the
  controls, or inject a `ScriptedState` whose entry from any state always holds while it is in
  the machine, and remove it when the cutscene ends.
