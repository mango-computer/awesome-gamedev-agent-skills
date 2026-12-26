# 3D scene & environment reference (Godot 4.x)

Depth companion to `godot-3d-essentials`.

Contents: Transform3D; Camera3D; Lights; Environment & post-processing; Materials; Modular
characters on one skeleton; GridMap & MeshLibrary; Baked lighting & probes.

## Transform3D

A `Node3D` has a `Transform3D` = `Basis` (3x3 rotation/scale) + `origin` (Vector3).

```gdscript
global_position = Vector3(1, 0, 2)
rotate_y(deg_to_rad(90))                 # rotate about local Y
rotation_degrees = Vector3(0, 45, 0)
look_at(target_global_pos, Vector3.UP)   # global-space orientation
transform = transform.translated_local(Vector3.FORWARD * 2.0)  # move along local -Z
basis = basis.orthonormalized()          # fix drift after many rotations
```

Godot 3D convention: **-Z is forward**, +Y is up, +X is right.

## Camera3D

- `projection`: `PROJECTION_PERSPECTIVE` (fov) or `PROJECTION_ORTHOGONAL` (size).
- `fov`, `near`, `far`, `current`, `make_current()`, `clear_current()`.
- `project_ray_origin(screen_pos)` / `project_ray_normal(screen_pos)` for click-to-world
  picking (combine with a physics raycast).
- `unproject_position(world_pos)` → screen position (e.g. floating health bars).
- For follow/orbit, parent the camera to a pivot `Node3D` and rotate the pivot.

## Lights

| Node | Role | Key props |
|------|------|-----------|
| `DirectionalLight3D` | Sun (parallel rays) | `shadow_enabled`, `light_energy`, `directional_shadow_mode` |
| `OmniLight3D` | Point light | `omni_range`, `light_energy`, `shadow_enabled` |
| `SpotLight3D` | Cone | `spot_range`, `spot_angle`, `shadow_enabled` |
| `AreaLight3D` (4.7+) | Rectangle (screens, light panels) | `area_size`, `area_range`, `area_attenuation`, `area_texture` |

Common: `light_color`, `light_energy`, `light_indirect_energy`, shadow bias settings.
Too many shadow-casting lights hurts performance — bake static lighting where possible.
`AreaLight3D` costs more than omni/spot lights: in Forward+ one visible area light adds cost to every
rendered object, and the Compatibility renderer cannot draw its shadows. Keep it for close-ups
and high-end targets.

## Environment & post-processing

`WorldEnvironment.environment` (an `Environment` resource):

- **Background:** `BG_CLEAR_COLOR`, `BG_COLOR`, `BG_SKY` (with a `Sky` +
  `ProceduralSkyMaterial`/`PanoramaSkyMaterial`).
- **Ambient:** `ambient_light_source` (sky/color/disabled), `ambient_light_color`,
  `ambient_light_energy`.
- **Tonemap:** `tonemap_mode` (`TONE_MAPPER_LINEAR`, `_REINHARDT`, `_FILMIC`, `_ACES`,
  `_AGX`), `tonemap_exposure`, `tonemap_white`.
- **Post:** `glow_enabled` (+ bloom/levels), `ssao_enabled`, `ssil_enabled`,
  `sdfgi_enabled` (real-time GI), `fog_enabled`/`volumetric_fog_enabled`,
  `adjustment_enabled` (brightness/contrast/saturation + color correction).

A `CameraAttributes` resource (Practical/Physical) adds DOF, auto-exposure and exposure
controls. Assign it to `Camera3D.attributes` or to the `WorldEnvironment` node's
`camera_attributes`, not to the `Environment` resource.

Renderer support (4.8 docs, "Overview of renderers"):

| Feature | Compatibility | Mobile | Forward+ |
|---|---|---|---|
| SSAO | yes | no | yes |
| SSIL, SSR, SDFGI, volumetric fog | no | no | yes |
| Fog, glow, tonemapping, adjustments | yes | yes | yes |

## Materials

`StandardMaterial3D` (PBR) key fields: `albedo_color`/`albedo_texture`, `metallic`,
`roughness`, `normal_enabled`+`normal_texture`, `emission_enabled`+`emission`,
`transparency` (`TRANSPARENCY_ALPHA`/`ALPHA_SCISSOR`), `cull_mode`, `shading_mode`
(`SHADING_MODE_PER_PIXEL` / `UNSHADED`). Apply via `MeshInstance3D.material_override` (all
surfaces) or `set_surface_override_material(i, mat)` (per surface). `ORMMaterial3D` packs
occlusion/roughness/metallic into one texture.

## Modular characters on one skeleton

