---
name: godot-particles
description: >
  Godot 4 particle effects with GPUParticles2D/3D and CPUParticles: ParticleProcessMaterial,
  one-shot bursts that free themselves, pooled emitters, sub-emitters, collision, trails,
  flipbooks and CPU fallbacks for the Compatibility renderer, with a headless setup check. Use for
  sparks, explosions, dust, rain or smoke in Godot, or particles that never show, vanish near the
  screen edge, ignore their colour or will not replay. Not for choosing an effect's look
  (`game-visuals`), particle shader code (`godot-shaders`) or Unreal Niagara (`unreal-niagara`).
---

# Godot particles (4.x)

Build particle effects that appear where and when the game needs them, on the renderer the game
ships with. Targets **Godot 4.8**; read `rendering/renderer/rendering_method` in
`project.godot` first, because the Compatibility renderer (web, low-end) lacks some particle
features.

## When to use

- Hit sparks, explosions, muzzle flashes, dust puffs, footsteps, pickups (one-shot bursts).
- Rain, snow, smoke, fire, magic auras (continuous emitters).
- Particles that do not show, pop out at the screen edge, stay white, will not replay, cost too
  much on a phone, or need a CPU version.

**Not this skill:** what an effect should look like and how much of it a scene can afford is
`game-visuals`; a custom `shader_type particles` or a canvas shader on the sprite is
`godot-shaders`; screen shake and hit-stop that go with a hit are `game-feel`.

## Workflow

1. **Inspect.** Note the renderer and target platform, the emitter nodes, and whether each
   effect is continuous or a one-shot burst spawned from code.
2. **Pick the node.**

   | Need | Node |
   |---|---|
   | Most effects, thousands of particles, sub-emitters, collision, trails, attractors | `GPUParticles2D/3D` |
   | A 2D effect in a project with physics interpolation on | `CPUParticles2D` (`GPUParticles2D` does not support it) |
   | Compatibility renderer (web, low-end) | `GPUParticles2D/3D` still work, minus trails, SDF collision and `emit_particle()`; CPU particles have none of these either |

3. **Set it up.** A GPU emitter needs a `ParticleProcessMaterial` in `process_material`. In 2D
   give it a `texture`; in 3D give `draw_pass_1` a mesh (a `QuadMesh`) whose material uses
   **Billboard > Particle Billboard** and **Vertex Color > Use As Albedo**, or the colour and
   colour ramp are ignored (Pattern 4).
4. **Size the culling box.** Select the emitter and use **Particles > Generate Visibility
   Rect** (2D) or **Generate AABB** (3D) while it plays. Particles outside the box disappear
   when the box leaves the screen, and 3D collision only happens inside it.
