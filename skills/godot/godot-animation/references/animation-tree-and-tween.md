# AnimationTree & Tween reference (Godot 4.x)

Depth companion to `godot-animation`.

Contents: AnimationPlayer essentials; Imported characters: clips from other files;
AnimationTree nodes; Upper-body layer; Recoil on top of any clip; A clip made from another;
Root motion; AnimatedSprite2D (sprite sheets); Tween (create_tween) details.

## AnimationPlayer essentials

- Author clips in the editor's Animation panel; each clip keys node properties over time.
- Track types: **Property** (most common), **3D Position/Rotation/Scale**, **Blend Shape**,
  **Call Method** (call a function at a keyframe), **Bezier Curve** (curved value),
  **Audio Playback**, **Animation Playback** (play another AnimationPlayer's clip).
- Playback: `play("name")`, `play_backwards("name")`, `stop()`, `pause()`,
  `seek(time, true)`, `speed_scale`, `queue("next")`.
- Signals: `animation_finished(name)`, `animation_started(name)`,
  `current_animation_changed(name)`.
- Set a clip's loop mode in the panel (None / Linear / Ping-Pong).

A **Call Method track** calls a function on the keyed node — great for spawning a hitbox at
the exact attack frame. For a hitbox that already exists, a Property track on
`Hitbox/CollisionShape2D:disabled` (false on the impact frame, true at the end of the swing)
does the same with no code, and the keys stay visible next to the sprite frames. There is no signal track: to emit a signal at a frame, key a method
that emits it. Method keys do not run when you preview the animation in the editor (a safety
rule), so test them in the running game.

## Imported characters: clips from other files

Character kits often ship the body, the outfits and the animations as separate `.glb`/`.gltf`
files on one rig. The clips play on any body whose bones and root node have the same names:
their tracks are paths such as `Armature/Skeleton3D:thigh_l`, resolved from the
`AnimationPlayer`'s `root_node` (its parent by default). Add one player as a child of the
instanced body's root and give it the clips of every animation file:

```gdscript
func merge_clips(sources: Array[PackedScene]) -> AnimationLibrary:
    var clips := AnimationLibrary.new()
    for scene in sources:
        var source := scene.instantiate()
        var player := source.find_child("AnimationPlayer", true, false) as AnimationPlayer
        if player:
            for library_name in player.get_animation_library_list():
                var library := player.get_animation_library(library_name)
                for clip in library.get_animation_list():
                    if not clips.has_animation(clip):   # the first file wins a duplicate name
                        clips.add_animation(clip, library.get_animation(clip).duplicate())
        source.free()
    return clips

# body.add_child(anim); anim.add_animation_library("", merge_clips(animation_files))
```

- **Clip names change on import.** A name that starts or ends with `loop` or `cycle` (any case)
  imports with looping on, and a suffix after `_` or `-` is cut from the name: `Idle_Loop` plays
  as `Idle`, `Walk-loop` as `Walk`, while `LoopWave` keeps its name. Map states to the names
  `get_animation_list()` prints.
- **A clip that must last as long as a gameplay state** (a 0.32 s attack on a 1 s swing) plays
  with `speed_scale = clip length / state duration`, set when the state starts. `speed_scale`
  is for the whole player, so set it again for every clip.
- **A landing before the idle loop:** `play("Jump_Land", 0.1)` then `queue("Idle")`; the queued
  clip starts when the landing ends.

```gdscript
func play_for(clip: StringName, seconds: float, blend := 0.1) -> void:
    anim.play(clip, blend)
    var length := anim.get_animation(clip).length
    anim.speed_scale = length / seconds if seconds > 0.0 and length > 0.0 else 1.0
```

## AnimationTree nodes

Set `AnimationTree.tree_root` to one of:

- `AnimationNodeStateMachine` — named states with transitions, driven through the playback
  object (first example below). Transitions can be set to **Immediate**, **Sync**, or
  **At End**, and gated by **advance conditions** (booleans you set) or an advance
  expression.
- `AnimationNodeBlendSpace1D` / `BlendSpace2D` — place clips at points; set
  `"parameters/blend_position"` when the blend space is the root, or
  `"parameters/<name>/blend_position"` for a named child (e.g. directional locomotion).
- `AnimationNodeBlendTree` — a graph of blend/add/one-shot nodes with named outputs.
- `AnimationNodeOneShot` — fire a one-off (e.g. a hit reaction) over a base animation.

```gdscript
func drive_tree(tree: AnimationTree) -> void:
    var sm: AnimationNodeStateMachinePlayback = tree.get("parameters/playback")
    sm.travel("attack")          # finds a path through transitions to "attack"
    sm.start("idle")             # jump immediately, ignoring transitions
    print(sm.get_current_node()) # current state name
    tree.set("parameters/conditions/is_dead", true)   # an advance condition
    # A OneShot node named "Shot" inside a blend tree:
    tree.set("parameters/Shot/request", AnimationNodeOneShot.ONE_SHOT_REQUEST_FIRE)
```

Parameter paths start at `"parameters/"`, then add each named child along the path and
the property. The root itself adds no name: root blend position is
`"parameters/blend_position"`; root state-machine playback is `"parameters/playback"`.

## Upper-body layer: walk with the legs, aim with the arms

One clip per body plays one gesture: with a weapon drawn, a walk swings the arms as if the
hands were empty. Two layers fix it: below, the clip of the body's state; above, a weapon clip
on the chest bone and everything under it (arms, head). A `Blend2` with a **bone filter** mixes
them: filtered bones take input 1 by `blend_amount`, the others keep input 0.

```gdscript
# Each layer is a Transition with one input per clip (crossfade on change).
func build_layers(tree: AnimationTree, skeleton: Skeleton3D, body_clips: Array[StringName],
        upper_clips: Array[StringName], upper_from: String) -> void:
    var graph := AnimationNodeBlendTree.new()
    add_choice(graph, "base", body_clips)
    add_choice(graph, "upper", upper_clips)
    var layer := AnimationNodeBlend2.new()
    layer.filter_enabled = true
    var root := tree.get_node(tree.root_node)
    var path := String(root.get_path_to(skeleton))           # tracks are "Skeleton3D:bone" from the root
    var pending := [skeleton.find_bone(upper_from)]
    while not pending.is_empty():                           # the bone and everything under it
        var bone: int = pending.pop_back()
        layer.set_filter_path(NodePath("%s:%s" % [path, skeleton.get_bone_name(bone)]), true)
        pending.append_array(skeleton.get_bone_children(bone))
    graph.add_node("layer", layer)
    graph.connect_node("layer", 0, "base")
    graph.connect_node("layer", 1, "upper")
    graph.connect_node("output", 0, "layer")
    tree.tree_root = graph
    tree.active = true

func add_choice(graph: AnimationNodeBlendTree, name: String, clips: Array[StringName]) -> void:
    var choice := AnimationNodeTransition.new()
    choice.xfade_time = 0.12
    graph.add_node(name, choice)
    for i in clips.size():
        choice.add_input(clips[i])
        var clip := AnimationNodeAnimation.new()
        clip.animation = clips[i]
        graph.add_node("%s_%s" % [name, clips[i]], clip)
        graph.connect_node(name, i, "%s_%s" % [name, clips[i]])

# Driving it from the two state machines (body and weapon):
# tree.set("parameters/base/transition_request", "Walk")
# tree.set("parameters/upper/transition_request", "Pistol_Idle")
# tree.set("parameters/layer/blend_amount", 1.0)   # ease it from 0 when the weapon comes out
```

Speed and restarts go between a layer and the blend: an `AnimationNodeTimeScale`
(`parameters/<name>/scale`) and an `AnimationNodeTimeSeek` (`parameters/<name>/seek_request = 0.0`
starts the clip again). The tree replaces `AnimationPlayer.play()`: hold the clips in the
tree's own library (`tree.add_animation_library("", clips)`) and drive only parameters.

## Recoil on top of any clip: a SkeletonModifier3D

A bone pose set in `_process()` is overwritten by the next animation update. A
`SkeletonModifier3D`, a child of the `Skeleton3D`, runs after the animation on every skeleton
update, so a kick adds to whatever clip plays and fades by itself:

```gdscript
class_name Recoil
extends SkeletonModifier3D

@export var bone := "spine_03"
@export var max_degrees := 12.0
@export var recovery := 10.0          # the kick divides by e every 1/recovery seconds
var amount := 0.0

func kick(strength: float) -> void:
    amount = minf(amount + strength, 1.0)

func _process_modification_with_delta(delta: float) -> void:
    amount *= exp(-recovery * delta)
    var skeleton := get_skeleton()
    var b := skeleton.find_bone(bone)
    if amount < 0.001 or b < 0:
        return
    # Back, in skeleton space, for a model facing +Z: a negative turn about X.
    var global := skeleton.get_bone_global_pose(b)
    var back := Basis(Vector3.RIGHT, -deg_to_rad(max_degrees * amount))
    var parent := skeleton.get_bone_parent(b)
    var parent_global := skeleton.get_bone_global_pose(parent) if parent >= 0 else Transform3D.IDENTITY
    var local := parent_global.affine_inverse() * Transform3D(back * global.basis, global.origin)
    skeleton.set_bone_pose_rotation(b, local.basis.get_rotation_quaternion())
```

To check the kick in a test, read the bone in the skeleton's `skeleton_updated` signal: read at
another point of the frame, it can show the animation's pose without the modifier (seen on 4.8).

## A clip made from another

A short gesture the library lacks (a step while turning in place) can start from a clip it
has: duplicate it and replace the keys of a few bones, so the rest of the body keeps moving.
Long organic moves (a new jump, a roll) look stiff made this way; take them from a library.

```gdscript
func with_new_keys(source: Animation, track_path: String, keys: Dictionary) -> Animation:
    var clip := source.duplicate() as Animation
    var track := clip.find_track(NodePath(track_path), Animation.TYPE_ROTATION_3D)
    while clip.track_get_key_count(track) > 0:
        clip.track_remove_key(track, 0)
    for time in keys:                                    # {seconds: Quaternion}
        clip.rotation_track_insert_key(track, time, keys[time])
    return clip
```

## Root motion

For animations that move the character via the skeleton: set
`AnimationTree.root_motion_track` to the motion track, then each physics frame apply
`tree.get_root_motion_position()` (and rotation) to the body. Useful for cinematic,
animation-driven locomotion.

## AnimatedSprite2D (sprite sheets)

```gdscript
@onready var spr: AnimatedSprite2D = $AnimatedSprite2D   # uses a SpriteFrames resource

func face(dir: float) -> void:
    spr.flip_h = dir < 0.0
    spr.play("walk")          # animation names defined in the SpriteFrames editor
    # spr.frame, spr.speed_scale, signal animation_finished, frame_changed
```

`SpriteFrames` holds named animations, each a list of texture frames with an FPS and loop
flag. Alternatively, keyframe `frame` / `region_rect` in an `AnimationPlayer`.

## Tween (create_tween) details

```gdscript
var tw := create_tween()
tw.tween_property(obj, "position", target, 0.5)        # interpolate a property
tw.tween_property(obj, "modulate:a", 0.0, 0.3)         # sub-property
tw.tween_interval(0.2)                                 # wait
tw.tween_callback(func(): print("done"))               # call a function
tw.tween_method(_set_progress, 0.0, 1.0, 1.0)          # call setter over time
tw.tween_await(dialog.closed).set_timeout(5.0)         # 4.7+: pause until a signal fires

tw.set_parallel(true)        # subsequent tweens run together (default is sequential)
tw.set_loops(3)              # repeat (0 = infinite)
tw.set_trans(Tween.TRANS_SINE)
tw.set_ease(Tween.EASE_IN_OUT)
await tw.finished            # signal when complete
tw.kill()                    # cancel early
```

Transitions: `TRANS_LINEAR/SINE/QUINT/QUART/QUAD/EXPO/ELASTIC/CUBIC/CIRC/BOUNCE/BACK/SPRING`.
Eases: `EASE_IN/OUT/IN_OUT/OUT_IN`. Chain methods on the returned `PropertyTweener`:
`.set_delay(0.1)`, `.from(start)`, `.from_current()`, `.as_relative()`.

`Node.create_tween()` binds the tween to that node: it pauses while the node is outside the
tree and is killed when the node is freed. `get_tree().create_tween()` makes an unbound tween
that keeps running regardless of any node.

`tween_await(signal)` (4.7+) holds the sequence until the signal is emitted — useful for
cutscenes and dialogue. `set_timeout(seconds)` on the returned `AwaitTweener` lets the tween
carry on if the signal never comes.
