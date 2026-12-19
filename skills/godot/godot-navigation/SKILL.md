---
name: godot-navigation
description: >
  Godot 4 pathfinding with the navigation server: NavigationRegion2D/3D with a baked
  NavigationPolygon or NavigationMesh, NavigationAgent2D/3D movement and avoidance, navigation
  layers, links and obstacles, and AStarGrid2D for tile grids, with a headless reachability check.
  Use when an enemy will not move, gets stuck on a corner or waypoint, walks into walls, or a path
  comes back empty. Not for choosing AI behaviour or engine-neutral A* (`game-ai`), painting tiles
  (`godot-tilemap`) or Unity NavMesh (`unity-navmesh`).
---

# Godot navigation (4.x)

Get characters from A to B around walls with Godot's navigation server, and prove the level is
walkable before anyone plays it. Targets **Godot 4.8**; the timing advice applies from 4.5, when
regions started to sync asynchronously. Read `project.godot` first: its `[navigation]` section
can change cell sizes, async iterations and layer names.

## When to use

- Enemies, NPCs or units that walk to a point, chase, patrol or flee in 2D or 3D.
- A navigation mesh to bake, rebake at runtime, split by layers or join across regions.
- Grid or turn-based movement on tiles (`AStarGrid2D`).
- An agent that stands still, jitters at a waypoint, scrapes walls or never arrives.

**Not this skill:** deciding what the AI wants (FSM, behaviour trees, steering) is `game-ai`;
tile painting and `TileSet` navigation layers are `godot-tilemap`; `CharacterBody2D` movement
without pathfinding is `godot-2d-movement`.

## Workflow

1. **Inspect.** Find the `NavigationRegion2D/3D` nodes and open their resource: a baked
   `NavigationPolygon` in a `.tscn` has `vertices` and `polygons` lines; an empty one has only
   `outlines` or nothing. Note `TileMapLayer` nodes with navigation on their `TileSet`, every
   `NavigationAgent2D/3D`, and the parent each agent moves.
2. **Pick the tool.**

   | Movement | Use |
   |---|---|
   | Free movement around obstacles, any shapes | Navigation mesh + `NavigationAgent` |
   | Square or isometric grid, cell-by-cell steps, turn-based | `AStarGrid2D` (Pattern 4) |
   | Tile level where agents still move freely | Bake one region over the tiles' collision |

3. **Bake the mesh for the body that walks it.** Set `agent_radius` to the radius of the
   character's collision shape. The mesh describes where the *centre* may go, so a smaller
   margin makes bodies scrape walls and catch corners. In 3D also set `agent_height`,
   `agent_max_climb` and `agent_max_slope`, and keep `cell_size`/`cell_height` equal to the
   map's (0.25 by default). Bake in the editor (**Bake NavigationPolygon/NavigationMesh** in the
   toolbar) or at runtime with `bake_navigation_polygon()` / `bake_navigation_mesh()`.
4. **Move with the agent** (Pattern 1): one `get_next_path_position()` per physics frame,
   checked against `is_navigation_finished()` first.
5. **Query the server directly only after the map has the region** (Pattern 2).
6. **Check it.** Put each goal point (a `Marker2D/3D` is enough) in the `nav_target` group and
   run the bundled check (path relative to this skill):
   ```bash
   godot --headless --path <project> --script <skill>/assets/check_navigation.gd -- res://level.tscn
   ```
   It loads the scene, waits until the maps have synced, and exits 1 when a region has no baked
   polygons, an agent's `navigation_layers` match no region, an agent starts off the mesh, or an
   agent cannot reach a node in the `nav_target` group (or its `target_position` set in the
   scene). Pass `--group NAME` for another group and `--bake` when the game bakes at runtime. A
   pass prints `navigation problems: 0`. Then run the game once with **Debug > Visible
   Navigation** on and watch one agent reach its goal.

## Patterns

### 1. An agent-driven CharacterBody2D

```gdscript
extends CharacterBody2D

@export var speed := 120.0
@onready var agent: NavigationAgent2D = $NavigationAgent2D


func _ready() -> void:
	agent.max_speed = speed  # avoidance caps the safe velocity at max_speed (100 by default)
	agent.velocity_computed.connect(_move)


func go_to(point: Vector2) -> void:
	agent.target_position = point  # repaths now; skip it when the point has not moved


func _physics_process(_delta: float) -> void:
	var desired := Vector2.ZERO
	if not agent.is_navigation_finished():
		desired = global_position.direction_to(agent.get_next_path_position()) * speed
	if agent.avoidance_enabled:
		agent.velocity = desired  # the safe velocity arrives in velocity_computed
	else:
		_move(desired)


func _move(safe_velocity: Vector2) -> void:
	velocity = safe_velocity
	move_and_slide()
```