Character kits ship a base body, outfit pieces, hair and animations as separate scenes on one
rig. Each imported scene brings its own `Skeleton3D`; an outfit left on its own skeleton keeps
its rest pose while the body animates. The importer binds a glTF skin to bones **by name**, so
a piece can move to the body's skeleton when the bone names match (the order does not matter):

```gdscript
func dress(outfit: PackedScene, skeleton: Skeleton3D) -> Array[MeshInstance3D]:
    var part := outfit.instantiate()
    var worn: Array[MeshInstance3D] = []
    for node in part.find_children("*", "MeshInstance3D", true, false):
        var mesh := node as MeshInstance3D
        mesh.owner = null                        # it belonged to the outfit's scene
        mesh.get_parent().remove_child(mesh)
        skeleton.add_child(mesh)
        mesh.skeleton = mesh.get_path_to(skeleton)
        if mesh.get_blend_shape_count() > 0:
            mesh.set_blend_shape_value(0, 1.0)   # a kit's "Size" shape fits it to the body
        worn.append(mesh)
    part.free()
    return worn
```

A full base body under clothes pokes through them, and kits that bring their own arms and legs
expect only the head. Keep the body's triangles whose three vertices go mostly with the head
and neck bones; the arrays keep every vertex, and only the index changes:

```gdscript
func keep_only(instance: MeshInstance3D, bones: PackedStringArray) -> void:
    var mesh := instance.mesh as ArrayMesh
    var skin := instance.skin
    var skeleton := instance.get_node(instance.skeleton) as Skeleton3D
    var keep := {}
    for bind in skin.get_bind_count():
        var bone := String(skin.get_bind_name(bind))
        if bone.is_empty():
            bone = skeleton.get_bone_name(skin.get_bind_bone(bind))
        if bone in bones:
            keep[bind] = true
    var arrays := mesh.surface_get_arrays(0)
    var bone_ids: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
    var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
    var index: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
    var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
    var per_vertex := bone_ids.size() / vertices.size()   # 4, or 8 bones per vertex
    var kept := func(vertex: int) -> bool:
        var weight := 0.0
        for i in range(vertex * per_vertex, (vertex + 1) * per_vertex):
            if keep.has(bone_ids[i]):
                weight += weights[i]
        return weight >= 0.5
    var trimmed := PackedInt32Array()
    for i in range(0, index.size() - 2, 3):
        if kept.call(index[i]) and kept.call(index[i + 1]) and kept.call(index[i + 2]):
            trimmed.append(index[i])
            trimmed.append(index[i + 1])
            trimmed.append(index[i + 2])
    arrays[Mesh.ARRAY_INDEX] = trimmed
    var head := ArrayMesh.new()
    head.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {},
        mesh.surface_get_format(0) & Mesh.ARRAY_FLAG_USE_8_BONE_WEIGHTS)
    head.surface_set_material(0, mesh.surface_get_material(0))
    instance.mesh = head
```

Run it once in a tool script (`godot --headless --script`) and save the result with
`ResourceSaver.save(body_mesh.mesh, "res://head.res")`; the game assigns the saved mesh to the
body's `MeshInstance3D` instead of cutting while it plays.
`get_aabb()` still covers the whole body afterwards, because the vertices are still there; to
test the cut, measure the vertices the index uses. The body's meshes with one surface each are
covered; loop over `get_surface_count()` for more.

## GridMap & MeshLibrary

1. Build a scene where each child is a mesh + optional collision; export it as a
   `MeshLibrary` (Scene > Export As > MeshLibrary). In 4.7+ a dedicated `MeshLibrary` editor
   (like the 2D `TileSet` editor) makes adding and
   editing items much quicker.
2. Assign the `MeshLibrary` to the `GridMap.mesh_library` and set `cell_size`.
3. Paint in the editor, or from code (below). Orientation comes from
   `GridMap.get_orthogonal_index_from_basis(basis)`.

```gdscript
func gridmap_calls(grid: GridMap, cell: Vector3i, item_id: int, orientation: int) -> void:
    grid.set_cell_item(cell, item_id, orientation)
    print(grid.get_cell_item(cell))          # -1 if empty (GridMap.INVALID_CELL_ITEM)
    print(grid.get_used_cells())
    var centre := grid.map_to_local(cell)    # cell -> local position of its centre
    print(grid.local_to_map(centre) == cell) # position -> cell
    grid.clear()
```

## Baked lighting & probes

- `LightmapGI` — bakes static GI into lightmaps. Baked meshes need
  `gi_mode = GI_MODE_STATIC` (the default) and a UV2 layer; for imported scenes set
  **Meshes > Light Baking** to **Static Lightmaps** in the Import dock and reimport.
- `ReflectionProbe` — local cubemap reflections for an area.
- `VoxelGI` / `SDFGI` — dynamic GI (heavier). Use baked lightmaps for ship-quality static
  scenes and reserve real-time GI for dynamic needs.
