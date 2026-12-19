# Advanced state machines (Godot 4.8)

Depth companion to `godot-state-machines`. Every script here builds on `assets/state.gd` and
`assets/state_machine.gd`, uses `class_name` (run `godot --headless --import` once on a fresh
checkout), and was run headless on 4.8.

Contents: the full player · pushdown interruptions (pause on top of play) · a nested machine
inside a Grounded state · two machines on one actor · timed steps with await · handing data
to the next state · a debug label · design notes from Celeste and the official demo

## The full player

`player.gd` owns everything the states share: tuning, the facing direction, the coyote timer
and the single `move_and_slide()`. Its `StateMachine` has `drive_physics` off and
`initial_state` set to Fall. Every state node is marked Access as Unique Name, and
`player_state.gd` and `jump.gd` are SKILL.md Pattern 3.

```gdscript
# player.gd: the actor owns what every state shares, and moves once per tick.
class_name Player
extends CharacterBody2D

@export var speed := 200.0
@export var jump_velocity := -400.0
@export var dash_speed := 600.0
@export var dash_time := 0.15
@export var coyote_time := 0.1

var facing := 1.0
var coyote_left := 0.0      # counts on across state changes, so it lives here

@onready var machine: StateMachine = $StateMachine   # drive_physics is off in the scene

func _physics_process(delta: float) -> void:
    coyote_left = coyote_time if is_on_floor() else maxf(coyote_left - delta, 0.0)
    machine.physics_update(delta)   # the state sets velocity and picks the next state
    move_and_slide()                # then the body moves, once per tick

func move_axis() -> float:
    var axis := Input.get_axis("move_left", "move_right")
    if axis != 0.0:
        facing = signf(axis)
    return axis
```

```gdscript
# idle.gd
extends PlayerState

func physics_update(delta: float) -> State:
    player.velocity.x = move_toward(player.velocity.x, 0.0, player.speed)
    apply_gravity(delta)
    if not player.is_on_floor():
        return fall
    if Input.is_action_just_pressed("jump"):
        return jump
    if player.move_axis() != 0.0:
        return run
    return common_exits()
```

```gdscript
# run.gd
extends PlayerState

func physics_update(delta: float) -> State:
    var axis := player.move_axis()
    player.velocity.x = axis * player.speed
    apply_gravity(delta)
    if not player.is_on_floor():
        return fall
    if Input.is_action_just_pressed("jump"):
        return jump
    if axis == 0.0:
        return idle
    return common_exits()
```

```gdscript
# fall.gd
extends PlayerState

func physics_update(delta: float) -> State:
    var axis := player.move_axis()
    player.velocity.x = axis * player.speed
    apply_gravity(delta)
    if Input.is_action_just_pressed("jump") and player.coyote_left > 0.0:
        return jump                          # coyote time: just walked off a ledge
    if player.is_on_floor():
        return idle if axis == 0.0 else run
    return common_exits()
```

```gdscript
# dash.gd
extends PlayerState

func enter(_previous: State) -> void:
    player.velocity = Vector2(player.facing * player.dash_speed, 0.0)

func physics_update(_delta: float) -> State:
    if machine.time_in_state < player.dash_time:
        return null                          # no gravity or steering mid-dash
    return idle if player.is_on_floor() else fall
```

Adding a wall jump is one new state plus one line in Fall (`if player.is_on_wall() and
Input.is_action_just_pressed("jump"): return wall_jump`); Dash and the others do not change.

## Pushdown interruptions (pause on top of play)

A pushdown machine remembers what an interruption interrupted. Use it where the resumed
state should carry on unchanged: pause, inventory, dialogue, an enemy's stagger. For player
movement after a hit, choose Idle or Fall from the floor instead; the state the hit
interrupted (a Jump) is usually no longer true.

```gdscript
# stack_state_machine.gd: interruptions that return to whatever they interrupted.
class_name StackStateMachine
extends StateMachine

var _stack: Array[State] = []

## Enters next now and remembers the current state to come back to.
func push(next: State) -> void:
    if current != null and current != next:
        _stack.push_back(current)
    transition_to(next, true)

## The state to return to: the last one push() interrupted, or initial_state.
func pop_state() -> State:
    return _stack.pop_back() if not _stack.is_empty() else initial_state
```

The resumed state's `enter()` runs again with the interruption as `previous`, so exits and
enters always pair up. A state that starts something on entry checks `previous` to tell a
fresh start from a resume. A game-flow machine (an autoload scene with `process_mode` Always,
so it still runs while the tree is paused):

```gdscript
# playing.gd
extends State

@export var level_path := "res://levels/level_1.tscn"
@onready var paused: State = %Paused

func enter(previous: State) -> void:
    if previous == paused:
        return                               # resuming: the level is still loaded
    get_tree().change_scene_to_file(level_path)

func handle_input(event: InputEvent) -> State:
    if event.is_action_pressed("ui_cancel"):
        (machine as StackStateMachine).push(paused)   # switches now
    return null
```

