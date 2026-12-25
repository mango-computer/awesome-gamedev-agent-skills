# Core semantics: exactly what a step does

Contents: API at a glance · composing a machine · entries · exits and the strict machine ·
Describe() and the composition test · one Tick() · one event · run to completion · entering and
leaving · guards and refusals · pushdown · adding and removing while it runs · the loop limit ·
exceptions · ids · reading the cause in Enter() · snapshots, log and metrics · saving and loading ·
recording and replaying · cost · when Add, Remove or To refuse

The rules follow the statechart semantics of W3C SCXML (run to completion, exit and entry through
the least common ancestor) and are all checked by `assets/tests/FsmCoreTests.cs`.

## API at a glance

| Type | Members |
|---|---|
| `State<TContext>` | `Entries(enter)`, `Enter(in t)`, `Exit(in t)`, `Suspend()`, `Resume()`, `Tick(dt)`; `Ctx`, `TimeInState`, `Lasted(seconds)`, `Id`, `Path`, `Parent`; `TryGetEvent<T>(out e)`; returns `Stay`, `Pass`, `Done`, `To(id, because)`, `Restart(because)`, `Push(id, because)`, `Pop(because)` (the cause is optional) |
| `StateEntries<TContext>` | `From(ids...)`, `FromAny()`, `Guard(allow, reason)`, `Exits(ids...)` |
| `Entry<TContext>` | `When(ctx => ...)` or `On<TEvent>((ctx, e) => ...)`, then `Push()`, `Priority(n)`, `Because(cause)` |
| `IHandles<TEvent>` | `Next Handle(in TEvent e)` on a state that reacts to `TEvent` |
| `StateMachine<TContext>` | `new(name, context, maxChain, maxStack, logSize) { Strict = true }`; `Add(id, state, parent, initial)`, `Remove(id)`, `Has(id)`, `Get<T>(id)`, `States`, `Guard(id, allow, reason)`, `Handle<T>(id, handler)`, `Trigger(name, value)`; `Start()`, `Stop()`, `Tick(dt)`, `Send(e)`, `Fire(name)`, `IsIn(id)`, `Current`, `CurrentPath`, `StackDepth`, `Clock`, `Running`, `Log`, `Metrics`, `Snapshot()`, `Start(snapshot)`, `Describe()`, `ToMermaid()`, `Observe()`, `Transitioned`, `Received`, `HasTrigger(name)` |
| `MachineDescription` | `States`, `TickEntries`, `EventEntries` (evaluation order), `Exits`, `Guards`, `Handlers`, `Ties`, `Unreachable`, `UnknownIds`; `ToString()` is a table |
| `MachineSnapshot` | `Machine`, `Path`, `Stack`, `TimeInState`; for saves `Clock`, `PushedRoots`, `Times`, `Data` |
| `IPersistentState` | `Save(StateData)`, `Load(StateData)` on a state whose fields a save keeps; `StateData` has `Set(key, value)`, `Number`, `Flag`, `Text` |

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
- `Start()` checks the references between states (every `From(id)` and every `Exits(id)` exists)
  and lists all the problems in one exception, so the order of the `Add()` calls does not matter.
- `Guard(id, allow, reason)` lets the composer add a guard to a state it did not write (a level
  that forbids dashing). It is kept by id: it outlives `Remove()` and `Add()` of the state, and it
  may be set before the state exists (an ability not unlocked yet); `Describe()` lists guards whose
  id the machine does not have. `Trigger(name, value)` registers what `Fire(name)` sends.

## Entries

