# Follow and framing

Contents:
1. Why `1 - exp(-rate*dt)` (frame-rate-independent smoothing)
2. Full 2D rig: deadzone, look-ahead, bounds
3. 3D third-person orbit
4. First-person look
5. Multi-target and group framing, split-screen
6. Cinematic blends and transitions
7. Per-engine rig summary (Godot 4.8, Cinemachine 3)
8. Behind and first-person views over world-space game logic

Snippets target Godot 4.8 and Unity 6.3 LTS with Cinemachine 3.

## 1. Why `1 - exp(-rate*dt)` (frame-rate-independent smoothing)

A naive `pos = lerp(pos, target, k)` applies `k` *per frame*, so at 144 FPS it smooths far more
per second than at 30 FPS — the feel changes with hardware. Exponential smoothing fixes the rate
*per second*:

```text
t = 1 - exp(-rate * dt)      # rate ≈ 5 (floaty) .. 12 (snappy)
pos = lerp(pos, target, t)   # identical convergence at any frame rate
```

A critically-damped spring (Unity `Vector3.SmoothDamp`, or a hand-rolled spring with `smoothTime`)
gives the same frame-rate independence plus velocity continuity (no overshoot). Prefer the
engine's built-in spring/smoothing before hand-rolling.

## 2. Full 2D rig: deadzone + look-ahead + bounds

Order of operations each frame, after the target moves:

1. Compute target overflow beyond the **deadzone** (box or circle) → move the focus by the
   overflow only.
2. Add **look-ahead**: `focus += dir_of_motion * lookAheadDist`, but **ease the look-ahead offset
   itself** toward its goal so a direction flip doesn't snap the view.
3. **Smooth** the camera toward the focus (section 1).
4. **Clamp** so the *visible rectangle* stays in bounds: clamp camera center to
   `[min + halfView, max - halfView]` per axis (clamp the view, not the center).

```gdscript
# Godot 4.8: clamp the VIEW, accounting for zoom and viewport size.
func _clamp_to_level(center: Vector2) -> Vector2:
    var half := get_viewport_rect().size * 0.5 / zoom
    return Vector2(
        clampf(center.x, level_rect.position.x + half.x, level_rect.end.x - half.x),
        clampf(center.y, level_rect.position.y + half.y, level_rect.end.y - half.y))
# If the level is smaller than the view on an axis, center on that axis instead of clamping.
```

Tunables: deadzone `32–64 px`, look-ahead `40–120 px` eased over `0.2–0.4 s`, smoothing
`rate 6–10`.

## 3. 3D third-person orbit

- **Rig:** an invisible pivot at the character's shoulder/head height; yaw on the pivot, pitch on
  a child; the camera sits `springLength` behind the pivot. Godot cameras look down -Z, so a
  `SpringArm3D` casts along its +Z and places its children at `+spring_length`.
- **Collision:** a spring arm (Godot `SpringArm3D`) or occlusion ray casts from pivot to desired
  camera position and shortens to the first hit so the camera never clips through walls.
- **Pitch clamp:** ~`[-80°, +45°]` so the camera can't flip or bury into the floor.
- **Sensitivity & invert:** expose look sensitivity and invert-Y (see `input-systems`).
- **Cinemachine 3 (Unity 6.3 LTS):** a `CinemachineCamera` (namespace `Unity.Cinemachine`) with an
  **Orbital Follow** component and a **Cinemachine Deoccluder** (collision); the
  `CinemachineBrain` on the `Camera` blends between cameras. This replaces the v2
  `CinemachineVirtualCamera` / `CinemachineCollider` names.

## 4. First-person look

- Yaw rotates the body (so movement aligns with view); pitch rotates only the camera head.
- Clamp pitch; never let roll accumulate.
- Mouse: capture the cursor (`Input.mouse_mode = Input.MOUSE_MODE_CAPTURED`) and read
  `InputEventMouseMotion.screen_relative`, which is not scaled by the stretch settings.
