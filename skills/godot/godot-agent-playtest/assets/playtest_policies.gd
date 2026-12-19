# playtest_policies.gd (Godot 4.8): the decision makers that playtest_run.gd drives.
# Every physics tick a policy gets the game's observation and returns the actions to hold until
# the next tick. Add a policy by extending Policy and adding its name to create().
extends RefCounted


static func create(options: Dictionary) -> Policy:
	var policy: Policy
	match options.policy:
		"route":
			policy = RoutePolicy.new()
		"random":
			policy = RandomExplorer.new()
		"seek":
			policy = GoalSeeker.new()
		_:
			return null
	policy.options = options
	policy.moves = str(options.actions).split(",")
	policy.rng.seed = int(options.seed)
	return policy if policy.moves.size() == 4 and policy.setup() else null


class Policy extends RefCounted:
	var options: Dictionary
	var moves: PackedStringArray                # left, right, up, down
	var rng := RandomNumberGenerator.new()
	## Set it to {"kind": "unreachable", ...} and the run logs it and ends with that result.
	var problem := {}

	func setup() -> bool:
		return true

	func decide(_obs: Dictionary, _frame: int, _tree: SceneTree) -> PackedStringArray:
		return PackedStringArray()

	func finished(_frame: int) -> bool:
		return false

	## The actions that push toward `direction`: up to two of left, right, up, down (y grows down).
	static func direction_actions(direction: Vector2, move_actions: PackedStringArray) -> PackedStringArray:
		var held := PackedStringArray()
		if direction.length() < 0.001:
			return held
		var d := direction.normalized()
		if d.x < -0.38:                         # sin(22.5 degrees): eight even sectors
			held.append(move_actions[0])
		elif d.x > 0.38:
			held.append(move_actions[1])
		if d.y < -0.38:
			held.append(move_actions[2])
		elif d.y > 0.38:
			held.append(move_actions[3])
		return held


## Replays the "playtest_input" lines of a JSONL file: a hand-written route or the log of an earlier run.
## A step holds its actions from its frame until the next step.
class RoutePolicy extends Policy:
	var _steps: Array[Dictionary] = []

	func setup() -> bool:
		var text := FileAccess.get_file_as_string(options.route)
		for line in text.split("\n", false):
			var entry: Variant = JSON.parse_string(line)
			if entry is Dictionary and entry.get("event") == "playtest_input":
				_steps.append({"frame": int(entry.frame), "actions": PackedStringArray(entry.data.actions)})
		_steps.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a.frame < b.frame)
		return not _steps.is_empty()

	func decide(_obs: Dictionary, frame: int, _tree: SceneTree) -> PackedStringArray:
		var held := PackedStringArray()
		for step in _steps:
			if step.frame > frame:
				break
			held = step.actions
		return held

	## A route that ends by releasing everything stops one second later; otherwise at the time limit.
	func finished(frame: int) -> bool:
		return _steps[-1].actions.is_empty() and frame > _steps[-1].frame + Engine.physics_ticks_per_second


## Holds a random heading for 10 to 40 ticks, or until it has not moved for 10 ticks, preferring
## cells it has seen least (count-based novelty). Sometimes adds one of the --extra actions.
class RandomExplorer extends Policy:
	var _current := PackedStringArray()
	var _until := 0
	var _visits := {}
	var _last: Variant = null
	var _blocked := 0

	func decide(obs: Dictionary, frame: int, _tree: SceneTree) -> PackedStringArray:
		var pos: Variant = obs.get("player")
		var cell_size := float(options.cell)
		if pos is Vector2:
			var cell: Vector2 = (pos / cell_size).floor()
			_visits[cell] = int(_visits.get(cell, 0)) + 1
			_blocked = _blocked + 1 if _last != null and pos.distance_to(_last) < 0.5 else 0
			_last = pos
		if frame < _until and _blocked < 10:
			return _current
		_blocked = 0
		_until = frame + rng.randi_range(10, 40)
		var weights := PackedFloat32Array()
		for i in 8:
			var ahead: Variant = null
			if pos is Vector2:
				ahead = ((pos + Vector2.RIGHT.rotated(TAU * i / 8.0) * cell_size) / cell_size).floor()
			weights.append(1.0 / (1.0 + float(_visits.get(ahead, 0))))
		var heading := Vector2.RIGHT.rotated(TAU * rng.rand_weighted(weights) / 8.0)
		_current = direction_actions(heading, moves)
		var extra: PackedStringArray = str(options.extra).split(",", false)
		if not extra.is_empty() and rng.randf() < 0.25:
			_current.append(extra[rng.randi() % extra.size()])
		return _current


## Follows a NavigationServer2D path from observe()'s "player" to its "goal". Ten failed path
## queries in a row (one second) mean the goal is unreachable.
class GoalSeeker extends Policy:
	var _path := PackedVector2Array()
	var _misses := 0

	func decide(obs: Dictionary, frame: int, tree: SceneTree) -> PackedStringArray:
		var pos: Variant = obs.get("player")
		var goal: Variant = obs.get("goal")
		if not (pos is Vector2 and goal is Vector2):
			problem = {"kind": "no_goal", "message": "seek needs observe() to return 2D 'player' and 'goal'"}
			return PackedStringArray()
		if frame % 6 == 0:
			var map := tree.root.find_world_2d().navigation_map
			_path = NavigationServer2D.map_get_path(map, pos, goal, true)
			if _path.is_empty() or _path[-1].distance_to(goal) > float(options.cell) * 0.5:
				_misses += 1
				if _misses >= 10:
					problem = {"kind": "unreachable", "from": pos, "to": goal,
							"path_end": null if _path.is_empty() else _path[-1]}
				return PackedStringArray()
			_misses = 0
		while _path.size() > 1 and _path[0].distance_to(pos) < 4.0:
			_path.remove_at(0)
		if _path.is_empty():
			return PackedStringArray()
		return direction_actions(_path[0] - pos, moves)
