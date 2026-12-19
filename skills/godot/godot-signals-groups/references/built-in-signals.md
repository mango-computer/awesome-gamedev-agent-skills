# Built-in signals reference (Godot 4.8)

Depth companion to `godot-signals-groups`: which engine signal answers "when did this
happen?", and the condition that keeps each one silent. Names and arguments were listed from
the 4.8 `ClassDB`; the Node dock shows the full list for any node.

Contents: node lifecycle · physics and areas · timing · animation · UI controls · windows,
viewports and devices · audio, particles, navigation and networking · data and the scene
tree · events with no signal: notifications and callbacks

## Node lifecycle (every Node)

| Signal | Emitted | Use it for |
|---|---|---|
| `tree_entered()` | each time the node enters the tree, before its children do | registering with a manager every time it is (re)added |
| `ready()` | after the node's own `_ready()` ran | waiting for a node that is not ready yet: `if not n.is_node_ready(): await n.ready` |
| `tree_exiting()` | about to leave; still in the tree, so `get_parent()` works | cleanup that needs the tree: leave a registry, disconnect from an autoload |
| `tree_exited()` | has left the tree (also on `queue_free()`) | a spawner counting live enemies: `enemy.tree_exited.connect(_on_enemy_gone)` |
| `child_entered_tree(node)` / `child_exiting_tree(node)` | a direct child is added or removed | a container tracking its children (slots, a wave's enemies) |
| `child_order_changed()` | children added, removed or moved | rebuilding a custom list layout |
| `renamed()` | the node's name changed | labels or lookups keyed by name |

Order on first entry: parent `_enter_tree()` → parent `tree_entered` → children enter and
run `_ready()` → parent `_ready()` → parent `ready`. A child that emits from its `_ready()` does
so before the parent's `_ready()` can connect.

## Physics and areas

| Signal | Emitted | Use it for |
|---|---|---|
| `Area2D/3D.body_entered(body)` / `body_exited(body)` | a physics body, or a tile layer with collision shapes, starts or stops overlapping | pickups, triggers, damage zones |
| `area_entered(area)` / `area_exited(area)` | another Area overlaps | hitbox against hurtbox when both are Areas |
| `body_shape_entered(body_rid, body, body_shape_index, local_shape_index)` and the `area_shape_*` versions | as above, naming the shapes on both sides | weak spots: which shape was hit |
| `RigidBody2D/3D.body_entered(body)` / `body_exited(body)` | the rigid body touches another body | impact sounds, breakable crates |
| `RigidBody2D/3D.sleeping_state_changed()` | the body falls asleep or wakes | stop a rolling sound, count settled debris |
| `CollisionObject2D.input_event(viewport, event, shape_idx)` | a mouse or touch event over the object's shapes | clicking units or doors in the world |
| `CollisionObject2D/3D.mouse_entered()` / `mouse_exited()` | the cursor moves over the shapes | hover highlights on world objects |

- `CharacterBody2D/3D` has no collision signals. Read `get_slide_collision()` after
  `move_and_slide()`, or give it an `Area2D` child as a hurtbox.
- Area signals need `monitoring` on and the other object's layer in the Area's mask; a
  RigidBody needs `contact_monitor = true` and `max_contacts_reported > 0`. `godot-physics`
  covers layers, masks and the deferred calls these handlers need.
- Picking (`input_event`, mouse signals) needs `input_pickable` (on by default) and a viewport
  with `physics_object_picking`. The root viewport takes it from
  `physics/common/enable_object_picking` (on); a `SubViewport` starts with it off.

## Timing

| Signal | Emitted | Use it for |
|---|---|---|
| `Timer.timeout()` | `wait_time` elapsed | cooldowns, spawn waves, invincibility windows |
| `SceneTreeTimer.timeout()` | a `get_tree().create_timer(s)` delay ends | one-off waits in a coroutine: `await get_tree().create_timer(0.5).timeout` |
| `Tween.finished()` | every step has run | chaining the next action, freeing a popup |
| `Tween.step_finished(idx)` / `loop_finished(loop_count)` | one step / one loop ends | a sound per bounce, counting loops |
| `SceneTree.process_frame()` / `physics_frame()` | the start of each frame / physics tick | `await get_tree().process_frame` to let containers sort or a node finish setting up |

- A `Timer` counts only inside the tree, stops after one shot with `one_shot`, restarts on
  `start()`, and pauses with its process mode. A `SceneTreeTimer` keeps counting during a
  pause unless `create_timer()` gets `process_always = false`.
- `Tween.finished` never arrives for a tween with infinite `set_loops()`; listen to
  `loop_finished` or `kill()` it.

## Animation

| Signal | Emitted | Use it for |
|---|---|---|
| `AnimationPlayer`/`AnimationTree` `animation_finished(anim_name)` | a non-looping clip ends | back to idle after an attack, then the next step of a cutscene |
| `animation_started(anim_name)` | a clip starts | starting a sound or effect with the clip |
| `AnimationPlayer.current_animation_changed(anim_name)` | the current clip changes | debug overlays, state readouts |
| `AnimationPlayer.animation_changed(old_name, new_name)` | a queued clip replaces the finished one | following `queue()` chains |
| `AnimatedSprite2D/3D.animation_finished()` | a non-looping animation reaches its last frame | freeing an enemy after its death animation |
| `AnimatedSprite2D/3D.animation_looped()` | a looping animation wraps around | counting cycles, one sound per loop |
| `AnimatedSprite2D/3D.frame_changed()` | the shown frame changes | footstep sounds on chosen `frame` values |

Looping clips and sprites never emit `animation_finished`. For an event on an exact frame
inside an `AnimationPlayer` clip, key it on a Call Method track (`godot-animation`).

## UI controls

| Signal | Emitted | Use it for |
|---|---|---|
| `BaseButton.pressed()` | a click or `ui_accept` activates the button | menu actions |
| `button_down()` / `button_up()` | the press starts / ends | hold-to-confirm, charge buttons |
| `toggled(toggled_on)` | a `toggle_mode` button (CheckBox, CheckButton) changes state | settings switches that need the new state |
| `Range.value_changed(value)` | a slider, spin box, scroll bar or progress value changes | live previews (volume while dragging) |
| `Slider.drag_ended(value_changed)` | the user lets go of the handle | applying or saving an expensive setting once |
| `LineEdit.text_changed(new_text)` / `text_submitted(new_text)` | every edit / Enter | live filtering / confirming a name |
| `OptionButton.item_selected(index)`, `ItemList.item_selected(index)`, `ItemList.item_activated(index)`, `PopupMenu.id_pressed(id)`, `TabContainer.tab_changed(tab)` | a choice changes or is activated | dropdowns, inventories, context menus, settings tabs |
| `Control.gui_input(event)` | an input event reaches this Control | a parent handling clicks on a child it does not script |
| `Control.focus_entered()` / `focus_exited()` | keyboard or gamepad focus arrives or leaves | per-control highlight |
| `Viewport.gui_focus_changed(node)` | focus moves to any Control in the viewport | one focus sound or cursor for a whole menu |
| `Control.mouse_entered()` / `mouse_exited()` | the cursor enters or leaves the rect | hover tooltips (blocked by an overlapping `mouse_filter = STOP`) |
| `Control.resized()` | the Control's size changes | redoing custom drawing or layout |
| `CanvasItem.visibility_changed()` / `hidden()` | visibility changes, own or inherited from a parent / becomes hidden | grabbing focus when a panel shows, stopping work when it hides |
| `AcceptDialog.confirmed()` / `canceled()` | OK / Cancel or close | confirmation dialogs |
| `RichTextLabel.meta_clicked(meta)` | a `[url]` tag is clicked | links in logs, tooltips and codex text |

- A click on a toggle button emits both `pressed` and `toggled`; setting `button_pressed` from
  code emits only `toggled`.
- Setting `value` or `button_pressed` from code also fires the handler, which can loop (a
  settings screen that saves on `value_changed` and loads into the slider). Load with
  `set_value_no_signal()` and `set_pressed_no_signal()`.

## Windows, viewports and devices

| Signal | Emitted | Use it for |
|---|---|---|
| `Viewport.size_changed()` | the window or a `SubViewport` is resized | re-fitting cameras and non-Control drawing |
| `Window.focus_entered()` / `focus_exited()` | a window gains or loses OS focus | auto-pause on Alt+Tab: `get_window().focus_exited.connect(_pause)` |
| `Window.close_requested()` | a Window's close button is pressed | hiding popup or tool windows instead of freeing them |
| `Window.go_back_requested()` | the platform's back action (Android Back) | an in-game back stack |
| `Window.files_dropped(files)` | files are dragged onto the window | level importers, mod loading |
| `Input.joy_connection_changed(device, connected)` | a gamepad is plugged in or removed | pausing with a "reconnect controller" prompt |

## Audio, particles, navigation and networking

| Signal | Emitted | Use it for |
|---|---|---|
| `AudioStreamPlayer` (and `2D`/`3D`) `finished()` | a non-looping stream plays to its end | chaining voice lines, freeing a one-shot sound node |
| `GPUParticles2D/3D` and `CPUParticles2D/3D` `finished()` | a `one_shot` burst has fully ended | freeing the effect (`godot-particles`) |
| `NavigationAgent2D/3D.velocity_computed(safe_velocity)` | avoidance produced a safe velocity | moving the body when `avoidance_enabled` (`godot-navigation`) |
| `navigation_finished()`, `target_reached()`, `waypoint_reached(details)`, `link_reached(details)`, `path_changed()` | the path ends, the target is near, a point or link is passed, a new path is built | patrol steps, doors and ladders on links |
| `HTTPRequest.request_completed(result, response_code, headers, body)` | a request finishes or fails | leaderboards, update checks |
| `multiplayer.peer_connected(id)`, `peer_disconnected(id)`, `connected_to_server()`, `connection_failed()`, `server_disconnected()` | session events on the `MultiplayerAPI` | spawning players, error screens (`godot-multiplayer`) |
| `MultiplayerSpawner.spawned(node)` / `despawned(node)` | a replicated node appears or goes on this peer | client-side setup of replicated scenes |

`AudioStreamPlayer.finished` is not emitted by `stop()` or by a looping stream, so code that
awaits it after a `stop()` hangs.

## Data and the scene tree

| Signal | Emitted | Use it for |
|---|---|---|
| `Resource.changed()` | `emit_changed()` runs; built-in resources such as `Curve`, `Gradient` and `StyleBoxFlat` emit it when edited | several nodes showing one shared data resource |
| `Object.property_list_changed()` | `notify_property_list_changed()` runs | `@tool` scripts that show or hide Inspector fields |
| `TileMapLayer.changed()` | tiles or layer settings change | rebuilding a minimap or cached data |
| `SceneTree.scene_changed()` | a `change_scene_*` swap has finished (4.5+) | an autoload that sets up each new level |
| `SceneTree.node_added(node)` / `node_removed(node)` | any node anywhere enters or leaves | debug tools only; for game registries use groups or `child_entered_tree` on a known parent |
| `SceneTree.tree_changed()` | any change to the tree | rarely useful; it fires constantly |
| `AudioServer.bus_layout_changed()` | the audio bus layout changes | mixer screens |

Custom `@export` fields on a script resource do not emit `changed` by themselves; call
`emit_changed()` in their setters (SKILL Pattern 5).

## Events with no signal: notifications and callbacks

| Need | Use |
|---|---|
| Input | `_input()`, `_unhandled_input()`, `_unhandled_key_input()`, `_gui_input()` callbacks; `Control.gui_input` and `CollisionObject2D.input_event` are the signal forms |
| Confirm before the game window closes | `get_tree().auto_accept_quit = false`, handle `NOTIFICATION_WM_CLOSE_REQUEST` in `_notification()`, then `get_tree().quit()` |
| The app goes to the background on mobile | `NOTIFICATION_APPLICATION_PAUSED` / `NOTIFICATION_APPLICATION_RESUMED`: save here |
| The app loses or regains focus | `NOTIFICATION_APPLICATION_FOCUS_OUT` / `NOTIFICATION_APPLICATION_FOCUS_IN` |
| The language changed | `NOTIFICATION_TRANSLATION_CHANGED` (`godot-localization`) |
| An object is about to be deleted | `NOTIFICATION_PREDELETE` |
| A script property changed | a setter that emits your own signal (SKILL Pattern 5) |

```gdscript
func _ready() -> void:
    get_tree().auto_accept_quit = false     # closing the window now only sends the notification

func _notification(what: int) -> void:
    if what == NOTIFICATION_WM_CLOSE_REQUEST:
        save_game()
        get_tree().quit()
```
