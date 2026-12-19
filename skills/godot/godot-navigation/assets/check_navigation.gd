# Headless check that a Godot 4.5+ scene's navigation works before anyone plays it: regions are
# baked, every NavigationAgent2D/3D stands on the navigation mesh, shares a navigation layer with
# a region, and can reach the targets you mark. Needs no GPU.
#
# Run from the project folder (the scene after "--" defaults to the main scene):
#   godot --headless --path . --script /abs/path/to/check_navigation.gd -- res://level.tscn
# Options after the scene:
#   --group NAME  nodes in this group are targets every agent must reach (default nav_target)
#   --bake        bake every region before checking, for games that bake at runtime
# Exit code 0 means no problems and 1 means problems were found (listed on stderr).
extends SceneTree

const SETTLE_FRAMES := 10  # physics frames without a map change before the maps count as synced
const MAX_FRAMES := 300

var _last_change := 0
var _frames := 0


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var path := ""
	var group := "nav_target"
	var bake := false
	var i := 0
	while i < args.size():
		match args[i]:
			"--group":
				i += 1
				group = args[i] if i < args.size() else group
			"--bake":
				bake = true
			_:
				path = args[i]
		i += 1
	if path == "":
		path = ProjectSettings.get_setting("application/run/main_scene", "")
	var packed := load(path) as PackedScene if path != "" else null
	if packed == null:
		push_error("cannot load scene '%s'; pass one after --" % path)
		quit(1)
		return
	await process_frame  # root is not inside the tree until the first frame
	var scene := packed.instantiate()
	root.add_child(scene)

	var problems := PackedStringArray()
	var regions := scene.find_children("*", "NavigationRegion2D", true, false)
	regions.append_array(scene.find_children("*", "NavigationRegion3D", true, false))
	for region in regions:
		if not region.enabled:
			continue
		var is_2d := region is NavigationRegion2D
		if bake:
			if is_2d:
				region.bake_navigation_polygon(false)
			else:
				region.bake_navigation_mesh(false)
		var navmesh: Resource = region.navigation_polygon if is_2d else region.navigation_mesh
		if navmesh == null:
			problems.append("%s has no %s" % [scene.get_path_to(region),
					"NavigationPolygon" if is_2d else "NavigationMesh"])
		elif navmesh.get_polygon_count() == 0:
			problems.append("%s has no baked polygons: bake it in the editor, or pass --bake if"
					% scene.get_path_to(region) + " the game bakes it at runtime")

	NavigationServer2D.map_changed.connect(_on_map_changed)
	NavigationServer3D.map_changed.connect(_on_map_changed)
	var agents := scene.find_children("*", "NavigationAgent2D", true, false)
	agents.append_array(scene.find_children("*", "NavigationAgent3D", true, false))
	var maps := {}  # map RID -> true for 2D, false for 3D
	for agent in agents:
		if agent.get_parent() is Node2D or agent.get_parent() is Node3D:
			maps[agent.get_navigation_map()] = agent is NavigationAgent2D
	for region in regions:
		maps[region.get_navigation_map()] = region is NavigationRegion2D
	# Since 4.5 regions sync asynchronously, so one physics frame is not enough: wait until every
	# map has synced and then stayed unchanged for a few frames.
	while _frames < MAX_FRAMES:
		await physics_frame
		_frames += 1
		if maps.keys().all(func(m: RID) -> bool: return _has_synced(m, maps[m])) \
				and _frames - _last_change >= SETTLE_FRAMES:
			break
	for map in maps:
		if not _has_synced(map, maps[map]):
			problems.append("a %s navigation map never synchronized; it has no enabled region"
					% ("2D" if maps[map] else "3D"))

	var targets := scene.get_tree().get_nodes_in_group(group)
	for agent in agents:
		var parent := agent.get_parent()
		var label := String(scene.get_path_to(agent))
		if not (parent is Node2D or parent is Node3D):
			problems.append("%s must be the child of a Node2D or Node3D that it moves" % label)
			continue
		var map: RID = agent.get_navigation_map()
		var is_2d: bool = agent is NavigationAgent2D
		if not _has_synced(map, is_2d):
			continue
		var server: Object = NavigationServer2D if is_2d else NavigationServer3D
		var layers := 0
		for rid in server.map_get_regions(map):
			if server.region_get_enabled(rid):
				layers |= server.region_get_navigation_layers(rid)
		if agent.navigation_layers & layers == 0:
			problems.append("%s uses navigation_layers %d but no enabled region on its map has any"
					% [label, agent.navigation_layers] + " of them")
			continue
		var from = parent.global_position
		var tolerance: float = maxf(agent.radius, agent.target_desired_distance)
		var gap := _gap(from, server.map_get_closest_point(map, from), is_2d)
		if gap > tolerance:
			problems.append("%s starts %.2f units off the navigation mesh (inside a wall, or the"
					% [label, gap] + " mesh was baked without this area)")
			continue
		var goals := {}
		for target in targets:
			if (is_2d and target is Node2D) or (not is_2d and target is Node3D):
				goals[String(scene.get_path_to(target))] = target.global_position
		var zero = Vector2.ZERO if is_2d else Vector3.ZERO
		if agent.target_position != zero:
			goals["its target_position"] = agent.target_position
		for goal in goals:
			var to = goals[goal]
			var route = server.map_get_path(map, from, to, true, agent.navigation_layers)
			var end = from if route.is_empty() else route[route.size() - 1]
			var miss := _gap(to, end, is_2d)
			if miss > tolerance:
				problems.append("%s cannot reach %s: the best path stops %.2f units short"
						% [label, goal, miss])

	for problem in problems:
		push_error(problem)
	print("navigation problems: %d (regions: %d, agents: %d, targets: %d, physics frames waited: %d)"
			% [problems.size(), regions.size(), agents.size(), targets.size(), _frames])
	quit(1 if problems.size() > 0 else 0)


func _on_map_changed(_map: RID) -> void:
	_last_change = _frames


func _has_synced(map: RID, is_2d: bool) -> bool:
	var server: Object = NavigationServer2D if is_2d else NavigationServer3D
	return map.is_valid() and server.map_get_iteration_id(map) > 0


# 2D: plain distance. 3D: horizontal distance, unless the height differs by more than 1 unit,
# because a 3D navigation mesh floats a little above the floor it was baked from.
func _gap(a, b, is_2d: bool) -> float:
	if is_2d:
		return a.distance_to(b)
	var flat := Vector2(a.x, a.z).distance_to(Vector2(b.x, b.z))
	return flat if absf(a.y - b.y) <= 1.0 else maxf(flat, absf(a.y - b.y))
