# The Godot layer: StateMachineNode, signals, debugging and telemetry (Godot 4.8 .NET)

Contents: the player scene · the actor's step · listening: the animation · a body you can swap ·
StateMachineNode members · signal timing and payloads · listening without leaks · editor
connections to Fire · pausing and tick modes · more than one player · seeing the state while the
game runs · FsmTelemetry · a loop in the log · gotchas of the node · Godot facts it relies on

## The player scene

```
Player (CharacterBody2D, Player.cs: only the coupling)
├── CollisionShape2D
├── AttackHitbox (Area2D, Monitoring off)
├── Hurtbox (Area2D)
├── StateMachine (StateMachineNode, Mode = Manual)
│   └── FsmTelemetry (optional, Transitions on for the player only)
├── Sprite (AnimatedSprite2D, PlayerAnimation.cs, Machine = ../StateMachine)
└── StateLabel (StateDebugLabel, Machine = ../StateMachine; delete for release)
```

The `StateMachineNode` holds no game logic, so one node script serves every actor. The actor
creates its `PlayerCore` (model, states and machine, all without Godot) and calls
`Run(core.Brain)` in `_Ready()`; with `Mode = Manual` the node only observes and emits signals,
and `PlayerCore.Step()` ticks.

## The actor's step

The order lives in two places, and both are part of the design.

In the actor's `_PhysicsProcess()` (SKILL.md Pattern 5), inside `using var hold = Machine.Hold();`
so the machine's signals come out after step 5:

1. Read the controls into a `PlayerInput`: the move vector and what was pressed this tick.
2. Measure into a `PlayerSenses`: position, floor, vertical speed, what is in reach, and the hits
   physics callbacks recorded since the last tick.
3. `PlayerCore.Step(input, senses, delta)`, and clear the recorded hits in a `finally`: handed to
   this step even if it threw, they are never replayed.
4. Apply the orders: velocity, a teleport, the hitbox, collision layers, signals for the HUD.
5. One `MoveAndSlide()`.

Inside `PlayerCore.Step()` (SKILL.md Pattern 4):

1. `Sense()`: buffer the presses, count the timers down, reset the wished velocity.
2. Turn measurements into events: a landing (on the floor now, not before), hits that count
   (the model applies invulnerability and health, then `Send(new Hurt(...))`).
3. `Tick()`: the state sets what it wants this tick and picks the next state.
4. `TakeOrders()`: add the push and gravity, hand out the orders and clear the one-off ones.

- **Physics callbacks only record.** `area_entered` and `body_entered` run while Godot flushes
  collision queries. A transition sent from there runs `Exit()` and `Enter()` at that moment, and
  Godot logs `ERROR:` for a hitbox shape turned off, a `Monitorable` change, a new area or a
  carried body reparented (`Can't change this state while flushing queries`). Add the hit to the
  list the next senses carry; the model decides whether it counts.
- **The intent to move lasts one tick.** `Sense()` resets the wished velocity, so a state that
  never calls `Walk()` (hurt, using a lever, dead) stands still instead of keeping the velocity
  the state before it set. The model's test catches a regression in milliseconds.
- **The push belongs to the model.** `HurtState` sets it once from the `Hurt` event; the model
  decays it and adds it in `TakeOrders()`.
- **What the move found reaches the logic in the next step.** A landing is noticed at the start of
  the next `Step()` and processed before `Tick()`, so the landing state and the state it hands over
  to (`idle`, then `walk` with the stick held) can both happen in one step. Engine tests wait for
  a composite (`grounded`) or read the path, not a passing leaf.
- **The order between nodes is fixed, not left to the tree.** `ProcessPhysicsPriority` puts the
  world's triggers (pickups, hazards, projectiles: -10) before the actors (0) and what follows
  them (the rig, the camera: 10). A pickup's `Send()` then always lands before the actor's step,
  also for one spawned while the game runs, which the tree would put after the actor.
- **One-off orders survive until they are handed out.** A trigger fired between steps (a Respawn
  button) runs `Revive()` outside `Step()`; the model keeps the teleport pending and the next
  `TakeOrders()` hands it out once.

## Listening: the animation

```csharp
// Plays the clip named like the state. It listens only; gameplay never waits for a clip.
using Fsm;
using Godot;

public partial class PlayerAnimation : AnimatedSprite2D
{
    [Export] public StateMachineNode Machine { get; set; }

    public override void _Ready() => Machine.Connect(StateMachineNode.SignalName.StateChanged,
        Callable.From<StringName, StringName, StringName>(OnStateChanged));

    private void OnStateChanged(StringName from, StringName to, StringName cause)
    {
        if (SpriteFrames != null && SpriteFrames.HasAnimation(to))
            Play(to);
    }
}
```

## A body you can swap

