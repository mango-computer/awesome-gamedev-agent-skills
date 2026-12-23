# Core semantics: exactly what a step does

Contents: API at a glance · composing a machine · entries · one Tick() · one event · run to
completion · entering and leaving · guards and refusals · pushdown · adding and removing while it
runs · the loop limit · exceptions · ids · reading the cause in Enter() · snapshots, log and
metrics · cost · when Add, Remove or To refuse

The rules follow the statechart semantics of W3C SCXML (run to completion, exit and entry through
the least common ancestor) and are all checked by `assets/tests/FsmCoreTests.cs`.

## API at a glance

| Type | Members |
|---|---|
| `State<TContext>` | `Entries(enter)`, `Enter(in t)`, `Exit(in t)`, `Suspend()`, `Resume()`, `Tick(dt)`; `Ctx`, `TimeInState`, `Id`, `Path`, `Parent`; `TryGetEvent<T>(out e)`; returns `Stay`, `Pass`, `Done`, `To(id)`, `Restart()`, `Push(id)`, `Pop()` |
| `StateEntries<TContext>` | `From(ids...)`, `FromAny()`, `Guard(allow, reason)` |
| `Entry<TContext>` | `When(ctx => ...)` or `On<TEvent>((ctx, e) => ...)`, then `Push()`, `Priority(n)`, `Because(cause)` |
| `IHandles<TEvent>` | `Next Handle(in TEvent e)` on a state that reacts to `TEvent` |
| `StateMachine<TContext>` | `new(name, context, maxChain, maxStack, logSize)`; `Add(id, state, parent, initial)`, `Remove(id)`, `Has(id)`, `Get<T>(id)`, `States`, `Guard(id, allow, reason)`, `Trigger(name, value)`; `Start()`, `Stop()`, `Tick(dt)`, `Send(e)`, `Fire(name)`, `IsIn(id)`, `Current`, `CurrentPath`, `StackDepth`, `Clock`, `Running`, `Log`, `Metrics`, `Snapshot()`, `ToMermaid()`, `Observe()`, `Transitioned` |

## Composing a machine

- `new StateMachine<PlayerModel>("player", model)` is empty. The composition (one method per
  actor) calls `Add(id, state)` for each state, with `parent: "grounded"` for a child. Parents are
  added before their children.
- The first state added to a level is its initial state; `initial: true` on a later one takes
  over (once per level). `Done` and a removed active state go to these initial states.
- `Add()` reads the state's `Entries()` at once and checks what it can on its own: the id (not
  empty, no `/`, `>` or space, not taken), the parent, a second `initial: true`, an instance
  already in a machine, and each entry (it needs `When()` or `On<T>()`, not both, and every guard
  needs a reason). Any problem throws `FsmConfigException` and nothing changes.
- `Start()` checks the references between states (every `From(id)` exists) and lists all the
  problems in one exception, so the order of the `Add()` calls does not matter.
- `Guard(id, allow, reason)` lets the composer add a guard to a state it did not write (a level
  that forbids dashing); `Trigger(name, value)` registers what `Fire(name)` sends.

## Entries

