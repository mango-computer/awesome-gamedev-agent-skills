# Particle effects and features (Godot 4.8)

Contents: 1. ParticleProcessMaterial fields · 2. Starting recipes · 3. 3D drawing and
flipbooks · 4. Sub-emitters · 5. Collision, attractors and turbulence · 6. Converting to CPU
particles · 7. Trails · 8. Timing, replays and cost

## 1. ParticleProcessMaterial fields

Defaults are from the 4.8 class reference. Most numeric fields come as `_min`/`_max` pairs and
many take a `_curve` texture that scales them over each particle's lifetime.

| Group | Fields | Notes |
|---|---|---|
| Emission shape | `emission_shape`: `POINT`, `SPHERE`, `SPHERE_SURFACE`, `BOX`, `POINTS`, `DIRECTED_POINTS`, `RING` | Size with `emission_sphere_radius`, `emission_box_extents`, `emission_ring_*`; `POINTS` reads `emission_point_texture`, which the emitter's toolbar menu can generate |
| Direction | `direction` (default `(1, 0, 0)`), `spread` (45°) | In 2D the default points right |
| Speed | `initial_velocity_min/max` (default 0) | At 0 particles only fall or drift: set a speed first |
| Forces | `gravity` (`(0, -9.8, 0)`; rewritten to `(0, 98, 0)` on a GPUParticles2D), `damping_*`, `linear_accel_*`, `radial_accel_*`, `tangential_accel_*`, `orbit_velocity_*` | |
| Rotation | `angle_*`, `angular_velocity_*` | In 3D only with Particle Billboard, `particle_flag_rotate_y` or `particle_flag_disable_z` |
| Size | `scale_min/max`, `scale_curve` | With Particle Billboard, turn on the material's `billboard_keep_scale` for scaling to show |
| Colour | `color`, `color_ramp`, `color_initial_ramp`, `alpha_curve`, `hue_variation_*` | Multiply vertex colours: 3D needs Use As Albedo |
| Flipbook | `anim_speed_*`, `anim_offset_*` | See section 3 and the SKILL's gotcha |
| Lifetime | `lifetime_randomness` | 0..1, shortens some particles |

A material is a shared resource: every emitter that uses it changes together.

## 2. Starting recipes

Values to start from and then tune by eye; 2D values are in pixels.

- **Hit sparks (2D):** `one_shot`, `explosiveness` 1, `amount` 12-20, `lifetime` 0.3-0.5;
  `spread` 180, velocity 150-300, gravity `(0, 300, 0)`, `scale_curve` falling to 0,
  `color_ramp` bright to transparent; an additive `CanvasItemMaterial` (`blend_mode` Add).
- **Dust puff on landing:** `one_shot`, `explosiveness` 0.8, `amount` 8, `lifetime` 0.6;
  emission `BOX` as wide as the feet, `direction` up, `spread` 70, velocity 20-40, damping
  20-40, gravity near 0, `alpha_curve` fading out.
- **Rain:** continuous, `amount` sized to the screen, `lifetime` long enough to cross it;
  `BOX` emission above the camera's view, velocity high, `local_coords` off, the emitter
  following the camera; `amount_ratio` for intensity.
- **Smoke column (3D):** `amount` 24-48, `lifetime` 3-4; `direction` up, `spread` 15,
  velocity 0.5-1, gravity `(0, 0.3, 0)`, `scale_curve` growing, `alpha_curve` fading;
  Particle Billboard, alpha transparency, unshaded or lit depending on the scene.

## 3. 3D drawing and flipbooks

- `draw_pass_1` must have a mesh; up to four passes draw extra meshes for each particle.
- The draw material decides the look: **Billboard > Particle Billboard** makes quads face the
  camera and enables spin and flipbooks; **Vertex Color > Use As Albedo** applies `color`,
  ramps and `alpha_curve`; **Transparency** and **Shading** set blending and lighting.
- `transform_align` orients non-billboard meshes: `Z_BILLBOARD`, `Y_TO_VELOCITY` (sparks
  stretched along their motion, tubes), `Z_BILLBOARD_Y_TO_VELOCITY`, `LOCAL_BILLBOARD`.
- `draw_order`: `INDEX` (3D default, the only order that supports motion vectors for TAA),
  `LIFETIME`, `REVERSE_LIFETIME`, `VIEW_DEPTH` (sorted by distance to the camera).
- **Flipbooks:** 2D uses a `CanvasItemMaterial` with `particles_animation`,
  `particles_anim_h_frames`, `particles_anim_v_frames` and `particles_anim_loop`. 3D uses
  Particle Billboard with `particles_anim_h_frames`, `_v_frames` and `_loop` on the draw
  material. On the process material, `anim_speed` 1 plays the sheet once per lifetime; for one
  random frame per particle keep the speed at 0 and set `anim_offset_max` to 1. Without loop,
  the last frame holds. `fixed_fps` also steps the flipbook: use 0 or the sheet's frame rate.