The actor talks to what is seen through a small interface (`IBodyRig`: heading, aim, stride, a
flash, a glow, lowered or not) and never to a particular model. A voxel rig and a skinned
character kit implement it, so changing the body is changing the scene's `Rig` node; the logic,
its tests and the playtest bot are untouched.

- **The body listens, as the HUD does.** On `StateChanged` it looks up the clip for the active
  leaf. A state that ends on a timer plays its clip stretched to the duration the tuning gives
  that state (`speed_scale = clip length / duration`), so the gesture ends when the state does;
  gameplay never waits for a clip.
- **A listener that needs the actor's logic connects on the actor's `ready`.** Children are ready
  before their parent, so in the rig's `_Ready()` the actor has not built its core yet:
  `actor.Connect(Node.SignalName.Ready, Callable.From(Attach), (uint)ConnectFlags.OneShot)`, and
  `Attach()` subscribes and plays the clip of the state the machine is in.
- **Test the clip of each state by name, and a bone that moves.** Character kits name clips in
  their files (`Idle_Loop`) and Godot imports them renamed (`Idle`), so a map built from the
  file finds nothing and the character stands in its rest pose without an error.
  `godot-animation` and `godot-3d-essentials` have the clip library and the modular body.

## StateMachineNode members

| Member | Use |
|---|---|
| `Run(machine, snapshot)` | Observe the machine and start it (once, from the actor's `_Ready()`): at its initial state, or at a loaded snapshot without `Enter()` |
| `Mode` | `Physics` (ticks in `_PhysicsProcess`), `Process` (menus), `Manual` (a core's `Step()` ticks the machine); can change at any time, also while the node is out of the tree |
| `Tick(delta)` | One tick, for `Manual` without a core of its own (a door, a menu) |
| `Fire(name)` | Send the event registered with `Trigger(name, value)`; returns a `SendResult` |
| `Send(in e)` | Send a typed event (a pickup's `HealFound`); a world object is used up only on `Handled` |
| `RunStats(sheet)` | With the stats module: the sheet's changes become this node's signals (`stats-and-modifiers.md`) |
| `Machine` | The `IStateMachine`: `Current`, `CurrentPath`, `Send()`, `Log`, `Metrics`, `Snapshot()`, `ToMermaid()` |
| `CurrentState` | Path of the active state, read-only in the Inspector; already the new path inside `StateEntered` and `StateExited` handlers |
| `Transitioned` | C# event with the full `TransitionRecord` (kind, in-state milliseconds); not a signal |

## Signal timing and payloads

Signals come out after a step, never inside one. While a `Hold()` is open the node keeps what it
observes (exits, entries, records, and the stats facet's changes) in order, and emits it all when
the hold ends. The actor holds its whole tick, so a listener sees the body after
`MoveAndSlide()` (a respawn listener sees the body at the respawn point, not the corpse), the
stats after their `Flush()`, and runs outside the machine's step: its `Send()` is an ordinary send
between steps, not a queued one. The node's own `Tick()`, `Send()`, `Fire()` and `Run()` hold the
same way. Without any hold, a change made directly on the machine is emitted at once. What
listeners cause while the held signals go out is published in the same pass, after what caused
it; a pass stops at 1024 signals with an `ERROR:` (a listener that answers every change with
another one).

C# listeners (`Transitioned`, the stats facet's events) each run on their own: one that throws
is passed to `StateMachineNode.ListenerError` (by default an `ERROR:` with its stack trace), the
others still hear the record and the actor's step goes on. Godot signals already work that way.

| Signal | Payload | When |
|---|---|---|
| `StateExited(state)` | state id | one per level left, innermost first |
| `StateEntered(state)` | state id | one per level entered, outermost first |
| `StateChanged(from, to, cause)` | innermost ids, cause | once per transition, after the two above |
| `TransitionBlocked(from, to, reason)` | ids, reason | a guard's reason, `missing`, `undeclared`, `done_in_initial`, `empty_stack`, `already_active`, `suspended`, `loop` |

- All four are emitted after the transition is complete; with a hold, after the whole tick, so
  `Machine.Current` and `CurrentState` are where the tick ended. A handler that sends an event or
  fires a trigger never runs inside a transition.
- Ids, not paths: `"run"`, not `"grounded/run"`, so moving a state into a composite later does not
  break listeners. `Machine.CurrentPath` has the path.
- Start emits `StateChanged("", initial, "start")`; `Stop()` emits
  `StateChanged(current, "", "stop")`.
- Push emits `StateEntered` for the pushed states only; the suspended ones get no `StateExited`.
  Pop emits `StateExited` for the popped ones and `StateChanged(popped, resumed, cause)`.
- Removing the active state (`Remove(id)` on the machine) is a normal change with cause
  `removed`; removing a state that is only suspended under a push emits its `StateExited` and no
  `StateChanged`.
- `StringName` compares with a string literal: `if (to == "attack")`.

## Listening without leaks

`Connect()` to a method of the listener is the default: Godot removes the connection when the
listener is freed. When a listener prefers C# events, pair `+=` with `-=` on the tree callbacks:

```csharp
// Tells the player why a dash did nothing; uses += and -= instead of Connect().
using Fsm;
using Godot;

public partial class DashNotReady : Label
{
    [Export] public StateMachineNode Machine { get; set; }

    public override void _EnterTree() => Machine.TransitionBlocked += OnBlocked;

    public override void _ExitTree() => Machine.TransitionBlocked -= OnBlocked;

    private void OnBlocked(StringName from, StringName to, StringName reason)
    {
        if (reason == "cooldown")
            Text = "Dash not ready";
    }
}
```

A listener that subscribes with `+=` and never unsubscribes keeps receiving calls after it is
freed, and the first engine call it makes throws `ObjectDisposedException`. A pooled listener
that leaves and rejoins the tree must subscribe in `_EnterTree()`, not `_Ready()`.

## Editor connections to Fire

Node panel → a signal (a button's `pressed`, an `Area2D`'s `body_entered`) → connect to the
`StateMachine` node → method `Fire` → Advanced → add an extra call argument of type `String` (or
`StringName`) with the trigger name. The scene then holds:

```
[connection signal="pressed" from="RespawnButton" to="Player/StateMachine" method="Fire" binds= ["respawn"]]
```

Signals with arguments (`body_entered(body)`) cannot pass them through `Fire`; connect those to a
method on the actor that sends a typed event instead. Data such as dialogue commands calls
`Fire(command)` from code; an unknown name returns `Unhandled` and shows up in
`Metrics.Unhandled` as `trigger:name`.

## Pausing and tick modes

- The node ticks only while it processes: with the default Process Mode (`Inherit` under a
  `Pausable` root), pausing the tree stops the machine and `TimeInState` with it.
- A pause menu needs its own machine (`Mode = Process`, Process Mode `WhenPaused` or `Always`).
- `Manual` keeps the actor's order (The actor's tick, above): input and timers, stored hits,
  zero the states' velocity, `Tick(delta)`, one `MoveAndSlide()`, then post-move facts.
- Hit-stop or slow motion: tick with the scaled delta the actor already uses; the core never reads
  a clock of its own.
- Freezing one actor (a cutscene, a menu over it) is Godot's own: `ProcessMode = Disabled` on the
  actor stops its tick, its stats, its input and its machine nodes, and it goes on where it was.
  Its Hurtbox still detects, though: drop the hits it reports while frozen, or they all land on
  the first tick after. A thing that takes over on top (a mount) is a pushed state instead (see
  the suspension policy in `core-semantics.md`).

## More than one player

- **Controls per actor.** The actor reads its `PlayerInput` from a source it owns (an
  `IInputSource` with `Read()`, in `logic/`), not from the global `Input`: a controls node in the
  scene reads Godot's actions (with a prefix for a second local player, `"p2_jump"`, and the mouse
  for one player only), and a test, a bot, a tutorial or a replay passes a scripted source. Turn
  off `_UnhandledInput` on a controls node that is not its actor's source: every event that
  reaches C# is one more object for the collector.
- **A name per actor.** Give the core an id and name its machines from it (`player2`,
  `player2_arms`): logs, telemetry rows and the debugger's monitors then tell the players apart.
- **A registry, not "the first node of a group".** Actors add themselves in `_EnterTree()` and
  remove themselves in `_ExitTree()` from a static list; an enemy asks it for the nearest living
  player each tick, with no group search and no array allocated per tick.

## Seeing the state while the game runs

- `StateDebugLabel` shows the path, the stack depth and the last transitions, with `(refused)` on
  blocked ones. It only listens, so deleting it changes nothing.
- `CurrentState` is shown read-only in the Inspector; in a running game, select the node in the
  Remote scene tree.
- `FsmMonitors` (`assets/godot/`), a child of the machine's node, puts its transitions, refusals,
  loops and stack depth in Debugger → Monitors as graphs, under `FSM actor.node`. Add it to the
  machines worth watching (the player, a boss), not to every enemy; it removes its monitors when
  it leaves the tree.
- The nodes are `[GlobalClass]`: they appear in Add Node, and an `[Export] StateMachineNode`
  accepts only them in the Inspector.
- `Machine.ToMermaid()` returns a flowchart: composites as subgraphs, entries as dotted edges from
  their sources (or from `any`), and every transition taken so far with its count. Print it from
  a debug key:

```csharp
// Debug only: F9 prints the player's machine as Mermaid; paste it into a Markdown file.
using Fsm;
using Godot;

public partial class MachineDump : Node
{
    [Export] public StateMachineNode Machine { get; set; }

    public override void _UnhandledInput(InputEvent inputEvent)
    {
        if (inputEvent is InputEventKey { Pressed: true, Keycode: Key.F9 })
            GD.Print(Machine.Machine.ToMermaid());
    }
}
```

## FsmTelemetry

Copy `assets/godot/FsmTelemetry.cs` only into a project with `godot-telemetry`'s `Telemetry`
autoload, and add it as a child of the `StateMachineNode`. Events use the `fsm_` prefix:

| Event | Detail | `data` fields |
|---|---|---|
| `fsm_transition` | 2 (verbose) | `machine`, `actor`, `from`, `to`, `kind` (`change`, `restart`, `push`, `pop`, `start`, `stop`), `cause`, `in_state_ms` |
| `fsm_summary` | 1 (standard) | `machine`, `actor`, `run_ms`, `states` (`{id: {ms, entries}}` for visited states), `transitions`, `blocked`, `refused` (`{reason: count}`), `unhandled`, `loops` |

- `Transitions` is off by default: a player changes state several times a second. Turn it on for
  the player or the game flow in playtest builds (`telemetry/detail=2`), not for every enemy.
- `fsm_summary` is written when the machine stops or the node leaves the tree (an enemy dies, a
  level unloads). Each row counts what happened since the previous one, so a node that leaves the
  tree more than once (moved under a mount with `Reparent()`) writes rows that add up instead of
  counting twice. All durations are integer milliseconds of game time.
- The stats module has its own bridge, `StatsTelemetry` (`fsm_modifier`, `fsm_stats`), in
  `stats-and-modifiers.md`.
- Loop errors reach the log through `GD.PushError`, which the telemetry error logger already
  records as an `error` event.

## A loop in the log

`ERROR: ... machine 'player' stopped a transition loop at a -> b` means one step tried more than
16 transitions (`maxChain` in the machine's constructor). Typical causes: a listener that sends an
event on every `StateChanged`, or two event handlers that hand the same event back and forth. The
machine kept the last state it reached and dropped the rest of that step; read `Machine.Log` for
the chain. `stopped a transition loop at a -> ` with nothing after the arrow is the other limit:
a listener that answers every `TransitionBlocked` with another send, cut after 8 × `maxChain`
queued requests.

## Gotchas of the node

- **`TransitionBlocked` fires every frame** → an entry's state has a guard that keeps refusing
  while the condition stays true. Put that condition in the entry's `When()` instead.
- **A click on a HUD button also attacks, fires or switches weapons** → the actor read a
  mouse-bound action with `Input.IsActionJustPressed()`, which is true even when a `Control` took
  the click. Note mouse-bound presses in `_UnhandledInput()` and hand them to the next
  `PlayerInput`; tests then press with `Input.ParseInputEvent(new InputEventAction {...})`
  (`Input.ActionPress()` makes no event), which takes effect at the next frame.
- **`ERROR: Can't change this state while flushing queries`** (or `Function blocked during in/out
  signal`) when a hit lands → the hurtbox's `area_entered` sent the event at once, so `Exit()` and
  `Enter()` changed shapes, areas or a carried body while Godot was flushing collisions. The
  callback only records the hit; the next `Step()` delivers it (Pattern 5).
- **`ObjectDisposedException` in a signal handler after a HUD was freed** → it subscribed with `+=`
  to a `StateMachineNode` signal, a plain C# event that Godot does not clean up. Use `Connect()`, or
  pair `+=` in `_EnterTree()` with `-=` in `_ExitTree()`.
- **The machine never moves, or the node emits nothing** → the actor never calls `Step()`,
  `Run(core.Brain)` was never called, or the run used the previous build (`dotnet build` first).
- **A state ends when its animation ends, and sometimes never** → looping clips never emit
  `animation_finished`. Time states with `TimeInState`; animation only follows `StateChanged`.

## Godot facts it relies on

- Since 4.3 a node script may derive from a generic `Node` base, but the attached script must be a
  closed non-generic class (GD0402 also rejects generic `[GlobalClass]`): hence `StateMachineNode`.
- `[Signal]` parameters must be Variant-compatible (GD0202), so signals carry `StringName` ids and
  the full `TransitionRecord` travels on a C# event. Typed `EmitSignalX()` exists since 4.4.
- `Connect()` to a listener's method is removed when the listener is freed (checked on 4.8).
- Inside `area_entered` (4.8): changing `Monitorable`, a shape's `Disabled`, adding an area or
  reparenting a body logs `ERROR:`; the same change in the next tick does not.
- `CurrentState` updating live in the Remote tree was not checked headless.
- `[Signal]` delegates declared in another file of a partial node class (`StateMachineNode.Stats.cs`)
  are generated and emitted like the ones in the main file (checked on 4.8).
