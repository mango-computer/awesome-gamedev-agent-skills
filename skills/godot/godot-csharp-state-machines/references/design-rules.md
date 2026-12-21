# Design rules: patterns, growth, ids and layout

Contents: the patterns and why · patterns left out · adding a state · splitting a god state ·
ids and versioning · file layout and naming · when this core is too much

## The patterns and why

| Pattern | Where | What it buys |
|---|---|---|
| State | one class per state | the behaviour of a mode lives in one file; no `switch` to keep in sync |
| Template Method | `Enter` / `Tick` / `Exit` / `Suspend` / `Resume`, called by the machine in a fixed order | cleanup cannot be skipped by an early return or an interruption |
| Builder with a director | `StateMachineBuilder` + `PlayerBrain.Define()` | one definition for the game and the tests; every configuration error reported at once, before play |
| Composite | `Add<T>(children => ...)` | shared exits written once on the parent instead of in every child |
| Observer | C# `Transitioned` and `ITransitionObserver` in the core, `[Signal]`s on the node | animation, audio, HUD and telemetry follow the machine without the states knowing them |
| Adapter | `StateMachineNode`, `FsmTelemetry` | the core stays engine-free; Godot sees a plain node with signals |
| Ports and adapters | `TContext` is an interface the actor implements | the states run under xUnit against a fake |

## Patterns left out

- **Command objects for input.** Events are already small typed messages, and buffering a press
  is the actor's job (`ConsumeDash()`); `platformer` owns jump buffering.
- **Strategy for the tick source.** Three modes cover it, so `TickMode` is an enum.
- **A separate factory or registry.** The builder holds the factories and is the registry.
- **A blackboard keyed by type or string.** It fails at run time when a key is missing; a typed
  context fails at compile time.
- **async states.** An `await` that outlives its state fires into the wrong state; tick-driven
  countdowns on `TimeInState` cannot.

## Adding a state

1. Write the failing test: which event or condition leads in, what the state does, how it leaves.
2. Add `XxxState.cs` in the actor's `logic/` folder; touch no other state's code except the ones
   that now return `To<XxxState>()`.
3. Add one `.Add<XxxState>()` line in the director, plus a guard or rule if it needs one.
4. Run `dotnet test tests/Unit`; `Build()` fails fast if the new state is missing or added twice.
5. If listeners key on ids (animation names, HUD), name the clip or entry after the new id.

## Splitting a god state

Signs: a state over about 150 lines, more than about 6 ways out, a boolean field that changes how
`Tick()` behaves (`_isCharging`), or comments that say "phase". Each flag is a missing state.

- Turn the flag's values into child states of a composite; the composite keeps the exits they
  share (`FightState` handles `MadePeace` for all its children).
- Move timers that must survive the split to the context.
- A fight phase (enraged below half health) is either data the states read (`Ctx.Enraged`) or a
  second composite; prefer data when only numbers change.

## Ids and versioning

Ids are public: listeners compare them, telemetry stores them, save files may hold a snapshot.
Renaming a class must not change them:

```csharp
// Renamed from DodgeState: the id stays "dodge" for listeners, telemetry and saves.
using Fsm;

public sealed class DashState : State<IPlayer>
{
    public override string Id => "dodge";
}
```

- Every template file starts with `// godot-csharp-state-machines core v1` (or `godot layer v1`),
  so a project can tell which version it copied. Keep `FsmCoreTests.cs` with the core: a change to
  `fsm/core/` is done when that suite still passes.
- Telemetry fields follow the event schema's rules: new optional fields are fine, renaming one is a
  new schema version.

## File layout and naming

```
res://fsm/core/              the core (copied, no Godot)
res://fsm/godot/             StateMachineNode, StateDebugLabel, FsmTelemetry
res://actors/player/         Player.cs, Player.Actions.cs, player.tscn
res://actors/player/logic/   IPlayer.cs, PlayerEvents.cs, PlayerBrain.cs, MoveState.cs, ...
tests/Unit/                  Fsm.Unit.csproj, FsmCoreTests.cs, PlayerStatesTests.cs
tests/                       GodotTestRunner.cs, StateMachineNodeTests.cs, SignalLog.cs
```

- `logic/` is the line the compiler checks: everything in it builds without Godot.
- States end in `State` (`DashState`); the machine strips the suffix for the id.
- Events are `readonly record struct`s named for what happened (`Hurt`, `Landed`, `MadePeace`).
- Directors are `XxxBrain` with one static `Define()`; machine names are short and lowercase
  (`"player"`), because they appear in logs and telemetry.
- Causes and guard reasons are `lowercase_with_underscores` (`hp_zero`, `cooldown`), the same rule
  as telemetry identifiers.

## When this core is too much

- Up to five states that share most data and run in a strict order: an `enum` and a `switch` in
  the actor (`godot-state-machines`, Pattern 1).
- States a designer should see and tweak in the scene tree: node states (`godot-state-machines`).
- Hundreds of agents with a handful of states each and no need for signals per agent: keep the
  core but skip `StateMachineNode`, and tick the machines from one manager node.
- Scripted cutscenes: not player states. Swap the context's input source for a script, or lock
  the actor out with an any-state rule into a `ScriptedState` that only a trigger leaves.