An entry is a way into the state that declares it: from which states (`From`, or `FromAny`), on
what (`When` checked every tick, or `On<TEvent>` when that event is sent), as a plain transition
or a `Push()`, with a `Priority()` (default 0) and a `Because()` cause for the record (default
`entry`, or the event's id).

- A source counts while it or any state inside it is active: `From("grounded")` holds in
  `grounded/locomotion/walk`. A suspended source does not count.
- The entries of all states are sorted once per `Add()`/`Remove()`: higher priority first, equal
  priorities in the order the states were added.
- **The first entry that holds decides.** If its state can be entered it transitions (a guard may
  refuse); if its state is already active or suspended, it holds the machine there and no lower
  entry is checked. That is what lets crouching be added beside idle: crouch (priority 20) holds
  while the crouch key is down, so idle (priority 10, "no direction pressed") never takes the turn
  back. Without holding, the two would swap every tick.
- A condition may consume a buffered press (`When(p => p.Nearby == Lever && p.ConsumeInteract())`):
  it only runs when no higher entry decided, and after it returns true nothing else checks the
  press. Consume last, after the checks that may say no.

## One Tick()

1. Refuse a `dt` that is negative, NaN or infinite (`ArgumentOutOfRangeException`). Add `dt` to
   the machine clock and to `TimeInState` of every active state (not suspended ones).
2. The `When()` entries, in priority order, as above. A transition there ends the decision.
3. If no entry transitioned, tick the active states from the outermost to the innermost. The
   first one that returns `To`, `Done`, `Restart`, `Push` or `Pop` decides; the states inside it
   do not tick. A refused transition (a guard, a missing id) does not stop the inner states.
4. Run whatever was queued during the step (see below).

The state entered in step 2 or 3 first ticks on the next call, so one press cannot drive two
transitions in one frame. A state that moves the body applies its velocity in `Enter()` as well,
or the step that enters it stands still.

## One event

`Send(new Hurt(2))`:

1. The `On<Hurt>` entries, in priority order. The first whose source is active and whose filter
   is true decides: it transitions if it can; if its state is already active, the event goes on
   to the states.
2. The innermost active state that implements `IHandles<Hurt>`, then its parents. A handler that
   returns `Pass` lets the parent try; `Stay` means handled.
3. Nobody handled it: `SendResult.Unhandled`, and `Metrics.Unhandled["hurt"]` grows. Nothing
   throws.

`Fire("respawn")` sends the value registered with `Trigger("respawn", new Respawned())`; its cause
is the trigger name. An event's id is its type name in snake case (`HitWall` → `hit_wall`).

## Run to completion

While a transition is being applied (in a hook, a guard, an entry's condition, an observer or a
`Transitioned` handler), the machine is busy:

| Called while busy | Result |
|---|---|
| `Send()`, `Fire()` | queued; returns `Queued`; runs after the current step, in order |
| `Start()`, `Stop()` | queued the same way |
| `Tick()` | throws `InvalidOperationException`: ticking belongs to the owner (a core's `Step()` or the node) |
| `Add()`, `Remove()`, `Guard()` | throws `InvalidOperationException`: change the states between steps |

So no hook ever runs inside another transition, observers always see `Current == record.To`,
and every hop of a chain is reported in order.

## Entering and leaving

| Transition | Exits | Enters |
|---|---|---|
| `To(sibling)` | the state | the sibling, then its initial children |
| `To(id)` across composites | innermost first, up to the common parent | outermost first, down to the target and its initial children |
| `To(current)` | nothing (an internal transition) | nothing |
| `Done` | as `To()` toward the parent's initial state (the machine's at the top level) | the same |
| `Restart()` | the state that returned it, and its children | the same state again, then its initial children |
| `To(parent)` | the state and its parents up to that parent | the parent again, then its initial children |

`Exit(in t)` receives the record, so a state knows where it is going (`t.To`) and why (`t.Cause`).
Per-visit fields are reset in `Enter()`: each state is one object per machine, reused on every
visit. `Done` lets a state give control back without knowing where it came from; a combo hit that
must leave the whole combo names its target instead.

## Guards and refusals

Guards come from the state's own `enter.Guard(allow, reason)` first, then from the composer's
`Guard(id, ...)`. They are checked on every way into the state: `To`, `Done`, `Restart`, `Push`
and every entry, not on `Start()` or a resuming `Pop()`. All must allow; the first refusal gives
the reason. A refusal changes nothing, is logged as a `Blocked` record, counted in
`Metrics.Blocked[reason]`, and emitted as `TransitionBlocked`. The machine refuses on its own with
`missing` (a `To` or `Push` toward an id it does not have), `empty_stack` (Pop with nothing
pushed), `already_active` (Push of an active state) and `suspended` (Push into a state that an
earlier push suspended).

## Pushdown

- `Push(id)` (or an entry with `.Push()`) suspends every active state below the common parent of
  the current state and the target (`Suspend()`, no `Exit()`; their `TimeInState` stops), then
  enters the target. `Pop()` exits the pushed states and resumes the suspended ones outermost
  first (`Resume()`, no `Enter()`).
- Moving between states inside the pushed part keeps the stack: a pushed pause menu can go from
  Main to Options and still pop back to the game. So does entering the pushed state again:
  `Restart()` from it, or `To()` its pushed composite itself. A second hit that restarts Hurt
  still pops back to Attack.
- Leaving the pushed part any other way drops the push, and the suspended states exit (innermost
  first) before the target is entered: death while Hurt is pushed over Attack runs
  `AttackState.Exit()`. `Stop()` exits suspended states too.
- A state that can arrive both ways (a stun that a hit pushes over a chase, and that a crash
  enters plainly) reads how it came in `Enter()`: `_pushed = t.Kind == TransitionKind.Push`. It
  then leaves the matching way, `_pushed ? Pop() : To("chase")`. A `Pop()` after a plain entry has
  nothing to resume and is refused with `empty_stack` on every tick; a `To` after a push exits the
  suspended states. The boss's `StunnedState` in `migration.md` does this.
- The stack holds 4 pushes by default (`maxStack` in the constructor). One more drops the oldest,
  with its `Exit()` calls, and counts it in `Metrics.StackDrops`.
- A suspended state gets `Suspend()`, not `Exit()`, so it must undo in `Suspend()` whatever must
  not stay on while it waits. An enemy stunned in the middle of its strike otherwise keeps the
  strike's hitbox active for the whole stun.

## Adding and removing while it runs

- `Add()` on a running machine checks the new state's sources at once and joins its entries to
  the sorted list; the next `Tick()` may already enter it. A child can join a running composite;
  a state that is active as a plain state cannot get its first child.
- `Remove(id)` takes the state and everything inside it out. If it is active, the machine first
  leaves it for its parent's initial state (the machine's initial one at the top level) with a
  normal `Change` record, cause `removed`, so every `Exit()` runs. If it is only suspended under a
  push, that frame's states exit and a `Removed` record is logged (the node emits their
  `StateExited` and no `StateChanged`). A state with pushes both above and below it (d1 waiting
  under d2, d2 waiting under p) ends every push it was part of. The instances can be added again;
  their `Entries()` are read again.