The agent repaths by itself when the map changes, so setting a target in `_ready()` works: the
character waits a few frames, then moves. For 3D, swap in the 3D types; with `keep_y_velocity`
(on by default) the Y part of the velocity you set, such as gravity, survives avoidance. For a chase, call `go_to()` from a
`Timer` or when the target moved more than a few units, not every frame.

### 2. Wait for the map before querying the server

Since 4.5 regions join their map asynchronously. The first map update can arrive without the
region, so a path asked for after one `physics_frame` is still empty. Wait for a condition, not
a frame count:

```gdscript
## True once the navigation map has polygons to answer queries; false after max_frames.
func wait_for_navigation(max_frames := 120) -> bool:
	var map := get_world_2d().navigation_map
	for i in max_frames:
		if NavigationServer2D.map_get_iteration_id(map) > 0 \
				and NavigationServer2D.map_get_closest_point_owner(map, global_position).is_valid():
			return true
		await get_tree().physics_frame
	return false
```

Call it from a deferred setup, not with `await` directly in `_ready()`:
`if await wait_for_navigation(): var path := NavigationServer2D.map_get_path(...)`. The
iteration check comes first because a query on a never-synced map logs an error.

### 3. Change the walkable area at runtime

- **Doors and bridges:** toggle a region's `enabled`, or move it to another navigation layer.
  This is cheap and needs no rebake.
- **Placed buildings:** add a `NavigationObstacle2D/3D` with `vertices` and
  `affect_navigation_mesh = true` under the region, then rebake on a thread:

```gdscript
func rebake(region: NavigationRegion2D) -> void:
	if region.is_baking():
		return  # one bake at a time; queue another request if you need it
	region.bake_navigation_polygon(true)  # parsing runs here, baking on a worker thread
	await region.bake_finished
```

An obstacle with `affect_navigation_mesh` cuts its shape plus `agent_radius` out of the mesh;
`carve_navigation_mesh` cuts the exact shape with no margin. Without either it only steers
avoidance and agents path straight through it.

### 4. AStarGrid2D on a TileMapLayer

```gdscript
var grid := AStarGrid2D.new()


func build_grid(layer: TileMapLayer) -> void:
	grid.region = layer.get_used_rect()
	grid.cell_size = Vector2(layer.tile_set.tile_size)
	grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_ONLY_IF_NO_OBSTACLES
	grid.update()  # clears solid points when the region or cell size changed: mark them after
	for cell in layer.get_used_cells():
		var data := layer.get_cell_tile_data(cell)
		if data and data.get_collision_polygons_count(0) > 0:
			grid.set_point_solid(cell)


func cells_between(from: Vector2i, to: Vector2i) -> Array[Vector2i]:
	return grid.get_id_path(from, to)  # [] when blocked; pass true to get the closest reachable cell
```

Turn ids into positions with `layer.map_to_local(cell)`, which also handles isometric layouts.
`get_point_path()` instead returns `offset + id * cell_size`, the cell corner by default.

## Gotchas

- **The agent stands still for a few frames, or a server path is empty at start.** The map has
  not received the region yet. Agents recover on their own; for direct queries use Pattern 2.
  Measured on 4.8 headless: three to five physics frames.
- **The agent jitters at one waypoint and never arrives.** It moves further per physics frame
  than `path_desired_distance`, so it overshoots the point back and forth. Keep
  `path_desired_distance` and `target_desired_distance` above `speed / physics ticks per second`.
  Calling `get_next_path_position()` after `is_navigation_finished()` is true also jitters.
- **It dances between two paths or looks backwards.** `target_position` is set every frame, or
  `path_max_distance` is so short that every small push forces a repath.
- **It scrapes walls or snags corners.** The mesh's `agent_radius` is smaller than the body's
  collision radius. Rebake with the real radius; a different body size needs its own mesh on its
  own map.