5. **Spawn bursts from code** with Pattern 1 (rare effects) or Pattern 2 (frequent ones).
6. **Check it.** Run the bundled check on each effect scene, and on levels that contain
   emitters (path relative to this skill):
   ```bash
   godot --headless --path <project> --script <skill>/assets/check_particles.gd -- res://fx/hit_sparks.tscn
   ```
   It exits 1 for an emitter with no process material or draw mesh, a 3D colour the material
   ignores, a flipbook or trail that cannot play, a broken sub-emitter, or trails and SDF
   collision on the Compatibility renderer. Its warnings (a culling box smaller than the
   particles' reach, collision with nothing to hit) fail only with `--strict`. A pass prints
   `particle problems: 0`. The check cannot see the effect: ask the user to trigger it in game
   and look, or capture frames with Movie Maker (`--write-movie`) where a display is available.

## Patterns

### 1. A one-shot burst that frees itself

```gdscript
# hit_sparks.gd, on the root GPUParticles2D of hit_sparks.tscn.
# Inspector: one_shot = true, explosiveness = 1.0, emitting = false.
extends GPUParticles2D


func _ready() -> void:
	finished.connect(queue_free)  # fires once every particle has expired
	restart()  # starts a fresh cycle and sets emitting = true
```

```gdscript
const HIT_SPARKS := preload("res://fx/hit_sparks.tscn")


func spawn_sparks(at: Vector2) -> void:
	var fx := HIT_SPARKS.instantiate()
	get_tree().current_scene.add_child(fx)  # not the enemy: freeing it would cut the effect
	fx.global_position = at
```

`finished` waits for the last particle, so lifetime randomness and explosiveness never cut an
effect short, unlike a `Timer` set to `lifetime`.

### 2. A small pool for frequent effects

```gdscript
# fx_pool.gd: copies of one effect scene (without the self-freeing script), reused in turn.
extends Node2D

@export var effect: PackedScene
@export var size := 8

var _items: Array[GPUParticles2D] = []
var _next := 0


func _ready() -> void:
	for i in size:
		var fx := effect.instantiate() as GPUParticles2D
		fx.emitting = false
		add_child(fx)
		_items.append(fx)


func play(at: Vector2) -> void:
	var fx := _items[_next]
	_next = (_next + 1) % _items.size()
	fx.global_position = at
	fx.restart()  # clears this copy's previous burst, so size the pool for the busiest moment
```

Building the pool during loading also loads the effect's material and texture before the first
hit. For the first-use stall of shader pipelines on phones, see `godot-android-performance`.

### 3. Change intensity without restarting

```gdscript
func set_rain(strength: float) -> void:
	$Rain.amount_ratio = clampf(strength, 0.0, 1.0)  # setting amount would restart the rain
```

`amount_ratio` emits `amount * amount_ratio` particles. Memory is still reserved for the full
`amount`, so lower `amount` itself when the effect is too costly.

### 4. A 3D emitter from code

```gdscript
func make_dust() -> GPUParticles3D:
	var process := ParticleProcessMaterial.new()
	process.direction = Vector3.UP
	process.spread = 30.0
	process.initial_velocity_min = 0.5
	process.initial_velocity_max = 1.5
	process.gravity = Vector3(0, -2.0, 0)
	process.color = Color(0.8, 0.7, 0.6)
	var draw := StandardMaterial3D.new()
	draw.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES  # face the camera, allow spin
	draw.vertex_color_use_as_albedo = true  # without it, process.color is ignored
	draw.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	draw.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	var quad := QuadMesh.new()
	quad.size = Vector2(0.2, 0.2)
	quad.material = draw
	var dust := GPUParticles3D.new()
	dust.amount = 32
	dust.lifetime = 1.2
	dust.process_material = process
	dust.draw_pass_1 = quad
	return dust
```

### 5. Swap a GPU emitter for a CPU one

```gdscript
func to_cpu(gpu: GPUParticles2D) -> CPUParticles2D:
	var cpu := CPUParticles2D.new()
	cpu.convert_from_particles(gpu)  # copies the settings, not the transform or name
	cpu.transform = gpu.transform
	var node_name := gpu.name
	gpu.replace_by(cpu, true)  # same parent, index, children and groups
	cpu.name = node_name  # only free once gpu has left the tree
	gpu.queue_free()
	return cpu
```

The editor does the same from the emitter's toolbar menu. Sub-emitters, trails, collision,
attractors, turbulence, extra draw passes and `amount_ratio` do not carry over (reference,
section 6).

## Gotchas

- **Nothing appears.** No `process_material` (GPU), no `draw_pass_1` mesh (3D), `emitting` is
  off, a one-shot already played, or `amount_ratio` is 0. Run the check first.
- **Particles pop out near the screen edge.** The visibility rect or AABB is still the default
  (`Rect2(-100, -100, 200, 200)`, `AABB(-4, -4, -4, 8, 8, 8)`). Generate it while the effect
  plays.
- **3D particles stay white, or the colour ramp does nothing.** The draw material needs
  **Vertex Color > Use As Albedo**; a `ShaderMaterial` needs `ALBEDO *= COLOR.rgb;`.
- **3D quads face one way and ignore angle or spin.** Use **Particle Billboard** on the draw
  material, or turn on `particle_flag_rotate_y` / `particle_flag_disable_z`.
- **A flipbook shows the whole sheet or one frame.** 2D: a `CanvasItemMaterial` with
  `particles_animation` and the H/V frame counts. 3D: Particle Billboard plus
  `particles_anim_h_frames`/`v_frames`. Then raise `anim_speed_min/max` (1 = the whole sheet
  once per lifetime) and turn on the loop for faster speeds.
- **`emitting = true` does not replay a one-shot.** Until every particle has expired it is
  ignored. Call `restart()`, or wait for `finished`.
- **`finished` never fires.** It is only emitted when `one_shot` is on.
- **The effect cuts off when the enemy dies.** It was a child of the freed node. Add bursts to
  the level (Pattern 1).
- **The rain restarts whenever intensity changes.** Changing `amount` restarts the system; use
  `amount_ratio` (Pattern 3).
- **The burst trails behind a moving emitter, or stays glued to it.** That is `local_coords`:
  off (default) leaves particles in the world, on moves them with the node.
- **Tinting one explosion tints all of them.** Instances share one `ParticleProcessMaterial`.
  Duplicate it per instance, or enable Local To Scene on the resource.
- **A 2D emitter changed a material that 3D also uses.** Assigning a `ParticleProcessMaterial`
  that still has the default gravity `(0, -9.8, 0)` to a `GPUParticles2D` rewrites it to
  `(0, 98, 0)` with `particle_flag_disable_z` on. Give 2D and 3D their own materials. A
  `CPUParticles2D` defaults to `(0, 980)`, ten times stronger.
- **Particles fly through walls.** 2D particles only hit `LightOccluder2D` nodes and 3D
  particles only `GPUParticlesCollision3D` nodes, never physics bodies, and only inside the
  visibility AABB. Fast particles tunnel: thicken colliders or raise `fixed_fps`.
- **The sub-emitter does nothing, or stopped emitting on its own.** The parent's material needs
  a `sub_emitter_mode` other than Disabled. The target stops emitting by itself by design, and
  spawns at most its own `amount` at once.
- **`trail_enabled` has no effect.** The draw material needs **Use Particle Trails**, the mesh
  should be a `RibbonTrailMesh` or `TubeTrailMesh`, and Compatibility draws no trails.
- **Motion steps or jitters.** GPU emitters simulate at `fixed_fps` 30 with `interpolate` on;
  `GPUParticles2D` does not support physics interpolation, so turn it off on that node or use
  `CPUParticles2D`.
- **Loading stalls on an effect.** A large `preprocess` runs the whole simulation up front at
  `fixed_fps` steps; keep it to what the first visible frame needs.

## References

- [references/effects-and-features.md](references/effects-and-features.md): read for the
  `ParticleProcessMaterial` fields that shape an effect, recipes for common effects, 3D draw
  setup and flipbooks, sub-emitters, collision and attractors, trails, timing and replay
  settings, and what converting to CPU particles loses.
- Read [references/csharp.md](references/csharp.md) when the project uses C# (a `.csproj`
  next to `project.godot`): every pattern above in C#, and the C# traps (`GpuParticles2D`
  names, casts when instancing an effect).
