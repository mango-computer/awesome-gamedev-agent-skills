---
name: godot-signals-groups
description: >
  Godot 4 signals and node groups: which built-in signal to use (Area, Timer, Button,
  animation, tree lifecycle), typed custom signals, connect() with Callables, one-shot and
  deferred connections, event-bus autoloads and call_group broadcasts. Use when nodes must talk
  without hard references, a handler fires twice or never, or the log says "already connected".
  Not for GDScript syntax (`godot-gdscript`) or autoload setup (`godot-nodes-scenes`).
---

# Godot Signals & Groups (4.x)

Decouple nodes with signals and act on many nodes at once with groups, instead of
hard-coding references between scenes. Targets **Godot 4.8** (see Version notes).

## When to use

- A node must announce "something happened" (player died, item picked up, wave
  cleared) without holding references to its listeners.
- A whole category of nodes needs one call ("pause all enemies", "save every
  checkpoint").
- Code polls in `_process()` for something the engine already announces (an area entered,
  a clip ended, a button toggled, a node left the tree), or nobody knows which built-in
  signal covers an event.

**When *not* to use:** general GDScript syntax → `godot-gdscript`; scene structure and
autoload registration → `godot-nodes-scenes`.

## Core workflow

1. **Decide the direction.** A child or sub-scene *emits* upward; the parent *connects*.
   The child stays reusable and ignorant of who listens. Calling down into a child you own
   is a plain method call, not a signal ("call down, signal up").
2. **Look for a built-in signal first** (table below, catalog in the reference). Declare a
   custom signal only for an event the engine does not know about, typed, and `emit()`
   exactly the declared arguments.
3. **Connect with a Callable** (`sig.connect(_on_sig)`). Use `CONNECT_ONE_SHOT` for
   fire-once and `bind()` to pass extra context.
4. **Editor connections and groups are plain text in the `.tscn`**, so you can read and
   write them without the Node dock:

   ```ini
   [node name="Goblin" type="CharacterBody2D" parent="Enemies" groups=["enemies"]]

   [connection signal="pressed" from="UI/StartButton" to="." method="_on_start_pressed"]
   ```

   `from`/`to` are paths relative to the scene root, and the `method` must exist on the
   `to` node's script.
5. **Use groups for broadcast**: `add_to_group()`, then `get_tree().call_group(...)` or
   iterate `get_nodes_in_group(...)`.
6. **For cross-scene events, put signals on an autoload** (event bus, see the reference).
7. **Check before you finish.**
   - If you edited `.tscn` connections, run the `godot-nodes-scenes` skill's
     `scripts/check_godot_project.py <project-dir>`; it reports `[connection]` entries
     whose `from`/`to` node does not exist. It does not check method names, and Godot does
     not report a missing one either (see Gotchas).
   - Prove the wiring at runtime with a headless test (Pattern 4), or smoke-run the scene
     and grep the log:

     ```bash
     godot --headless --path . --fixed-fps 60 --quit-after 300 --scene res://level.tscn > run.log 2>&1
     grep -nE "^ *(SCRIPT ERROR|ERROR):" run.log   # signal errors print as ERROR: lines
     ```

     Trace a specific emission, receiver and effect. Reload the scene and check the count.
     Duplicate connections and stale listeners often surface only on the second run.

## Kinds of signals and when each fits

| Kind | Example | Use it when |
|---|---|---|
| Built-in node signal | `body_entered`, `timeout`, `pressed`, `animation_finished` | The engine already detects the event; connect instead of polling in `_process()` |
| Lifecycle signal | `tree_exiting`, `ready`, `child_entered_tree` | Cleanup or a registry must follow nodes as they are added and freed |
| Custom signal | `signal died`, `signal changed(current: int, maximum: int)` | A scene reports its own events to whoever owns it (Patterns 1, 5) |
| Event-bus signal | `Events.coin_collected.emit(1)` on an autoload | Unrelated systems in different scenes react to one event |
| `Resource.changed` | `stats.changed.connect(_refresh)` | Several nodes show one data resource that changes at runtime |
| Awaited signal | `await anim.animation_finished` | Sequencing one-off steps in a coroutine (cutscenes, wait a frame) |
| Editor connection | a `[connection]` line in the `.tscn` | Wiring inside one scene that a designer may re-route |
| Notification, no signal | `NOTIFICATION_WM_CLOSE_REQUEST` in `_notification()` | The engine event has no signal: window close, app paused, language changed |

Input arrives through callbacks (`_input()`, `_unhandled_input()`), not signals, except
`Control.gui_input` and `CollisionObject2D.input_event`.

## Patterns

### 1. Emit upward, connect from the parent

```gdscript
# coin.gd (reusable pickup; knows nothing about the player or HUD)
extends Area2D
signal collected(value: int)

func _ready() -> void:
    body_entered.connect(_on_body_entered)

func _on_body_entered(body: Node2D) -> void:
    if body.is_in_group("player"):
        collected.emit(10)
        queue_free()
```

```gdscript
# level.gd (the parent wires coins to game state)
func _ready() -> void:
    for coin in get_tree().get_nodes_in_group("coins"):
        coin.collected.connect(_on_coin_collected)

func _on_coin_collected(value: int) -> void:
    GameState.add_score(value)
```

### 2. One-shot and bound arguments

```gdscript
func _ready() -> void:
    $Door.opened.connect(_on_door_opened, CONNECT_ONE_SHOT)   # auto-disconnects
    # bind() appends its arguments after the signal's own arguments.
    $RedButton.pressed.connect(_on_button.bind("red"))

func _on_button(color: String) -> void:
    print("Pressed the %s button" % color)
```

### 3. Groups: broadcast to many nodes

```gdscript
func pause_all_enemies() -> void:
    get_tree().call_group("enemies", "set_paused", true)   # skips nodes without the method
```

### 4. Headless test that a signal reaches its handler once

```gdscript
# res://tests/test_signals.gd
extends SceneTree

func _initialize() -> void:
    var level: Node = load("res://level.tscn").instantiate()
    root.add_child(level)                          # parent _ready() connects the coins
    await process_frame
    var coin: Node = get_first_node_in_group("coins")
    var failed := 0
    if coin == null or coin.collected.get_connections().size() != 1:
        failed += 1
        push_error("coin.collected should have exactly one connection")
    print("Results: %d failed" % failed)
    quit(1 if failed > 0 else 0)
```

Run it with `godot --headless --path . --script res://tests/test_signals.gd` and read the
exit code. To check the handler's effect, emit the signal in the test and assert on the
state it should change.

### 5. A value that announces its changes

```gdscript
# health.gd: the HUD and the death logic listen; Health calls neither of them.
class_name Health
extends Node

signal changed(current: int, maximum: int)
signal depleted

@export var maximum := 5
var current := 0:
    set(value):
        var clamped := clampi(value, 0, maximum)
        if clamped == current:
            return                      # no signal when nothing changed
        current = clamped
        changed.emit(current, maximum)
        if current == 0:
            depleted.emit()

func _ready() -> void:
    current = maximum
```

```gdscript
# health_bar.gd: connect, then read the value once, because the first emission may be over.
extends ProgressBar

@export var health: Health

func _ready() -> void:
    health.changed.connect(_on_health_changed)
    _on_health_changed(health.current, health.maximum)

func _on_health_changed(current: int, maximum: int) -> void:
    max_value = maximum
    set_value_no_signal(current)        # does not fire this bar's own value_changed
```

For data shared by many nodes, put the setter on a `Resource` and call `emit_changed()`
instead; every holder can then connect to its `changed` signal.

## Gotchas

- **3.x connect signature is gone.** `connect("died", self, "_on_died")` →
  `died.connect(_on_died)`. `Object.connect("died", Callable(self, "_on_died"))` still
  works; the method-name string form does not. Prefer `died.emit()` over
  `emit_signal("died")`: a misspelled signal name is then a parse error, not a runtime one.
- **Connecting the same method twice** prints "Signal '...' is already connected to given
  callable" and keeps one connection. A new lambda each time is a *different* Callable, so
  it stacks silently and the handler fires once per connect. Keep the lambda in a variable,
  or guard with `if not sig.is_connected(cb):`.
- **A lambda outlives the nodes it captures.** Godot removes a connection when the emitter
  or the Callable's owner is freed, but a lambda belongs to the script that created it; one
  that captures a node freed later keeps firing and errors. Connect listener methods, or
  disconnect stored lambdas yourself.
- **Argument mismatch fails at emit time.** `emit()` does not validate arguments against
  the `signal` declaration; a handler with a different count logs "Error calling from
  signal ... Method expected N argument(s)". Declare typed params and emit exactly those.
- **Groups are global to the SceneTree**, not per scene. Two levels using the same group
  name share membership; namespace names if that matters.
- **`call_group` silently ignores nodes lacking the method**, so a typo fails quietly.
  Prefer a typed signal when the contract matters.
- **A `[connection]` to a method that doesn't exist fails silently**: the scene loads, the
  connection is made and emitting prints no error, so neither the checker nor a smoke run
  sees it. Check each `method=` against a `func` in the `to` node's script, or assert in a
  headless test that no node in the instanced scene has a dead incoming connection: for
  each `n` in `[scene] + scene.find_children("*", "", true, false)`, count every `c` in
  `n.get_incoming_connections()` where `not c.callable.is_valid()`.
- **Handlers that change the tree during physics** ("flushing queries" errors) → connect
  with `CONNECT_DEFERRED` or `call_deferred` the change.
- **A listener misses the first value** → the emitter sent it from its own `_ready()`, which
  runs before the listener's `_ready()` connects (children are ready before parents). Read
  the current value once after connecting (Pattern 5).
- **`await` on `animation_finished`, `Tween.finished` or `AudioStreamPlayer.finished` never
  returns** → looping clips, sprites and infinitely looping tweens never emit it, and
  `stop()` does not emit `finished`. Listen to `animation_looped` or `loop_finished`, or emit
  your own signal where you stop.
- **`Resource.changed` never fires for a custom resource** → script `@export` fields do not
  emit it. Call `emit_changed()` in their setters.
- **A settings handler fires while the screen loads its values** → setting `value` or
  `button_pressed` from code emits `value_changed` or `toggled`. Load with
  `set_value_no_signal()` / `set_pressed_no_signal()`.
- **`input_event` on objects inside a `SubViewport` never fires** → a `SubViewport` starts
  with `physics_object_picking` off (the root viewport has it on). Turn it on, and keep
  `input_pickable` on the object.
- **Code breaks as soon as a node moves** → it reaches the listener through
  `get_parent().get_parent()`. Emit a signal and let the owner connect, or hand the
  reference in with `@export`.

## References

- Read `references/built-in-signals.md` when you need the engine's signal for an event and
  what keeps it silent: node lifecycle, physics and areas, timers and tweens, animation, UI
  controls, windows and gamepads, audio, particles, navigation, networking, resources, and
  the notifications that cover events with no signal.
- Read `references/signal-patterns.md` when you need every connection flag, `unbind()`,
  awaiting a signal with a timeout, safe disconnection and lambda lifetime, the full
  groups API, an autoload event bus, or the choice between a direct call, a signal, a group
  and an event bus.
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to `project.godot`):
  C# events against `Connect()`, handler lifetimes, every pattern in both references, and
  the C# traps.

