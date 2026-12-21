---
name: godot-state-machines
description: >
  Godot 4 state machines in GDScript: enum and match for a few states, reusable StateMachine and
  State nodes with enter/exit and queued transitions, player states (idle, run, jump, fall, dash),
  pushdown and nested states, game flow, and a headless checker. Use when a controller piles up
  is_jumping/is_dashing flags, adding a dash breaks the wall jump, or an enemy, door, menu or game
  needs states. Not for an engine-free C# core with xUnit tests and telemetry
  (`godot-csharp-state-machines`), choosing FSM vs behaviour tree (`game-ai`), AnimationTree graphs
  (`godot-animation`) or jump feel (`platformer`).
---

# Godot State Machines (4.x)

Replace piles of boolean flags with explicit states: one state active at a time, each with
its own enter, tick and exit, and transitions in one place. Targets **Godot 4.8**; the node
templates need 4.5+ for `@abstract`. Check `config/features` in `project.godot` first.

## When to use

- A player, enemy, boss, door, turret, NPC, dialogue box, menu stack or the whole game
  (title, playing, paused, game over) switches between distinct behaviours.
- Flags such as `is_jumping`, `is_dashing` and `is_attacking` keep growing, and fixing one
  combination breaks another ("added a dash, now the wall jump fails").

**Not this skill:** whether an AI should be an FSM, a behaviour tree or utility scoring, and
perception or steering → `game-ai`; which animation plays and how clips blend →
`godot-animation` (`AnimationTree`); jump arcs, coyote time and buffering numbers →
`platformer`; `CharacterBody2D` mechanics → `godot-2d-movement`. A C# project that wants one
engine-free machine for every actor, unit-tested with `dotnet test`, → `godot-csharp-state-machines`.

## Workflow

1. **List the states before writing code.** Read the controller and name each mode the
   object can be in; every boolean that blocks another action is a missing state. Write the
   transitions as a table (from, event, to). If two states would check different things
   about the same moment, split them: a jump that looks for the floor while still on it ends
   at once, so use Jump (rising) and Fall (watches for the floor).
2. **Pick the shape** (table below). Start with `enum` + `match` for a handful of tightly
   coupled states; move to node states when states need their own exports, reuse, or a
   designer should see them in the scene tree.
3. **For node states, copy the templates.** Put `assets/state_machine.gd` and
   `assets/state.gd` in the project (for example `res://state_machine/`). Add a
   `StateMachine` node under the actor, add one `State` node per state under it, mark each
   state **Access as Unique Name**, and set `initial_state` in the Inspector.
4. **Keep shared work out of the states.** Timers that must survive a transition (coyote
   time, jump buffer, cooldowns), the single `move_and_slide()`, and exits that apply from
   every state (death, hurt, water) belong to the actor or a parent state, checked before
   the state runs.
5. **Transition by returning the next state.** `physics_update()` and `handle_input()`
   return a `State` or `null`; the machine switches after the call returns, so no state code
   runs after its state was left. Outside events (a hit, a cutscene) call
   `machine.transition_to(state)`; cutscenes set `machine.locked = true`.
6. **Let animation follow.** Start the clip or `travel()` the `AnimationTree` from
   `enter()`. The logic machine decides; the animation graph never changes gameplay state.
7. **Check before you finish.**
   - Run `godot --headless --path <project> --script <this skill>/assets/check_state_machine.gd -- res://player.tscn`.
     Exit 0 means every machine has a valid `initial_state` and entered it; exit 1 lists the
     errors. `WARNING` lines flag states that define engine callbacks, children that are not
     states, and states that flip back and forth. It prints each machine's transition path.
   - Prove the transitions with a scripted test (Pattern 4): press actions, wait physics
     frames, compare the recorded path. `godot-gdscript-headless-testing` runs it in CI.
   - Grep the run log for `SCRIPT ERROR` and `is not a child state`; a missing action
     name prints `The InputMap action "..." doesn't exist`.

## Which shape fits

| Shape | Pick it when | Example |
|---|---|---|
| `enum` + `match` in the actor | Up to about six states that share most data and must run in a strict order | door, turret, a small player (Pattern 1) |
| `StateMachine` + `State` nodes | States need exports, reuse across actors, or many abilities | player with dash and wall jump, bosses (Patterns 2-3) |
| Pushdown (stack) | An interruption must return to whatever it interrupted | hurt, stagger, pause, dialogue (reference) |
| Nested machine in a state | Several states share exits: every grounded state can jump or fall | Grounded with Idle and Run inside (reference) |
| `RefCounted` states | Hundreds of agents with no node per state | crowds, AI agents: `game-ai` |
| Engine-free C# core | A C# project shares one tested machine across actors, with signals and telemetry | `godot-csharp-state-machines` |
| `AnimationTree` state machine | Choosing and blending clips | `godot-animation`; it follows the logic machine |

One script is not a failure: Celeste's player keeps its states in one large class on purpose,
because its movement states share timers and depend on a tight order of operations. Split
states into nodes when they are independent; keep them together when they are not.