```gdscript
# paused.gd
extends State

func enter(_previous: State) -> void:
    get_tree().paused = true

func exit(_next: State) -> void:
    get_tree().paused = false

func handle_input(event: InputEvent) -> State:
    if event.is_action_pressed("ui_cancel"):
        return (machine as StackStateMachine).pop_state()
    return null
```

Title and GameOver states follow the same shape; GameOver's `enter()` shows the results
screen, and its input returns Title.

## A nested machine inside a Grounded state

When several states share the same exits, give them a parent state with its own machine. The
parent checks the shared exits once, then ticks the child machine. Scene:
`StateMachine > %Grounded > StateMachine (autostart off, drive_physics off) > %Idle, %Run`,
next to `%Jump`, `%Fall` and `%Dash`.

```gdscript
# grounded.gd: everything on the floor. Idle and Run only choose the horizontal speed.
extends PlayerState

@onready var sub: StateMachine = $StateMachine

func enter(_previous: State) -> void:
    sub.actor = machine.actor
    sub.start()

func exit(_next: State) -> void:
    sub.stop()

func physics_update(delta: float) -> State:
    if not player.is_on_floor():             # exits every grounded state shares, once
        return fall
    if Input.is_action_just_pressed("jump"):
        return jump
    sub.physics_update(delta)
    return common_exits()
```

```gdscript
# grounded_idle.gd: a child state. It returns only its siblings; Grounded owns the rest.
extends PlayerState

func physics_update(_delta: float) -> State:
    player.velocity.x = move_toward(player.velocity.x, 0.0, player.speed)
    return run if player.move_axis() != 0.0 else null
```

`grounded_run.gd` is the mirror image (`player.velocity.x = player.move_axis() *
player.speed`, `return idle` when the axis is 0). Fall and Jump return `grounded`, never
`idle`: a child machine only accepts its own children, and `transition_to()` reports any
other state as "not a child state of this machine".

Inheritance gives a lighter form of the same sharing: the official demo's `OnGround` script
handles the jump input, and `Idle` and `Move` extend it and call `super.handle_input()`. Use
inheritance when the shared part is code; use a nested machine when the shared part is a
set of transitions with its own sub-states.

## Two machines on one actor

Movement and weapon states are independent: running does not decide whether the sword is
swinging. Give the player two `StateMachine` children (`Movement`, `Weapon`), each with its own
states and `initial_state`. A state that must know about the other machine compares node
references: `if player.movement.current == player.movement_dash: return null` (blocks an
attack mid-dash). Avoid comparing state names.

## Timed steps with await

`time_in_state` covers most timing (Dash above). For a sequence of steps, an `await` reads
better, but the state may be left while it waits. Count visits and stop when the visit
changed:

```gdscript
# charge.gd: wind up, then lunge. The waits stop if the state is left meanwhile.
extends PlayerState

var _visit := 0

func enter(_previous: State) -> void:
    _visit += 1
    _sequence(_visit)

func _sequence(visit: int) -> void:
    player.velocity = Vector2.ZERO
    await get_tree().create_timer(0.2, false).timeout   # false: also waits while paused
    if visit != _visit or machine.current != self:
        return                                           # left, or left and re-entered
    player.velocity.x = player.facing * player.dash_speed

func physics_update(_delta: float) -> State:
    return fall if machine.time_in_state > 0.5 else null
```

## Handing data to the next state

`enter(previous)` receives the state that was left, and `exit(next)` the state that comes
next. Read what you need from it (`if previous == run:` keep the run speed for the jump)
rather than adding flags. The official demo does the same with an `initialize()` call on the
next state before switching; Celeste reads its machine's previous state when a dash starts.

## A debug label

```gdscript
# state_label.gd on a Label above the actor: shows the live state while testing.
extends Label

@export var machine: StateMachine

func _ready() -> void:
    machine.state_changed.connect(func(_from: State, to: State) -> void: text = to.name)
```

## Design notes from Celeste and the official demo

- **Celeste keeps one big player class.** Its states are integer ids with update, begin, end
  and coroutine callbacks, and update returns the next id, the idea behind
  `physics_update() -> State`. Its developers say they would not split those states into
  classes, because the states share so much data and order that separate files would turn
  into a web of references. They do say the cutscene and intro states should have been a
  separate entity rather than player states.
- **Celeste ticks shared timers outside the states** (jump grace, variable jump, dash
  cooldown) and checks global transitions such as entering water in the player's own update,
  not inside each state. The actor in "The full player" keeps its timer the same way.
- **The official demo uses one node per state**, a stack for interruptions (stagger, attack,
  jump return to what they interrupted), and inheritance (`Motion` > `OnGround` > `Idle`) for
  shared input. Its transitions are strings checked against a dictionary; the templates
  here use node references, so a missing state fails when the scene loads.
- **Both forward only what the active state needs.** The machine is the only node with engine
  callbacks; the states never define `_physics_process()`.