An entry is a way into the state that declares it: from which states (`From`, or `FromAny`), on
what (`When` checked every tick, or `On<TEvent>` when that event is sent), as a plain transition
or a `Push()`, with a `Priority()` (default 0) and a `Because()` cause for the record (default
`entry`, or the event's id).

- A source counts while it or any state inside it is active: `From("grounded")` holds in
  `grounded/locomotion/walk`. A suspended source does not count.
- The entries of all states are sorted once per `Add()`/`Remove()`: higher priority first, equal
  priorities in the order the states were added.
- **The first entry that holds decides.** If its state can be entered it transitions; if its state
  is already active or suspended, it holds the machine there and no lower entry is checked. A
  refused one (a guard, an undeclared exit) is reported and the next true entry gets its turn:
  stopping there froze the rest of the step, and a dash refused for stamina kept a tired player
  running at full speed. That is what lets crouching be added beside idle: crouch (priority 20) holds
  while the crouch key is down, so idle (priority 10, "no direction pressed") never takes the turn
  back. Without holding, the two would swap every tick.
- A condition may consume a buffered press (`When(p => p.Nearby == Lever && p.ConsumeInteract())`):
  it only runs when no higher entry decided, and after it returns true nothing else checks the
  press. Consume last, after the checks that may say no.
- **A refused `Restart()` or `To()` keeps the state a step longer.** A timed state that starts
  itself again (the next shot when a weapon's interval ends) stays one step past its time when a
  guard says no (hands busy, no ammo). Check in `Tick()` what the guard checks and go `To()` the
  waiting state when it cannot; the entry from there still reports the refusal. A playtest bot
  found a pistol's 0.3 s lasting 0.317 s.
- Two entries that can hold at once from the same states never share a priority: which one wins
  would depend on the order the states were added, so unlocking abilities in another order, or
  loading a save, would change the game. `Describe().Ties` lists such pairs; give them different
  numbers (attack 55 over interact 54 over jump 52 over dash 51), even when their conditions
  exclude each other (idle, walk, run).

## Exits and the strict machine

The other half of the graph: `enter.Exits("grounded", "fall")` lists the states this one leaves
for with `To()` or `Push()` from `Tick()` or `Handle()`.

- An exit is declared when the source, or a parent of it, lists the target in `Exits()`, or when
  the target has an entry whose source is active (`From(...)` or `FromAny()`). So "from a only to
  b" holds either way: a lists b, or b declares `From("a")`.
- A strict machine (the default) refuses an undeclared exit: a `Blocked` record with reason
  `undeclared`, the state stays where it is. `new StateMachine<T>(...) { Strict = false }` turns
  it off, only while moving states that do not list their exits yet.
- `Start()` and `Add()` check that every listed exit exists; `Remove()` refuses to take away a
  state another one exits to; `ToMermaid()` draws exits as solid edges beside the dotted entries.
- `Done`, `Restart` and `Pop` need no declaration: their targets come from the structure.
- `To(id, "dash_over")`, `Restart("again")`, `Push(id, "stun")`, `Pop("recovered")`: the cause
  goes into the record, the signals and the telemetry instead of `tick` or the event id.

## Describe() and the composition test

`Describe()` returns the composition as data: state paths, every entry in evaluation order (with
sources, event, priority, push and cause), the exits and the guards, plus three checks a unit test
asserts on each actor's real composition (with every ability injected first, as the game does):

- **`Ties`**: entries with the same priority whose sources overlap (one is the other or inside
  it, or one is `FromAny`) and that lead to different states.
- **`Unreachable`**: states no entry, exit or initial chain leads to from the initial state
  (conditions ignored).
- **`UnknownIds`**: composer guards or handlers set for ids the machine does not have (a typo, or
  an ability that is never injected). `Handlers` lists the event ids each state's composer handlers
  take.

```text
entries:
   100 dead <- any [hp_zero]
    55 attack <- locomotion
    51 dash <- locomotion, airborne
exits:
  dash -> grounded
  dash -> fall
```

## One Tick()

1. Refuse a `dt` that is negative, NaN or infinite (`ArgumentOutOfRangeException`). Add `dt` to
   the machine clock and to `TimeInState` of every active state (not suspended ones).
2. The `When()` entries, in priority order, as above. A transition there, or an entry whose state
   is already active, ends the decision; a refused one does not.
3. If no entry transitioned, tick the active states from the outermost to the innermost. The
   first one that returns `To`, `Done`, `Restart`, `Push` or `Pop` decides; the states inside it
   do not tick. A refused transition (a guard, a missing id) does not stop the inner states.
4. Run whatever was queued during the step (see below).

The state entered in step 2 or 3 first ticks on the next call, so one press cannot drive two
transitions in one frame. A state that moves the body applies its velocity in `Enter()` as well,
or the step that enters it stands still.

- **Timers:** `Lasted(0.2)` is `TimeInState >= 0.2` with the rounding of summed steps allowed:
  twelve steps of 1/60 add up to 0.19999999999999998, and the plain compare ends the timer a step
  late. Countdowns in the model (`left -= dt`) need the same care.
- **Big steps** (`Engine.TimeScale`, fewer physics ticks, a simulation): a window shorter than a
  step must still open for one step (start it, end it on a later step), something switched on and
  off in one step must not reach the body as both, and a movement bounded in time (a dash) moves
  only for the part of its last step that it has left.
- **An entry whose state is already active** still runs its `When()`: one that consumes a press
  (`p.ConsumeJump()`) swallows it, and the hold does nothing. A state that should take that press
  again (a second air jump) gates its own entry with a model flag while active and restarts from
  `Tick()`: `if (Ctx.ConsumeJump()) return Restart("air_jump");`.

## One event

`Send(new Hurt(2))`:

1. The `On<Hurt>` entries, in priority order. The first whose source is active and whose filter
   is true decides: it transitions if it can; if its state is already active, the event goes on
   to the states.
2. The innermost active state that implements `IHandles<Hurt>`, then its parents. A handler that
   returns `Pass` lets the parent try; `Stay` means handled. At each state, after its own
   handler passed (or when it has none), the composer's handlers for that state run:
   `machine.Handle<HealFound>("alive", (m, e) => m.Heal(e.Amount))` takes the event when it returns
   true and passes it up when it returns false, with no transition. A new world trigger is then
   one line in the composition, and no state's code changes. Like `Guard(id, ...)`, they are kept by
   id: they outlive `Remove()` and `Add()`, and may name a state that is not added yet.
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
| `Done` | as `To()` toward the parent's initial state (the machine's at the top level); refused with `done_in_initial` when that is the current state | the same |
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
`missing` (a `To` or `Push` toward an id it does not have), `undeclared` (an exit nobody
declared, on a strict machine), `done_in_initial` (`Done` from the state it leads to: a no-op that
used to hide bugs), `empty_stack` (Pop with nothing pushed), `already_active` (Push of an active
state) and `suspended` (Push into a state that an earlier push suspended).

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
- **The suspension policy** for something that takes over on top (a mount, a scripted scene that
  pushes its own state): each state gives back in `Suspend()` what it takes in `Enter()` (busy
  hands, its speed modifier, a dash's invulnerability, a glide, a hitbox, a lever held), and takes
  it again in `Resume()`; what is in the world (a carried crate) stays. A state that keeps a cached
  modifier builds it in one method that `Enter()` and `Resume()` both call.
- Test the policy by pushing an empty state over every state a scripted run visits (and over the
  moments that matter, like a swing with its hitbox on): nothing may be held while it is on, and
  after the pop the game must go on exactly like a copy that was never paused. Save and load
  (`Start(snapshot)`) make the two copies.

## Adding and removing while it runs

- `Add()` on a running machine checks the new state's sources at once and joins its entries to
  the sorted list; the next `Tick()` may already enter it. A child can join a running composite;
  a state that is active as a plain state cannot get its first child.
- `Remove(id)` takes the state and everything inside it out. If a push entered it from outside
  (a cutscene or a mount injected with `Push()`), it ends with a `Pop`, cause `removed`: what the
  push suspended resumes as it was. Otherwise, if it is active, the machine leaves it for its
  parent's initial state (the machine's initial one at the top level) with a normal `Change`
  record, cause `removed`, so every `Exit()` runs. If it is only suspended under a
  push, that frame's states exit and a `Removed` record is logged (the node emits their
  `StateExited` and no `StateChanged`). A state with pushes both above and below it (d1 waiting
  under d2, d2 waiting under p) ends every push it was part of. The instances can be added again;
  their `Entries()` are read again.
