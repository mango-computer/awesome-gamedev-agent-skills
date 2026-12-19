# Baking, regions, avoidance and queries (Godot 4.8)

Contents: 1. Bake settings · 2. What the baker reads · 3. Runtime and chunked baking ·
4. Joining regions and links · 5. Layers and one map per agent size · 6. Avoidance and
obstacles · 7. Custom path queries · 8. Debugging and cost

## 1. Bake settings

`NavigationPolygon` (2D) and `NavigationMesh` (3D) describe where an agent's **centre** may go.
Defaults are from the 4.8 class reference.

| 2D `NavigationPolygon` | Default | Notes |
|---|---|---|
| `agent_radius` | 10.0 | Margin eroded from walls. Use the body's collision radius. At 0.0 the baker cannot fix overlapping outlines |
| `cell_size` | 1.0 | Must match the map (`navigation/2d/default_cell_size`, 1.0) |
| `parsed_geometry_type` | `PARSED_GEOMETRY_BOTH` | Meshes (Polygon2D, MeshInstance2D, MultiMeshInstance2D, tiles) and/or static colliders |
| `parsed_collision_mask` | all bits | Physics layers read for static colliders |
| `source_geometry_mode` | `ROOT_NODE_CHILDREN` | Or `GROUPS_WITH_CHILDREN` / `GROUPS_EXPLICIT` with `source_geometry_group_name` |
| `baking_rect`, `border_size` | empty, 0 | Limit the bake to a rectangle, for chunks |

Baking a `NavigationPolygon` needs at least one traversable outline for the outer bounds.

| 3D `NavigationMesh` | Default | Notes |
|---|---|---|
| `agent_radius` | 0.5 | Rounded up to a multiple of `cell_size` (with a warning) |
| `agent_height` | 1.5 | Minimum floor-to-ceiling clearance; rounded up to `cell_height` |
| `agent_max_climb` | 0.25 | Step height; rounded down to `cell_height` |
| `agent_max_slope` | 45.0 | Degrees |
| `cell_size`, `cell_height` | 0.25, 0.25 | Must match the map (`navigation/3d/default_cell_size`, `default_cell_height`) |
| `geometry_parsed_geometry_type`, `geometry_collision_mask`, `geometry_source_geometry_mode` | as 2D | Same roles as the 2D fields, different names |
| `filter_baking_aabb`, `border_size` | empty, 0 | Limit the bake to a box, for chunks |

A smaller `cell_size` gives a more exact mesh and a much longer bake. A mesh whose `cell_size`
is smaller than the map's logs a mismatch warning on assignment.

## 2. What the baker reads

- Only nodes under the region by default. Walls elsewhere in the scene are ignored unless the
  mode uses a group and the walls are in it.
- Prefer static colliders over visual meshes for runtime bakes: parsing meshes reads them back
  from the rendering server, which stalls.
- `TileMapLayer` parsing is slow at runtime; bake large tile levels in the editor.
- Tiles can carry their own navigation polygons (a navigation layer in the `TileSet`, painted
  per tile; see `godot-tilemap`). These are used as drawn, with no bake step, so they get no
  `agent_radius` margin. For bodies that must keep clear of walls, bake one region over the
  tiles' collision instead and turn `navigation_enabled` off on the `TileMapLayer`.
- `NavigationObstacle2D/3D` with `affect_navigation_mesh` removes its `vertices` shape plus
  `agent_radius` from the bake; `carve_navigation_mesh` removes the exact shape.

## 3. Runtime and chunked baking

- `region.bake_navigation_polygon(on_thread := true)` / `bake_navigation_mesh(...)` parse the
  source geometry on the main thread (the scene tree is not thread-safe), then bake on a worker
  thread and emit `bake_finished`. `is_baking()` is true meanwhile.
- Server-side route for code-built geometry: `NavigationServer2D.parse_source_geometry_data()`
  into a `NavigationMeshSourceGeometryData2D`, then `bake_from_source_geometry_data_async()`
  with a callback (3D: the same names with `NavigationMesh`/`...3D`). You can also fill the
  source geometry yourself and skip parsing.
- **Chunks for big worlds:** bake each chunk with `baking_rect` (2D) or `filter_baking_aabb`
  (3D) set to the chunk, plus a `border_size` so the chunk edges are not eroded by
  `agent_radius`; neighbouring chunk regions then join at their shared edges.

## 4. Joining regions and links

- Regions on one map merge where their edges overlap, and connect where free edges lie within
  the edge connection margin (`navigation/2d/default_edge_connection_margin` 1.0,
  `navigation/3d/...` 0.25). Turn this off per region with `use_edge_connections = false`.