## Related skills

- `godot-gdscript` for signal and `await` syntax.
- `godot-nodes-scenes` for autoloads used as global event buses, and the checker.
- `godot-gdscript-headless-testing` to keep Pattern 4 in CI.
- `game-ai` and `godot-state-machines` for state machines that drive and consume these events.

## Version notes

Last verified: 2026-12-19 against Godot 4.8-stable: its GDScript snippets were compile-checked on a 4.8 headless binary,
with errors only for names your project supplies, the timeout helper included, and the
messages below match the 4.8 source. The signal names and arguments in
`references/built-in-signals.md` were listed from the 4.8 `ClassDB`, and the ordering and
"never emitted" claims were reproduced in a headless 4.8 run.

- Variadic rest parameters (`..._args`), used by the reference's timeout helper, exist
  since GDScript 4.5.
- The "already connected" and "Method expected N argument(s)" messages match 4.8's
  `object.cpp` and `variant.cpp`.
- `SceneTree.scene_changed` exists since 4.5.
- C#: Godot 4.8 .NET with .NET 10; every block in `references/csharp.md` builds and runs in
  `tests/test_csharp_core.py`.

Sources: [object.cpp @ 4.8-stable](https://github.com/godotengine/godot/blob/4.8-stable/core/object/object.cpp),
[variant.cpp @ 4.8-stable](https://github.com/godotengine/godot/blob/4.8-stable/core/variant/variant.cpp),
[Signal @ 4.8-stable](https://github.com/godotengine/godot/blob/4.8-stable/doc/classes/Signal.xml),
[Using signals](https://docs.godotengine.org/en/stable/getting_started/step_by_step/signals.html).