- The state is taken out before the events its removal queued (from an `Exit()` or `Enter()`)
  run, so none of them can enter it again.
- `Remove()` refuses an initial state (make another one `initial: true`, or remove the parent), a
  state that another state enters from, and a state that another state exits to (remove that one
  first). It returns false for an id the machine does not have.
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
  `TimeInState`, plus what a save needs: the clock, the state each push entered, every active and
  suspended state's `TimeInState`, and the fields of `IPersistentState` states.
- `Start(snapshot)` puts a stopped machine back there (see "Saving and loading").
- `Log`: the last 64 records (`logSize` in the constructor), oldest first; `Path()` joins the
  visited ids with `>`; `Clear()` resets it between test phases.
- `Metrics`: `Entries(id)`, `Seconds(id)` (the current visit included), `Edges`, `Transitions`,
  `Blocked`, `Unhandled`, `Loops`, `StackDrops`.
- `ToMermaid()`: composites as subgraphs, entries as dotted edges from their sources (or from
  `any`) labelled with their cause, declared exits as solid edges, edges taken with counts.
- `Describe()`: the composition as data and its checks (see above).

## Saving and loading

A save in the middle of an action (mid-dash, mid-combo, carrying) has three parts, restored in
this order: the model (the game's own data, the stat sheet's `Snapshot()`), then each machine
with `Start(snapshot)`.

- `Start(snapshot)` rebuilds the active path and the suspended frames, sets every state's
  `TimeInState` and the clock, and calls `Load()` on `IPersistentState` states. It does not call
  `Enter()`: that would spend again (stamina for the dash, a press for the combo) and count a
  second visit. Observers hear the active states entered, outermost first, and a `Start` record
  with cause `restore`, so the HUD and the animation follow; `StateMachineNode.Run(machine,
  snapshot)` observes before it starts.
- A state with fields that must survive (a queued press, the seconds it has not seen the player)
  implements `IPersistentState`: `Save(StateData)` writes them, `Load(StateData)` reads them.
  `StateData` keeps text in the invariant culture, so the snapshot survives JSON and any locale.
  A field that `Enter()` always resets needs nothing.