- [assets/check_particles.gd](assets/check_particles.gd): the headless check used in step 6;
  it runs unchanged on emitters with C# scripts.

## Related skills

- `game-visuals`: what effect fits the mood and how much the target device can afford.
- `game-feel`: hit-stop, shake and squash that go with a burst.
- `godot-shaders`: `shader_type particles` and canvas shaders on particle sprites.
- `godot-android-performance`: fill rate and first-use shader stalls on phones.
- `performance-optimization`: frame budgets and profiling.

## Version notes

Last verified 2026-12-19 with Godot 4.8-stable: the bundled check and Patterns 1, 2, 3 and 5
were run headless (one-shot `finished`, `restart()`, conversion to CPU), Pattern 4 was
compile-checked, and the 2D gravity rewrite was reproduced.

- Compatibility has no particle trails or SDF collision
  (https://docs.godotengine.org/en/4.8/tutorials/rendering/renderers.html), and
  `emit_particle()` needs Forward+ or Mobile
  (https://docs.godotengine.org/en/4.8/classes/class_gpuparticles2d.html).
- 4.7 added the optional `process_time_residual` argument to `request_particles_process()` on all
  four particle nodes (https://docs.godotengine.org/en/4.8/tutorials/migrating/upgrading_to_godot_4.7.html).
- The 2D particle tutorial is marked as not yet updated for 4.8; the class reference was used
  where they differ (for example, `GPUParticles2D.draw_order` defaults to Lifetime).
- C#: Godot 4.8 .NET with .NET 10; every block in `references/csharp.md` and the check on
  emitters with C# scripts run in `tests/test_csharp_presentation.py`.