- **It walks into a wall.** The wall was not in the baked geometry: it is not under the region
  (default `source_geometry_mode`), its physics layer is outside `parsed_collision_mask`, or
  `parsed_geometry_type` skips it. Or avoidance pushed the agent: avoidance knows nothing of the
  mesh or of physics.
- **The agent is slower with avoidance on.** The safe velocity never exceeds the agent's
  `max_speed` (100 px/s in 2D, 10 in 3D). Set it to the character's speed.
- **`velocity_computed` gives zero or never fires.** `avoidance_enabled` is off, no
  `target_position` was set, or nothing assigns `agent.velocity` each frame.
- **It stops short of the goal.** The goal is off the mesh or in an unconnected part, so the
  path ends at the closest reachable point. `is_target_reachable()` is false; the bundled check
  reports how far short it stops. Two regions connect only where edges meet within the edge
  connection margin; use a `NavigationLink2D/3D` for jumps and teleports.
- **`A navigation mesh that uses a cell_size of ... was assigned to a navigation map set to a
  larger cell_size`.** The mesh's `cell_size` is smaller than the map's. Match them, or set the map
  with `navigation/3d/default_cell_size` (2D: `navigation/2d/default_cell_size`, 1.0).
- **`Property agent_radius is ceiled to cell_size voxel units and loses precision`.** In 3D make
  `agent_radius` a multiple of `cell_size` (and `agent_height` of `cell_height`).
- **`Grid is not initialized. Call the update method.`** `AStarGrid2D` needs `update()` after
  `region`, `cell_size`, `offset` or `cell_shape` change; that update also clears solid points.
- **The grid path cuts between two diagonal walls.** `diagonal_mode` defaults to
  `DIAGONAL_MODE_ALWAYS`. Use `ONLY_IF_NO_OBSTACLES`, or `NEVER` with Manhattan heuristics.
- **The editor froze while baking 3D.** A tiny `cell_size` over a large level makes millions of
  voxels. Raise the cell size or bake in chunks (reference, section 3).

## References

- [references/baking-and-queries.md](references/baking-and-queries.md): read when choosing bake
  settings, baking `TileMapLayer` levels, connecting regions, using layers or one map per agent
  size, tuning avoidance and obstacles, building custom path queries, or debugging performance.
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to `project.godot`):
  every pattern above and the custom path query in C#, and the C# traps.
- [assets/check_navigation.gd](assets/check_navigation.gd): the headless check used in step 6.
  It runs unchanged on scenes whose characters are C#, once the project is built.

## Related skills

- `game-ai`: perception, decisions, steering and engine-neutral A*.
- `godot-tilemap`: `TileSet` navigation layers and tiles' collision for baking.
- `godot-2d-movement`: `CharacterBody2D` movement under the agent.
- `godot-physics`: collision layers that baking reads.
- `tower-defense`, `rpg`: genre code that drives agents along routes.

## Version notes

Last verified 2026-12-19 with Godot 4.8-stable: Patterns 1, 2 and 4 and the bundled check were
run headless with 2D and 3D scenes, and the warning texts above were reproduced.

- C#: Godot 4.8 .NET with .NET 10; every block in `references/csharp.md` builds and runs,
  and the bundled check passes on a C# scene, in `tests/test_csharp_world.py`.
- 4.5 made region updates asynchronous by default
  (`navigation/world/region_use_async_iterations`, also `map_use_async_iterations`). The 4.8
  tutorials still say one `physics_frame` is enough; headless 4.8 took three to five
  (https://docs.godotengine.org/en/4.8/tutorials/migrating/upgrading_to_godot_4.5.html).
- 4.6: `AStarGrid2D.get_id_path()` and `get_point_path()` return an empty path when the start
  cell is solid (https://docs.godotengine.org/en/4.8/tutorials/migrating/upgrading_to_godot_4.6.html).
- Deprecated in the 4.8 class reference: `NavigationServer2D/3D.map_force_update()`
  (incompatible with async updates), `NavigationPolygon.make_polygons_from_outlines()` and
  `AStarGrid2D.size` (use `region`).
- Defaults in 4.8: 2D agent `path_desired_distance` 20, `target_desired_distance` 10,
  `radius` 10; 3D agent 1.0, 1.0 and 0.5; `NavigationMesh.agent_radius` 0.5,
  `NavigationPolygon.agent_radius` 10 (https://docs.godotengine.org/en/4.8/classes/class_navigationagent2d.html).