- Since 4.5 each region merges its own mesh first, then the map joins the remaining free edges.
  Stacked or overlapping meshes now show more merge errors; lower
  `navigation/2d|3d/merge_rasterizer_cell_scale` if edges fail to merge.
- `NavigationLink2D/3D` joins two points that no edge joins: a jump, a ladder, a teleporter.
  Set `start_position`, `end_position`, `bidirectional`, `navigation_layers` and costs. Agents
  emit `link_reached(details)` there, so the game can play the jump and move the body itself.
- `enter_cost` and `travel_cost` on regions and links weight the search (mud, danger zones).

## 5. Layers and one map per agent size

- `navigation_layers` (32 bits, names under Project Settings > Layer Names > 2D/3D Navigation)
  decide which regions a query may use. A region with no shared bit is skipped. Changing an
  agent's layers applies to its next query; switching a region's layers waits for the next sync.
- Swapping layers is a cheap way to open and close routes without rebaking.
- One mesh serves one body size. For a small and a large unit type, bake two meshes with
  different `agent_radius`, put each region on its own map
  (`var map := NavigationServer2D.map_create()`, `NavigationServer2D.map_set_active(map, true)`,
  `region.set_navigation_map(map)`) and give each agent the map for its size
  (`agent.set_navigation_map(map)`). Set the new map's cell size to match the meshes.
- Physics layers do not affect navigation at runtime; they only filter what the baker reads.

## 6. Avoidance and obstacles

- Avoidance (RVO) adjusts velocities between agents and obstacles. It knows nothing of the
  navigation mesh or physics, so the safe velocity can push an agent off the mesh or into a
  wall. Keep it for crowds; it costs noticeable time with many agents.
- Per agent: `avoidance_enabled`, `radius`, `max_speed` (caps the safe velocity),
  `neighbor_distance`, `max_neighbors`, `time_horizon_agents`, `time_horizon_obstacles`,
  `avoidance_layers`/`avoidance_mask` (an agent avoids others whose layers match its mask) and
  `avoidance_priority`. 3D agents avoid on the XZ plane unless `use_3d_avoidance` is on.
- Set `agent.velocity` every physics frame and move in `velocity_computed`. The agent needs a
  `target_position`, or the safe velocity stays zero.
- After teleporting an agent, call `set_velocity_forced()` in the same frame; calling it every
  frame can get agents stuck.
- `NavigationObstacle2D/3D` with a `radius` is a moving avoidance obstacle (give it `velocity`);
  with `vertices` it is a static outline that agents keep out of. Avoidance can fail in
  symmetric setups, such as two agents moving straight at each other.

## 7. Custom path queries

Use a query object when the agent's single path is not enough: previews, AI that compares
several routes, or paths limited to some regions.

```gdscript
var params := NavigationPathQueryParameters2D.new()
var result := NavigationPathQueryResult2D.new()

func path_between(from: Vector2, to: Vector2) -> PackedVector2Array:
	params.map = get_world_2d().navigation_map
	params.start_position = from
	params.target_position = to
	params.navigation_layers = 1
	NavigationServer2D.query_path(params, result)
	return result.path
```

- `path_postprocessing`: `CORRIDORFUNNEL` (default, shortest), `EDGECENTERED` (through edge
  middles, for grid-like movement) or `NONE`.
- `simplify_path` with `simplify_epsilon` drops near-collinear points.
- `path_search_max_polygons` (4096) and `path_search_max_distance` (0 = unlimited) bound the
  search; `path_return_max_length` and `path_return_max_radius` shorten the returned path.
- `included_regions` / `excluded_regions` restrict the search; `metadata_flags` asks for point
  types, RIDs and owners (`result.path_owner_ids` tells you which region or link each point is on).
- The same settings exist on `NavigationAgent2D/3D`.
- `NavigationServer2D.map_get_random_point(map, layers, uniformly)` picks a wander target.

## 8. Debugging and cost

- **Debug > Visible Navigation** in the editor draws meshes, edge connections and links while
  the game runs (debug builds only). `NavigationServer2D.set_debug_enabled(true)` turns it on
  from code; colours and options live under the debug navigation project settings.
- `agent.debug_enabled = true` draws that agent's current path.
- The Debugger's Monitors tab shows the navigation process time and counts of maps, regions,
  agents, polygons and edges (`Performance.NAVIGATION_2D_*` and `NAVIGATION_3D_*` in code).
  Pathfinding cost is not part of the process time.
- `NavigationServer2D.get_process_info()` with the `INFO_*` values reads the same counts.
- Debug visuals come from scene nodes; regions made only through the server API are not drawn.
