# Scene tree & instancing reference (Godot 4.x)

Depth companion to `godot-nodes-scenes`.

Contents: node paths · loading and instancing · ownership when saving scenes from code ·
scene inheritance · groups vs unique names vs autoloads · freeing and validity · deferred
calls · scene changer with a fade and background loading

## Node paths

- `$Child`, `$Child/Grandchild` — relative path sugar for `get_node(...)`.
- `$"Node With Spaces"` — quote paths containing spaces or starting with a number.
- `%UniqueName` — a scene-unique node. Mark a node "Access as Unique Name" in the editor;
  the reference survives hierarchy changes within the same scene/owner. It still uses
  the node's name, so update the reference if that name changes.
- `get_node("../Sibling")` — `..` walks up to the parent.
- `get_tree().root` — the `Window` at the very top; the current scene is
  `get_tree().current_scene`.

## Loading and instancing

```gdscript
const SCENE := preload("res://enemy.tscn")   # constant path, loaded with the script
var dynamic := load(path_variable)            # runtime path, may be a variable

var e := SCENE.instantiate()                  # PackedScene -> Node
add_child(e)                                  # enters tree, _ready() fires
# To instance with the editor state of exported sub-resources, instantiate() is enough.
```

`instantiate()` flags: `PackedScene.GEN_EDIT_STATE_DISABLED` (default, runtime) vs
`GEN_EDIT_STATE_INSTANCE`/`GEN_EDIT_STATE_MAIN` (editor tooling only).

## Ownership when saving scenes from code

To build a scene in code and save it, every node you want serialized must have its
`owner` set to the scene root:

```gdscript
func save_built_scene() -> void:
    var root := Node2D.new()
    var child := Sprite2D.new()
    root.add_child(child)
    child.owner = root                 # without this, child is NOT saved
    var packed := PackedScene.new()
    packed.pack(root)
    ResourceSaver.save(packed, "res://generated.tscn")
```

## Scene inheritance

In the editor, "New Inherited Scene" from a base `.tscn` creates a child scene that
inherits the base's nodes and can override properties or add nodes. Useful for variant
enemies sharing a common base. Changes to the base propagate to inherited scenes.

## Groups vs unique names vs autoloads

- **Unique name (`%`)** — reference a specific node *within the same scene*.
- **Group** — tag many nodes and act on all of them; see `godot-signals-groups`.
- **Autoload** — one global instance accessible by name across all scenes; use for
  services and cross-scene state, not for per-level nodes.

## Freeing and validity

```gdscript
node.queue_free()                 # safe: deletes at end of current frame
if is_instance_valid(node):       # guard against use-after-free
    node.do_something()
node.free()                       # immediate; only when you control the timing
```

`get_child_count()`, `get_children()`, `move_child(node, idx)`, and
`reparent(new_parent)` (4.x) manage tree structure at runtime. `reparent` keeps global
transform by default.

## Deferred calls

When adding/removing nodes during physics callbacks or signal handlers, defer to avoid
"flushing queries" errors:

```gdscript
add_child.call_deferred(instance)
node.queue_free()                 # already deferred
```

## Scene changer with a fade and background loading

`change_scene_to_file()` loads on the main thread, so a large level freezes the last frame.
This autoload fades to black, loads the next scene on a worker thread, reports progress for a
loading bar, swaps scenes and fades back in. Register it as `SceneChanger` and call
`SceneChanger.change_to("res://levels/level_2.tscn")`.

```gdscript
# res://autoload/scene_changer.gd
extends CanvasLayer

signal progress_changed(ratio: float)       # connect a ProgressBar or label to this

var _fade := ColorRect.new()

func _ready() -> void:
    layer = 100                                # above the level's own CanvasLayers
    process_mode = Node.PROCESS_MODE_ALWAYS    # also works when called from a pause menu
    _fade.color = Color.BLACK
    _fade.modulate.a = 0.0
    _fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
    add_child(_fade)
    _fade.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

func change_to(path: String) -> void:
    _fade.mouse_filter = Control.MOUSE_FILTER_STOP   # swallow clicks during the change
    await create_tween().tween_property(_fade, "modulate:a", 1.0, 0.25).finished
    var progress: Array = []
    var status := ResourceLoader.THREAD_LOAD_FAILED
    if ResourceLoader.load_threaded_request(path) == OK:
        status = ResourceLoader.load_threaded_get_status(path, progress)
        while status == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
            progress_changed.emit(progress[0])
            await get_tree().process_frame
            status = ResourceLoader.load_threaded_get_status(path, progress)
    if status == ResourceLoader.THREAD_LOAD_LOADED:
        progress_changed.emit(1.0)
        get_tree().paused = false                    # the new level starts running
        get_tree().change_scene_to_packed(ResourceLoader.load_threaded_get(path))
        await get_tree().scene_changed
    else:
        push_error("Could not load %s (status %d)" % [path, status])
    await create_tween().tween_property(_fade, "modulate:a", 0.0, 0.25).finished
    _fade.mouse_filter = Control.MOUSE_FILTER_IGNORE
```

Call `load_threaded_get()` once per request: it hands over the resource and ends the
request. A level that loads in a frame or two still gets the fade, so the switch never looks
like a freeze.