## Patterns

### 1. A few states with enum and match

```gdscript
extends CharacterBody2D

signal state_changed(to: State)

enum State { IDLE, RUN, JUMP, FALL }

@export var speed := 200.0
@export var jump_velocity := -400.0

var state := State.FALL          # the first move_and_slide() lands it (see Gotchas)

func _physics_process(delta: float) -> void:
    var next := _update_state(delta)
    if next != state:
        _change_state(next)
    move_and_slide()

## Runs the current state for one tick and returns the state for the next tick.
func _update_state(delta: float) -> State:
    var axis := Input.get_axis("move_left", "move_right")
    velocity.x = axis * speed                    # work every state shares stays outside
    if not is_on_floor():
        velocity += get_gravity() * delta
    match state:
        State.IDLE, State.RUN:
            if not is_on_floor():
                return State.FALL
            if Input.is_action_just_pressed("jump"):
                return State.JUMP
            return State.IDLE if axis == 0.0 else State.RUN
        State.JUMP:
            if velocity.y >= 0.0:                # apex; Jump never asks for the floor
                return State.FALL
        State.FALL:
            if is_on_floor():
                return State.IDLE if axis == 0.0 else State.RUN
    return state

func _change_state(next: State) -> void:
    # Exit work for the old state goes here, in a match on `state`.
    state = next
    if state == State.JUMP:                      # enter work
        velocity.y = jump_velocity
    state_changed.emit(state)                    # play the matching animation from here
```

### 2. Reusable node states

```
Player (CharacterBody2D, player.gd)
└── StateMachine (state_machine.gd; initial_state = Fall, drive_physics off)
    ├── %Idle  (idle.gd extends PlayerState)
    ├── %Run   (run.gd)
    ├── %Jump  (jump.gd)
    ├── %Fall  (fall.gd)
    └── %Dash  (dash.gd)
```

| `StateMachine` member | What it does |
|---|---|
| `initial_state`, `actor`, `autostart`, `drive_physics` | Exports: first state, the controlled node (defaults to the parent), start on ready, tick physics itself |
| `current`, `previous`, `time_in_state`, `locked` | Live data; `time_in_state` is physics seconds since `enter()` |
| `start()` / `stop()` | Enter `initial_state` / exit without entering another |
| `transition_to(state, force := false)` | Switch now; queued when called from `enter()`/`exit()`; same state or `locked` ignored unless forced |
| `physics_update(delta)` | Tick the current state and apply the state it returns |
| `state_changed(from, to)` | Signal for animation, debug labels and tests |

A `State` overrides only what it needs: `enter(previous)`, `exit(next)`,
`physics_update(delta) -> State`, `update(delta)` for visuals and `handle_input(event) -> State`.
The machine forwards `_physics_process`, `_process` and `_unhandled_input` to the active state
only.

### 3. A typed family of player states

```gdscript
# player_state.gd: what every player state shares.
@abstract
class_name PlayerState
extends State

## The machine's actor, typed, so the editor checks and completes player members.
var player: Player:
    get:
        return machine.actor as Player

# Sibling states by unique name: a typo fails when the scene loads, not mid-jump.
@onready var idle: State = %Idle
@onready var run: State = %Run
@onready var jump: State = %Jump
@onready var fall: State = %Fall
@onready var dash: State = %Dash

func apply_gravity(delta: float) -> void:
    player.velocity += player.get_gravity() * delta

## Exits every grounded and airborne state shares, written once.
func common_exits() -> State:
    if Input.is_action_just_pressed("dash"):
        return dash
    return null
```

```gdscript
# jump.gd
extends PlayerState

func enter(_previous: State) -> void:
    player.velocity.y = player.jump_velocity
    player.coyote_left = 0.0                 # this jump used up the grace period

func physics_update(delta: float) -> State:
    player.velocity.x = player.move_axis() * player.speed
    apply_gravity(delta)
    if player.velocity.y >= 0.0:             # apex: from here Fall watches for the floor
        return fall
    return common_exits()
```

The reference has `player.gd` and the Idle, Run, Fall and Dash states. The player ticks the
machine itself (`drive_physics` off), then calls `move_and_slide()` once, so every state's
velocity change lands in the same tick.

### 4. Headless test of a transition path

```gdscript
# res://tests/test_player_states.gd: Godot 4.8, run with --headless --script.
extends SceneTree

func _initialize() -> void:
    _run.call_deferred()

func _run() -> void:
    var level: Node = load("res://tests/flat_floor.tscn").instantiate()  # a player on a floor
    root.add_child(level)
    var machine: StateMachine = level.get_node("Player/StateMachine")
    var path: Array[String] = []
    machine.state_changed.connect(func(_from: State, to: State) -> void: path.append(str(to.name)))
    for i in 30:
        await physics_frame                       # spawn in Fall, land in Idle
    path.clear()
    Input.action_press("jump")
    for i in 2:
        await physics_frame                       # the press is read on the next tick
    Input.action_release("jump")
    for i in 90:
        await physics_frame
    var ok := path == ["Jump", "Fall", "Idle"]
    if not ok:
        push_error("expected Jump, Fall, Idle; got %s" % [path])
    quit(0 if ok else 1)
```