- A snapshot that names a path, a frame or a push this composition lacks throws
  `ArgumentException` before anything changes; so does starting a machine that runs. Ids are
  the save format: renaming one breaks old saves.
- **Start a loaded machine before you remove a state.** A core that starts its machines on its
  first step keeps the snapshot until then; taking an ability's state away first (a level without
  abilities) leaves the snapshot naming a state that is gone, and the start throws. Start the
  machines, then `Remove()`: the state exits as it would in play.
- The snapshot, the sheet's `SheetSnapshot` and the game's records serialize with
  `System.Text.Json` as they are. Prefer JSON to a `.tres` for saves: loading a resource can run
  scripts.

```csharp
// The persistence contract of a state with fields: the shield breaks on the third hit, also
// when the second came before the save.
public sealed class BlockState : State<Knight>, IPersistentState, IHandles<Hit>
{
    private int _blocked;                            // hits blocked since the shield went up

    protected override void Entries(StateEntries<Knight> enter) => enter.Exits("stagger");

    public override void Enter(in TransitionRecord t) => _blocked = 0;

    public Next Handle(in Hit e) => ++_blocked >= 3 ? To("stagger") : Stay;

    public void Save(StateData data) => data.Set("blocked", _blocked);

    public void Load(StateData data) => _blocked = (int)data.Number("blocked");
}
```

A test of the whole loop plays to a moment, saves, loads into a fresh core, then feeds both the
same controls: the orders, states and numbers must match step for step. Save at several moments
(mid-dash, a combo press queued, a weapon being drawn, in the air), and make sure the controls
after the save do not rescue a lost field (a second press that re-queues the combo). Two
reflection tests keep the contract as the game grows: every state with a mutable value field
implements `IPersistentState`, and every field of the model is either in its save record or on a
list of what `Sense()` measures again each step.

- `System.Numerics.Vector3` keeps `X`, `Y` and `Z` in fields, which `System.Text.Json` skips: pass
  `new JsonSerializerOptions { IncludeFields = true }`, or a facing and a momentum load as zero.
- A function decorator cannot be saved: keep its id, and build it again from a factory that both
  the state and the loader call.

## Recording and replaying

Everything that reaches an actor's logic comes through three doors: the core's
`Step(input, senses, dt)`, events from outside a step (`Send()`, `Fire()`), and changes to the
composition (an ability's state added or removed). `Received` reports the second door: the event,
the trigger name when it came by `Fire()` (null for `Send()`) and the result, after delivery.
Events a state or a handler sends during a step are not reported; a replay makes them again.

- A recorder writes down the three doors beside a snapshot (the model, the sheet, each machine's
  `Snapshot()`), taken at the end of a step, and keeps one or two windows of steps. A replay
  continues a fresh core from the snapshot and feeds it the same steps: the same orders, or a
  list of where it went another way.
- On an exception, write the recording before letting it go: the replay throws on the same step,
  so the dump becomes a unit test of the bug.
- **Write down what each command did.** An unlock of an ability already owned does nothing; a
  recorder that writes every command down as done makes its replay report a difference that
  is not there. Record the command after it runs, with its result.
- **Start the replay's machines before the first step's events.** The checkpoint is taken at the
  end of a step, so an event that came right after it reached running machines live. A core that
  starts its machines in its first `Step()` answers that event `Ignored` in the replay: start
  them from the snapshot first.
- Copy what the body reuses (a list of hits it clears after the step), and save events with their
  type name and JSON.
- **Something the core sends itself between its machine's steps** (a `Hurt` it sends from the hits
  it received, inside its own `Step()`) arrives through `Received` too, and a replay would apply it
  twice: the recorder ignores what arrives while the core's step runs.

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
- **`TransitionBlocked` with reason `undeclared`** → the state returned `To(id)` or `Push(id)`
  without listing it in `Exits()`, and the target has no entry from it. Add the id to the state's
  `Exits()` (or to its parent's).
- **`TransitionBlocked` with reason `done_in_initial`** → `Done` from the state `Done` leads to (the
  initial child of its parent): nothing would happen. Return `Restart()` or `To(id)` instead.
- **`Start()` throws "... exits to ..., which is not in this machine"** → an `Exits()` id is not
  composed: a typo, or an optional state. Optional states come in through their own entries.
- **`InvalidOperationException: ... change the states between steps`** → `Add()` or `Remove()` ran
  in a hook or a listener. Change the states between steps: in `Step()` before or after `Tick()`,
  or from a pickup's callback.
- **`Remove()` throws `FsmConfigException`** → the state is an initial state, or another state
  enters from it. Remove those first, or make another child `initial: true`.