## 4. Sub-emitters

- GPU only. Point the parent's `sub_emitter` at another `GPUParticles2D/3D` of the same
  dimension, then set the parent material's `sub_emitter_mode`: `CONSTANT` (every
  `sub_emitter_frequency` seconds), `AT_END`, `AT_COLLISION` or `AT_START`, with the matching
  `sub_emitter_amount_at_*`.
- The target stops emitting on its own and its `emitting` cannot be turned back on while it is
  a sub-emitter. Its `amount` caps how many sub-particles live at once; keep each
  `amount_at_*` at or below it.
- `sub_emitter_keep_velocity` passes the parent particle's velocity on.
- `AT_COLLISION` with the parent's `COLLISION_HIDE_ON_CONTACT` gives splashes that replace
  raindrops.
- The target cannot be the emitter itself or a chain back to it. In an instanced scene,
  enable Editable Children to pick a target inside it.

## 5. Collision, attractors and turbulence

- `collision_mode`: `COLLISION_RIGID` (bounce with `collision_bounce`, slide with
  `collision_friction`) or `COLLISION_HIDE_ON_CONTACT`. Particles collide as spheres of
  `collision_base_size` (2D: 1.0 = sprite size; 3D: 0.01 m diameter), optionally times their
  scale (`collision_use_scale`).
- 2D particles collide only with `LightOccluder2D` nodes.
- 3D particles collide only with `GPUParticlesCollisionBox3D`, `Sphere3D`, `SDF3D` (baked
  with the Bake SDF button, static, not in Compatibility) or `HeightField3D` (`update_mode`
  When Moved or Always), never with physics bodies; add these as children of the bodies. The
  collider's cull mask must include the emitter's visibility layers, and the emitter's
  visibility AABB must overlap the collider.
- Fast particles tunnel through thin colliders: thicken them or raise `fixed_fps`.
- Attractors (`GPUParticlesAttractorBox3D`, `Sphere3D`, `VectorField3D`) are 3D only.
- Turbulence (`turbulence_enabled`) adds noise-driven motion; the docs advise against it on
  mobile and web targets.

## 6. Converting to CPU particles

- Editor: the emitter's toolbar menu has **Convert to CPUParticles2D/3D** (and the reverse).
  Code: `cpu.convert_from_particles(gpu)` copies settings but not the transform or name.
- Lost in conversion: multiple draw passes, turbulence, sub-emitters, trails, attractors,
  collision, and the `amount_ratio`, `interp_to_end`, damping as friction, emission shape
  offset and scale, inherit velocity ratio, velocity pivot, directional, radial and limited
  velocity, and scale over velocity settings.
- CPU particles keep their settings on the node (no process material) and use `fixed_fps` 0 by
  default. They have no `visibility_rect` in 2D.

## 7. Trails

- 3D: `trail_enabled` with `trail_lifetime` (0.3 s); the draw pass mesh should be a
  `RibbonTrailMesh` or `TubeTrailMesh` (set sections and subdivisions on the mesh), or a
  skinned mesh with `draw_skin`. The draw material must have **Use Particle Trails** on. Tubes
  look right with `transform_align` Y To Velocity.
- 2D: `trail_enabled`, `trail_lifetime`, `trail_sections` (8) and
  `trail_section_subdivisions` (4) on the `GPUParticles2D`.
- Not drawn by the Compatibility renderer; CPU particles have no trails.

## 8. Timing, replays and cost

- `lifetime` with `amount` sets the rate: `amount / lifetime` particles per second.
  `explosiveness` 1 emits the whole amount at once (then `randomness` has no effect).
- `fixed_fps` (GPU default 30) caps simulation steps, collision and attractors;
  `interpolate` smooths motion between steps but not scale or colour curves; `fract_delta`
  spreads emission inside a step for smoother streams at some cost.
- `preprocess` simulates that many seconds before the first frame, at `fixed_fps` steps.
  Large values are expensive and can even crash the GPU.
- `speed_scale` 0 pauses an emitter. `use_fixed_seed` with `seed` replays an effect identically
  (for capture or replays); `request_particles_process()` with `speed_scale` 0 seeks it.
- `capture_rect()` / `capture_aabb()` return the box around the current particles, the code
  version of the editor's Generate Visibility command.
- `emit_particle(xform, velocity, color, custom, flags)` spawns single particles from code
  (impacts on a surface, footprints). Pass `EMIT_FLAG_POSITION` and the other flags for the
  values to apply, and turn on `particle_flag_preserve_color` in the material to keep the
  colour. Forward+ and Mobile only.
- Cost grows with `amount`, with the screen area the particles cover (overdraw and
  transparency, worst on phones), and with turbulence and collision.
  Measure before and after a change (`performance-optimization`).