- The state is taken out before the events its removal queued (from an `Exit()` or `Enter()`)
  run, so none of them can enter it again.
- `Remove()` refuses an initial state (make another one `initial: true`, or remove the parent) and
  a state that another state enters from (remove that one first). It returns false for an id the
  machine does not have.
- `Metrics` keeps the counts of removed states, so a summary still shows an ability's use after it
  was taken away.

## The loop limit

One step may apply 16 transitions (`maxChain` in the constructor); a chain comes from events
queued by hooks or listeners. Reaching the limit records `LoopAborted`, drops the rest of the
queue, emits `TransitionBlocked(..., "loop")` and an error from the node. The machine keeps its
last state and keeps working: the next step starts with a fresh count.

A step also runs at most 8 × `maxChain` queued requests (128 by default). Without that cap, a
listener that answers every refusal with another send would freeze the game in one `Send()`,
because a refusal is not a transition and never reaches the first limit. Past the cap the rest of
the queue is dropped and a `LoopAborted` record with an empty `To` is logged.

## Exceptions

An exception from a state or a listener does not cut a step short, because a transition stopped
half-way would leave the machine broken: an `Exit()` that threw would leave no active state, and
neither `Stop()` nor `Start()` could recover it. The machine keeps the first exception and
finishes the step, then throws it again from `Tick()`, `Send()`, `Start()`, `Stop()` or
`Remove()` with its original stack trace. Finishing the step means:

- A hook that throws (`Enter()`, `Exit()`, `Suspend()`, `Resume()`) does not stop the
  transition. The other hooks still run, the path and the stack are completed, and the observers
  hear the record.
- A decision that throws (`Tick()`, a handler, a guard, an entry's condition) ends that decision.
- A listener that throws does not silence the other listeners.
- The events queued so far still run.

There is no rollback: if `Enter()` throws, the new state is current and its initial children were
entered. Later exceptions of the same step are dropped, so fix the first one. Inside Godot the
exception surfaces as an `ERROR:` with its stack trace, which the CI log scan catches.

## Ids

A state's id is the one it was added under. Keep them as constants in one class per actor
(`PlayerIds.Dash = "dash"`), so a typo fails to compile instead of being refused as `missing` at
run time. Ids are a contract: signals, the log, telemetry and save files carry them. Renaming a
class changes nothing; changing an id breaks listeners and saves.

## Reading the cause in Enter()

`TryGetEvent(out Hurt hit)` returns the event that caused the transition being applied, from
`Enter()` or `Exit()` (and from the handler itself). It is false when the transition came from a
tick, a `When()` entry or another event type. Handlers can also copy what they need into the
model before returning the transition.

## Snapshots, log and metrics

- `Snapshot()`: machine name, `CurrentPath`, the suspended paths (oldest first) and the current
  `TimeInState`. Use it for debug views, playtest agents and save files.
- `Log`: the last 64 records (`logSize` in the constructor), oldest first; `Path()` joins the
  visited ids with `>`; `Clear()` resets it between test phases.
- `Metrics`: `Entries(id)`, `Seconds(id)` (the current visit included), `Edges`, `Transitions`,
  `Blocked`, `Unhandled`, `Loops`, `StackDrops`.
- `ToMermaid()`: composites as subgraphs, entries as dotted edges from their sources (or from
  `any`) labelled with their cause, edges taken with counts.

## Cost

`Add()` and `Remove()` allocate (they rebuild the sorted entry list). After the first visit of
each edge, `Tick()`, the entries, transitions, refusals and the log allocate nothing (`Next` and
`TransitionRecord` are structs, ids and paths are fixed, the log is a fixed ring). Events queued
while busy allocate one small object each; `Snapshot()`, `Log.Path()` and `ToMermaid()` allocate
and are for debugging.

## When Add, Remove or To refuse

- **`TransitionBlocked` with reason `missing`** → a `To(id)` names a state the machine does not
  have: an ability not unlocked yet, or a typo. Use id constants, and leave only toward states
  that always exist; optional states come in through their own entries.
- **`InvalidOperationException: ... change the states between steps`** → `Add()` or `Remove()` ran
  in a hook or a listener. Change the states between steps: in `Step()` before or after `Tick()`,
  or from a pickup's callback.
- **`Remove()` throws `FsmConfigException`** → the state is an initial state, or another state
  enters from it. Remove those first, or make another child `initial: true`.