## Gotchas

- **The first state's `enter()` never runs** → the code assigned `current = idle` instead of
  transitioning. Start through `transition_to()` (the template's `start()` does), deferred so
  the actor's `_ready()` has run.
- **A state that starts on the floor drops into Fall for one tick at spawn** →
  `is_on_floor()` describes the last `move_and_slide()`, and none has run yet. Start in Fall
  and let the first move land the body, or have Idle ignore the floor until it has moved once.
- **The jump ends the moment it starts** → the jump state checks `is_on_floor()` on the tick
  it left the ground. Split Jump and Fall; only Fall looks for the floor.
- **Every state runs at once** → state nodes define `_physics_process()`, `_process()` or
  `_input()`, which Godot calls whether the state is active or not. Override
  `physics_update()`, `update()` and `handle_input()` instead; the checker warns about this.
- **Changing state inside `enter()` or `exit()` runs exits twice or skips an enter** → the
  change re-entered the machine. The template queues it until the call returns.
- **Code after a transition still runs** → it called `transition_to()` in the middle of
  `physics_update()` and carried on. Return the next state instead, or `return` right after.
- **A transition to a misspelled state fails only when reached** → states are looked up by
  string. Reference them as nodes (`%Fall`, or an `@export var fall: State`), so a typo stops
  the scene from loading, and run the checker.
- **Coyote time or a cooldown resets on every transition** → the timer lives in a state. Keep
  timers that span states on the actor (Pattern 3's `coyote_left`).
- **Dash re-pressed during Dash does nothing** → `transition_to()` ignores the current state.
  Pass `force = true` to restart it, or keep a cooldown on the actor.
- **Cutscene and tutorial states clutter the player** → scripted walks and intros are not
  player states. Lock the machine (`locked = true`) and drive the body from a separate
  cutscene controller or a swapped input brain (`godot-2d-movement` reference).
- **States flip back and forth at a boundary** → enter and exit use the same threshold. Give
  them separate thresholds, or wait a minimum `time_in_state` before leaving.
- **The logic machine and an `AnimationTree` disagree** → both decide state. Let the code
  machine decide and `travel()` from `enter()`; keep gameplay out of animation transitions.

## References

- Read `references/advanced-states.md` for the full player (`player.gd`, Idle, Run, Fall,
  Dash), pushdown interruptions (hurt, pause) with `push()` and `pop_state()`, a nested
  machine inside a Grounded state, two machines on one actor, a game-flow machine, timed
  steps with `await` that stop when the state is left, data handed from one state to the
  next, and a debug label.
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to `project.godot`):
  every pattern above and in the advanced reference in C#, and the C# traps.
- `assets/state.gd` and `assets/state_machine.gd` are the templates for step 3;
  `assets/State.cs` and `assets/StateMachine.cs` are the C# ones.
- `assets/check_state_machine.gd` is the headless check for step 7; `--help` shows the options.

## Related skills

- `game-ai`: choosing FSM, behaviour tree or utility AI, plus perception and steering.
- `ai-behavior-trees-utility-ai`: behaviour trees and utility scoring once states stop fitting.
- `godot-csharp-state-machines`: plain C# states, xUnit tests, signals and telemetry for C# projects.
- `godot-2d-movement`: the `CharacterBody2D` calls the movement states make.
- `godot-animation`: `AnimationTree` state machines that play the clips.
- `platformer`: coyote time, jump buffering and jump arcs on top of these states.
- `godot-signals-groups`: connecting `state_changed` to UI and audio.
- `godot-gdscript-headless-testing`: running Pattern 4 in CI.

## Version notes

Last verified: 2026-12-19 on Godot 4.8-stable: the templates, the checker and Patterns 1, 3
and 4 run headless in the repo's tests, and the reference's player, pushdown and nested
machine pass the same harness.

- `@abstract` classes (used by `State` and `PlayerState`) exist since 4.5. On older 4.x,
  delete the annotation; nothing else changes.
- Exporting a custom `Node` type (`@export var initial_state: State`) works since 4.0.
- C#: Godot 4.8 .NET with .NET 10; the C# templates and every block in `references/csharp.md`
  build and run in `tests/test_csharp_state_machines.py`.

Sources: [GDScript reference: @abstract](https://docs.godotengine.org/en/stable/classes/class_%40gdscript.html),
[Using AnimationTree](https://docs.godotengine.org/en/stable/tutorials/animation/animation_tree.html),
[official hierarchical FSM demo](https://github.com/godotengine/godot-demo-projects/tree/master/2d/finite_state_machine),
[Celeste player source and notes](https://github.com/NoelFB/Celeste/tree/master/Source/Player)
(design reference; no code copied),
[Game Programming Patterns: State](https://gameprogrammingpatterns.com/state.html).