- Stick: apply a response curve + deadzone (see `input-systems`) and frame-rate-scaled turn rate.
- Hide the player's own head, not the whole body: put the head, hair and headwear meshes alone on
  a render layer (`MeshInstance3D.layers`) and clear that bit from the first-person camera's
  `cull_mask`. The other cameras still draw it, and the arms and a held weapon stay in view.

## 5. Multi-target / group framing

- Compute the bounding box of all targets; place the camera at the box center.
- **2D:** set zoom so the box (plus padding) fits the viewport; clamp zoom min/max.
- **3D:** dolly the camera back / adjust FOV to fit the box. In Cinemachine 3, point the camera's
  Tracking Target at a `CinemachineTargetGroup` and add `CinemachineGroupFraming`.
- **Split-screen:** one camera per player rendering to a viewport rectangle; budget the extra
  render cost (`performance-optimization`).

## 6. Cinematic blends & transitions

- Blend between gameplay and cutscene cameras over a short time (ease-in-out). Cinemachine blends
  automatically when you change the active camera's priority; in Godot, tween a rig between marker
  transforms or switch cameras behind a fade (`make_current()`; `Camera3D` also has `current`).
- Reset smoothing state on hard cuts/teleports so the camera doesn't slingshot across the map.

## 7. Per-engine rig summary

Unity column: Cinemachine 3.x, namespace `Unity.Cinemachine`. The v2 components (`CinemachineVirtualCamera`, `CinemachineCollider`,
`CinemachineFramingTransposer`) are marked deprecated in 3.x and point to `CinemachineCamera`,
`CinemachineDeoccluder` and `CinemachinePositionComposer`; do not use them in new code.
`CinemachineDeoccluder` keeps the target in line of sight; `CinemachineDecollider` only pulls the
camera out of geometry it intersects.

| Need | Godot 4.8 | Unity 6.3 LTS |
|------|-----------|---------|
| 2D follow + smoothing + limits | `Camera2D` (`position_smoothing_*`, `limit_*`, `drag_*`) | `CinemachineCamera` + `CinemachinePositionComposer` (Damping, Dead Zone, Lookahead) + `CinemachineConfiner2D` |
| 3D follow/orbit | pivot + `SpringArm3D` + `Camera3D` | `CinemachineCamera` + `CinemachineOrbitalFollow` + `CinemachineDeoccluder` (or `CinemachineDecollider`) |
| Shake | additive `offset` from `game-feel` (`Camera2D.offset` can show past `limit_*`) | `CinemachineBasicMultiChannelPerlin` (noise); `CinemachineImpulseSource` + `CinemachineImpulseListener` (impacts) |
| Bounds | `limit_*` / manual clamp | `CinemachineConfiner2D/3D` |
| Group framing | manual bounding box + zoom | `CinemachineTargetGroup` + `CinemachineGroupFraming` |
| Addon option | `PhantomCamera` (declarative 2D/3D rigs) | built-in Cinemachine |

## 8. Behind and first-person views over world-space game logic

A top-down or three-quarter game often moves the player in world space (up is -Z) and turns it
toward where it walks. Add a behind or first-person view and that loop spins: the camera follows
the facing, the input is relative to the camera, and the facing follows the input. Give the
camera its own heading instead, and translate its controls into what the logic already reads: a
move turned by the camera's heading, and a point ahead to face. The player then walks sideways
on left and right while facing forward, and turning keys or mouse look move the camera, which
the player follows.

```gdscript
# yaw: the camera's heading in radians (0 looks down -Z, positive turns left).
func camera_input(move: Vector2, yaw: float, body: Vector3) -> Dictionary:
    var forward := Vector3(-sin(yaw), 0.0, -cos(yaw))
    var right := Vector3(-forward.z, 0.0, forward.x)
    var world := right * move.x - forward * move.y      # move.y > 0 is back (ui_down)
    return {
        "move": Vector2(world.x, world.z),               # the world-space move the logic reads
        "aim_at": body + forward * 20.0,                 # face ahead of the camera
    }
```

Keep the three-quarter views on plain world-space input; only the views that follow the
player's heading translate. The logic, its tests and its state machine do not change.
