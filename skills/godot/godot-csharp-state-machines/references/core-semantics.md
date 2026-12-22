# Core semantics: exactly what a step does

Contents: API at a glance · one Tick() · one event · run to completion · entering and leaving ·
guards and refusals · any-state rules · pushdown · the loop limit · exceptions · ids · reading the
cause in Enter() · snapshots, log and metrics · cost

The rules follow the statechart semantics of W3C SCXML (run to completion, exit and entry through
the least common ancestor) and are all checked by `assets/tests/FsmCoreTests.cs`.

## API at a glance

| Type | Members |
|---|---|
| `State<TContext>` | `Enter(in t)`, `Exit(in t)`, `Suspend()`, `Resume()`, `Tick(dt)`; `Ctx`, `TimeInState`, `Id`, `Path`, `Parent`; `TryGetEvent<T>(out e)`; returns `Stay`, `Pass`, `To<T>()`, `Restart()`, `Push<T>()`, `Pop()` |
| `IHandles<TEvent>` | `Next Handle(in TEvent e)` on a state that reacts to `TEvent` |
| `StateMachineBuilder<TContext>` | `Add<T>()`, `Add(() => new T(...))`, `Add<T>(children => ...)`, `Initial<T>()`, `AnyState<T>(when, cause, push)`, `AnyStateOn<TEvent, T>(cause, when, push)`, `Guard<T>(allow, reason)`, `Trigger<TEvent>(name, value)`, `Limits(maxChain, maxStack, logSize)`, `Build(context)` |
| `StateMachine<TContext>` | `Start()`, `Stop()`, `Tick(dt)`, `Send(e)`, `Fire(name)`, `IsIn<T>()`, `IsIn(id)`, `Get<T>()`, `Current`, `CurrentPath`, `StackDepth`, `Clock`, `Running`, `Log`, `Metrics`, `Snapshot()`, `ToMermaid()`, `Observe()`, `Transitioned` |

## One Tick()

1. Add `dt` to the machine clock and to `TimeInState` of every active state (not suspended ones).
2. Any-state rules in declaration order. The first rule whose condition is true decides: it
   transitions if its target is neither active nor suspended, and otherwise holds the machine
   where it is (a `hp_zero` rule keeps a dead actor dead even if a later rule is also true).
3. If no rule transitioned, tick the active states from the outermost to the innermost. The first
   one that returns `To`, `Restart`, `Push` or `Pop` decides; the states inside it do not tick.
   A refused transition (a guard) does not stop the inner states from ticking.
4. Run whatever was queued during the step (see below).

The state entered in step 2 or 3 first ticks on the next call, so one press cannot drive two
transitions in one frame.

## One event

`Send(new Hurt(2))`:

1. Any-state event rules for `Hurt`, in declaration order. The first whose `when` is true decides:
   it transitions if it can; if its target is already active, the event goes on to the states.
2. The innermost active state that implements `IHandles<Hurt>`, then its parents. A handler that
   returns `Pass` lets the parent try; `Stay` means handled.
3. Nobody handled it: `SendResult.Unhandled`, and `Metrics.Unhandled["hurt"]` grows. Nothing
   throws.

`Fire("respawn")` sends the value registered with `Trigger<Respawned>("respawn")`; its cause is
the trigger name. An event's id is its type name in snake case (`HitWall` → `hit_wall`).

## Run to completion

While a transition is being applied (in a hook, a guard, a rule's condition, an observer or a
`Transitioned` handler), the machine is busy:

| Called while busy | Result |
|---|---|
| `Send()`, `Fire()` | queued; returns `Queued`; runs after the current step, in order |
| `Start()`, `Stop()` | queued the same way |
| `Tick()` | throws `InvalidOperationException`: ticking belongs to the owner (a core's `Step()` or the node) |

So no hook ever runs inside another transition, observers always see `Current == record.To`,
and every hop of a chain is reported in order.

## Entering and leaving

| Transition | Exits | Enters |
|---|---|---|
| `To<Sibling>()` | the state | the sibling, then its initial children |
| `To<T>()` across composites | innermost first, up to the common parent | outermost first, down to T and its initial children |
| `To<current>()` | nothing (an internal transition) | nothing |
| `Restart()` | the state that returned it, and its children | the same state again, then its initial children |
| `To<parent>()` | the state and its parents up to that parent | the parent again, then its initial children |

`Exit(in t)` receives the record, so a state knows where it is going (`t.To`) and why (`t.Cause`).
Per-visit fields are reset in `Enter()`: each state is one object per machine, reused on every
visit.

## Guards and refusals

`Guard<T>(allow, reason)` is checked on every way into T: `To`, `Restart`, `Push` and the
any-state rules, not on `Start()` or a resuming `Pop()`. All guards of T must allow; the first
refusal gives the reason. A refusal changes nothing, is logged as a `Blocked` record, counted in
`Metrics.Blocked[reason]`, and emitted as `TransitionBlocked`. The machine refuses on its own with
`empty_stack` (Pop with nothing pushed), `already_active` (Push of an active state) and
`suspended` (Push into a state that an earlier push suspended).

## Any-state rules

- `AnyState<T>(ctx => ..., cause)` is a condition checked every tick; `AnyStateOn<TEvent, T>(cause,
  (ctx, e) => ...)` reacts to an event before any state sees it. Both can `push: true`.
- Put the whole condition in `when`. A rule whose target keeps refusing (a guard) logs one
  `Blocked` record per tick.
- Death, stun and cutscene interruptions are rules; exits that only some states share belong to a
  composite parent instead.

## Pushdown

- `Push<T>()` suspends every active state below the common parent of the current state and T
  (`Suspend()`, no `Exit()`; their `TimeInState` stops), then enters T. `Pop()` exits the pushed
  states and resumes the suspended ones outermost first (`Resume()`, no `Enter()`).
- Moving between states inside the pushed part keeps the stack: a pushed pause menu can go from
  Main to Options and still pop back to the game.
- Leaving the pushed part any other way drops the push, and the suspended states exit (innermost
  first) before the target is entered: death while Hurt is pushed over Attack runs
  `AttackState.Exit()`. `Stop()` exits suspended states too.
- A state that can arrive both ways (a stun that a hit pushes over an attack, and that a crash
  enters with `To`) reads how it came in `Enter()`: `_pushed = t.Kind == TransitionKind.Push`.
  It then leaves the matching way, `_pushed ? Pop() : To<ChaseState>()`. A `Pop()` after a plain
  entry has nothing to resume and is refused with `empty_stack` on every tick; a `To` after a push
  exits the suspended states. The boss's `StunnedState` in `migration.md` does this.
- The stack holds 4 pushes by default (`Limits(maxStack: ...)`). One more drops the oldest, with
  its `Exit()` calls, and counts it in `Metrics.StackDrops`.

## The loop limit

One step may apply 16 transitions (`Limits(maxChain: ...)`); a chain comes from events queued by
hooks or listeners. Reaching the limit records `LoopAborted`, drops the rest of the queue, emits
`TransitionBlocked(..., "loop")` and an error from the node. The machine keeps its last state and
keeps working: the next step starts with a fresh count.

## Exceptions

An exception in a hook, a guard, a rule or a handler propagates out of `Tick()`, `Send()` or
`Start()`; the machine does not catch it. There is no rollback: if `Enter()` throws, the new state
is already current and the later hooks of that transition did not run. The machine stays usable
for the next step. Inside Godot the exception surfaces as an `ERROR:` with its stack trace, which
the CI log scan catches.

## Ids

A state's id is its class name without the `State` suffix, in snake case (`ChargeWindupState` →
`charge_windup`). Ids must be unique per machine and may not contain `/`, `>` or spaces; `Build()`
checks both. They are a contract: signals, the log, telemetry and save files carry them. To rename
a class, override `Id` with the old id.

## Reading the cause in Enter()

`TryGetEvent(out Hurt hit)` returns the event that caused the transition being applied, from
`Enter()` or `Exit()` (and from the handler itself). It is false when the transition came from a
tick, a rule's condition or another event type. Handlers can also copy what they need into the
context before returning the transition.

## Snapshots, log and metrics

- `Snapshot()`: machine name, `CurrentPath`, the suspended paths (oldest first) and the current
  `TimeInState`. Use it for debug views, playtest agents and save files.
- `Log`: the last 64 records (`Limits(logSize: ...)`), oldest first; `Path()` joins the visited
  ids with `>`; `Clear()` resets it between test phases.
- `Metrics`: `Entries(id)`, `Seconds(id)` (the current visit included), `Edges`, `Transitions`,
  `Blocked`, `Unhandled`, `Loops`, `StackDrops`.
- `ToMermaid()`: composites as subgraphs, rules as dotted edges, edges taken with counts.

## Cost

`Build()` allocates the states and tables once. After the first visit of each edge, `Tick()`,
transitions, refusals and the log allocate nothing (`Next` and `TransitionRecord` are structs,
ids and paths are cached, the log is a fixed ring). Events queued while busy allocate one small
object each; `Snapshot()`, `Log.Path()` and `ToMermaid()` allocate and are for debugging.
