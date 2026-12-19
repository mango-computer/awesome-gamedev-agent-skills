# playtest_run.gd (Godot 4.8): plays a scene with a bot and writes what happened as JSON Lines.
# Copy it and playtest_policies.gd to res://playtest/, then run from the project folder:
#   godot --headless --path . --fixed-fps 60 --script res://playtest/playtest_run.gd -- --policy random --seed 7
#
# Options after "--" (defaults in brackets):
#   --scene PATH        scene to play [the project's main scene]
#   --policy NAME       route, random or seek [random]
#   --seed N            seeds the bot and the global RNG (randi, randf) [1]
#   --time-limit S      game seconds before the run ends [60]
#   --out PATH          JSONL log [user://playtest/<run>.jsonl]; res://, user:// or absolute
#   --run NAME          run id written on every line [<policy>-<seed>]
#   --route PATH        route policy: a JSONL file whose "playtest_input" lines say what to hold from which frame
#   --actions L,R,U,D   the four movement actions [move_left,move_right,move_up,move_down]
#   --extra A,B         actions the random policy may also press, such as jump [none]
#   --input MODE        action (Input.action_press) or event (Input.parse_input_event) [action]
#   --cell PX           grid size for coverage and novelty [32]
#   --stuck-seconds S   holding movement this long without getting anywhere is "stuck" [3]
#   --stuck-radius PX   staying this close to where it was counts as not getting anywhere [16]
#   --hitch-ms MS       a frame at least this long is logged as a hitch [50]
#
# The game exposes a node in group "playtest_probe" with observe() -> Dictionary and a
# game_event(name, data) signal (see SKILL.md). Without one, the bot reads the position of the
# first node in group "player" and can report performance, errors, coverage and stuck spots only.
# Events follow godot-telemetry's event contract: core names carry its fields, bot-only events start
# with playtest_ (references/run-events.md).
# Exit code: 0 once run_end is written, whatever the result; 2 when the run cannot start.
extends SceneTree

const Policies := preload("playtest_policies.gd")
const SCHEMA := "godot-agent-playtest"
const VERSION := 1
const ESCAPE_HOLD := 30                     # physics frames per direction while escaping

var options := {                           # --time-limit sets options.time_limit
	"scene": "", "policy": "random", "seed": 1, "time_limit": 60.0, "out": "", "run": "",
	"route": "", "actions": "move_left,move_right,move_up,move_down", "extra": "",
	"input": "action", "cell": 32.0, "stuck_seconds": 3.0, "stuck_radius": 16.0, "hitch_ms": 50.0,
}
var _policy: Policies.Policy
var _file: FileAccess
var _catcher := ErrorCatcher.new()
var _seq := 0
var _frame := 0
var _start_usec := 0
var _last_usec := 0
var _frame_ms := PackedFloat32Array()
var _held := PackedStringArray()
var _probe: Node
var _pos: Variant = null
var _visited := {}
var _deaths := 0
var _errors := 0
var _attempts := {}                         # the game's level_start events per level id
var _attempt := 1                           # until the game's first level_start, the run is attempt 1
var _level_frame := 0
var _level_usec := 0
var _level_deaths := 0
var _checkpoint: Variant = null             # id of the last checkpoint since the level started
var _checkpoint_frame := 0
var _anchor: Variant = null                 # where the player was when it last moved
var _anchor_frame := 0
var _escape_from: Variant = null            # set while trying every direction to get unstuck
var _escape_frame := 0
var _ended := false


## Collects engine and script errors as they are logged. Godot may call it from other threads.
## Fields as godot-telemetry's error event: kind, message (200 characters at most), source.
class ErrorCatcher extends Logger:
	var _mutex := Mutex.new()
	var _errors: Array[Dictionary] = []

	func _log_error(function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, backtraces: Array[ScriptBacktrace]) -> void:
		if error_type == ERROR_TYPE_WARNING:
			return
		var source := "%s:%d" % [file, line]
		for trace in backtraces:                # the innermost project frame, when there is one
			if trace.get_frame_count() > 0 and trace.get_frame_file(0).begins_with("res://"):
				source = "%s:%d" % [trace.get_frame_file(0), trace.get_frame_line(0)]
				break
		var message := rationale if not rationale.is_empty() else code
		_mutex.lock()
		_errors.append({"kind": ["error", "warning", "script", "shader"][error_type], "message": message.left(200),
				"source": source, "function": function})
		_mutex.unlock()

	func take() -> Array[Dictionary]:
		_mutex.lock()
		var taken := _errors.duplicate()
		_errors.clear()
		_mutex.unlock()
		return taken


func _initialize() -> void:
	_start.call_deferred()                  # the root joins the tree after _initialize()


func _start() -> void:
	var problem := _parse_args(OS.get_cmdline_user_args())
	var packed: PackedScene = null
	if problem.is_empty():
		packed = load(options.scene) as PackedScene
		if packed == null:
			problem = "cannot load scene '%s'" % options.scene
	if problem.is_empty():
		_policy = Policies.create(options)
		if _policy == null:
			problem = "unknown policy '%s' or unreadable route" % options.policy
	if problem.is_empty():
		DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(options.out).get_base_dir())
		_file = FileAccess.open(options.out, FileAccess.WRITE)
		if _file == null:
			problem = "cannot write '%s'" % options.out
	if not problem.is_empty():
		printerr("PLAYTEST_ERROR %s" % problem)
		quit(2)
		return
	seed(int(options.seed))                 # games that use randi()/randf() replay the same way
	# Path queries settle on a fixed frame only with synchronous map updates.
	NavigationServer2D.map_set_use_async_iterations(root.find_world_2d().navigation_map, false)
	NavigationServer3D.map_set_use_async_iterations(root.find_world_3d().navigation_map, false)
	OS.add_logger(_catcher)
	var scene := packed.instantiate()
	root.add_child(scene)
	current_scene = scene
	_start_usec = Time.get_ticks_usec()
	_last_usec = _start_usec
	_level_usec = _start_usec
	physics_frame.connect(_tick)            # emitted before any node's _physics_process()
	process_frame.connect(_measure_frame)
	_log("run_start", {
		"schema": SCHEMA, "policy": options.policy, "seed": options.seed, "scene": options.scene,
		"engine": Engine.get_version_info().string, "ticks": Engine.physics_ticks_per_second,
		"headless": DisplayServer.get_name() == "headless", "input": options.input,
		"time_limit": options.time_limit, "cell": options.cell,
		"probe": _find_probe() != null, "ts": Time.get_datetime_string_from_system(true) + "Z",
	})


func _tick() -> void:
	if _ended:
		return
	_drain_errors()
	var obs := _observe()
	_pos = obs.get("player")
	if _pos != null:
		var cell := _cell_of(_pos)
		_visited[cell] = int(_visited.get(cell, 0)) + 1
	if _frame % 30 == 0:
		_log("playtest_sample", {"pos": _pos, "status": obs.get("status", "playing"), "cells": _visited.size()})
	if _frame > 0 and _frame % Engine.physics_ticks_per_second == 0:
		_log_perf()
	var status := str(obs.get("status", "playing"))
	if status == "won" or status == "lost":
		_end(status)
		return
	if _frame >= int(float(options.time_limit) * Engine.physics_ticks_per_second):
		_end("time_limit")
		return
	var actions := _escape_actions() if _escape_from != null else _policy.decide(obs, _frame, self)
	if _ended:
		return                              # _escape_actions() gave up: softlock
	if not _policy.problem.is_empty():
		_log("playtest_" + _policy.problem.kind, _policy.problem)
		_end(_policy.problem.kind)
		return
	if _policy.finished(_frame):
		_end("route_end")
		return
	_hold(actions)
	_watch_stuck()
	_frame += 1


func _observe() -> Dictionary:
	var probe := _find_probe()
	if probe != null:
		var obs: Dictionary = probe.call("observe" if probe.has_method("observe") else "Observe")
		return obs
	var player := get_first_node_in_group("player")
	if player is Node2D or player is Node3D:
		return {"player": player.global_position}
	return {}


func _find_probe() -> Node:
	if is_instance_valid(_probe) and _probe.is_inside_tree():
		return _probe
	_probe = get_first_node_in_group("playtest_probe")
	if _probe != null:
		var signal_name := "game_event" if _probe.has_signal("game_event") else "GameEvent"
		if _probe.has_signal(signal_name) and not _probe.is_connected(signal_name, _on_game_event):
			_probe.connect(signal_name, _on_game_event)
	return _probe


## Logs a game event. For the telemetry core events it adds the contract's fields the game did not
## send, counted from the game's own level_start and checkpoint events.
func _on_game_event(event_name: String, data: Dictionary) -> void:
	var payload := data.duplicate()
	if not payload.has("pos") and _pos != null:
		payload["pos"] = _pos
	match event_name:
		"level_start":
			var level := str(data.get("level", ""))
			_attempts[level] = int(_attempts.get(level, 0)) + 1
			payload.merge({"attempt": _attempts[level]})   # merge() keeps what the game sent
			_attempt = int(payload.attempt)
			_level_frame = _frame
			_level_usec = Time.get_ticks_usec()
			_level_deaths = 0
			_checkpoint = null
			_checkpoint_frame = _frame
		"checkpoint":
			_checkpoint = data.get("id")
			_checkpoint_frame = _frame
			payload.merge({"level_ms": _ms(_frame - _level_frame)})
		"death":
			_deaths += 1
			_level_deaths += 1
			payload.merge({"attempt": _attempt, "level_ms": _ms(_frame - _level_frame),
					"since_checkpoint_ms": _ms(_frame - _checkpoint_frame), "checkpoint": _checkpoint})
		"level_end":
			payload.merge({"attempt": _attempt, "level_ms": _ms(_frame - _level_frame),
					"real_ms": (Time.get_ticks_usec() - _level_usec) / 1000, "deaths": _level_deaths})
	_log(event_name, payload)


# --- Input ----------------------------------------------------------------------------------

func _hold(actions: PackedStringArray) -> void:
	actions.sort()
	if actions == _held:
		return
	for action in _held:
		if not action in actions:
			_send(action, false)
	for action in actions:
		if not action in _held:
			_send(action, true)
	_held = actions
	_log("playtest_input", {"actions": Array(actions)})


func _send(action: String, pressed: bool) -> void:
	if options.input == "event":            # also reaches _input() and _unhandled_input()
		var event := InputEventAction.new()
		event.action = action
		event.pressed = pressed
		Input.parse_input_event(event)
	elif pressed:
		Input.action_press(action)
	else:
		Input.action_release(action)


# --- Stuck and softlock ---------------------------------------------------------------------

func _watch_stuck() -> void:
	if _pos == null or _escape_from != null:
		return
	if _anchor == null or not _moving_held() or _anchor.distance_to(_pos) > float(options.stuck_radius):
		_anchor = _pos
		_anchor_frame = _frame
	elif _frame - _anchor_frame >= int(float(options.stuck_seconds) * Engine.physics_ticks_per_second):
		_log("playtest_stuck", {"pos": _pos, "actions": Array(_held), "seconds": options.stuck_seconds})
		_escape_from = _pos
		_escape_frame = _frame


func _moving_held() -> bool:
	for action in _held:
		if action in str(options.actions).split(","):
			return true
	return false


## Tries the eight directions for half a second each. Getting a whole cell away is "unstuck";
## none working is a softlock.
func _escape_actions() -> PackedStringArray:
	var elapsed := _frame - _escape_frame
	if _pos != null and _escape_from.distance_to(_pos) > maxf(float(options.cell), float(options.stuck_radius) * 2.0):
		_log("playtest_unstuck", {"pos": _pos, "seconds": snappedf(float(elapsed) / Engine.physics_ticks_per_second, 0.01)})
		_escape_from = null
		_anchor = _pos
		_anchor_frame = _frame
		return _policy.decide(_observe(), _frame, self)
	var attempt := elapsed / ESCAPE_HOLD
	if attempt >= 8:
		_log("playtest_softlock", {"pos": _pos, "seconds": snappedf(float(elapsed) / Engine.physics_ticks_per_second, 0.01)})
		_end("softlock")
		return PackedStringArray()
	return Policies.Policy.direction_actions(Vector2.RIGHT.rotated(TAU * attempt / 8.0), str(options.actions).split(","))


# --- Performance ----------------------------------------------------------------------------

func _measure_frame() -> void:
	var now := Time.get_ticks_usec()
	var ms := (now - _last_usec) / 1000.0
	_last_usec = now
	if _ended:
		return
	_frame_ms.append(ms)
	if ms >= float(options.hitch_ms):
		_log("hitch", {"ms": snappedf(ms, 0.01), "pos": _pos})


func _log_perf() -> void:
	var values: Array = []
	for ms in _frame_ms:
		values.append(snappedf(ms, 0.001))
	_frame_ms.clear()
	_log("playtest_frames", {
		"frame_ms": values,
		"mem_static": OS.get_static_memory_usage(),      # bytes; 0 in release exports
		"objects": int(Performance.get_monitor(Performance.OBJECT_COUNT)),
		"nodes": int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT)),
		"orphans": int(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)),
	})


# --- Log ------------------------------------------------------------------------------------

func _drain_errors() -> void:
	for error in _catcher.take():
		_errors += 1
		_log("error", error)


func _log(event_name: String, data: Dictionary) -> void:
	var line := {"v": VERSION, "event": event_name, "seq": _seq, "run": options.run, "frame": _frame,
			"game_ms": _ms(_frame), "data": _plain(data)}
	_file.store_line(JSON.stringify(line, "", false))
	_file.flush()                           # a crash keeps every line written so far
	_seq += 1


## reason: the probe's status (won, lost) or why the bot stopped (time_limit, route_end, softlock,
## unreachable, no_goal). result takes godot-telemetry's run results: win, lose, or abandon.
func _end(reason: String) -> void:
	if _ended:
		return
	var result := "win" if reason == "won" else "lose" if reason == "lost" else "abandon"
	_hold(PackedStringArray())
	_drain_errors()
	_log_perf()
	_log("run_end", {"result": result, "run_ms": _ms(_frame), "reason": reason, "frames": _frame, "pos": _pos,
			"cells": _visited.size(), "deaths": _deaths, "errors": _errors,
			"wall_ms": (Time.get_ticks_usec() - _start_usec) / 1000})
	_ended = true
	_file.close()
	OS.remove_logger(_catcher)
	print("PLAYTEST_END result=%s reason=%s frames=%d log=%s" % [result, reason, _frame,
			ProjectSettings.globalize_path(options.out)])
	quit(0)


## Game milliseconds in this many physics frames.
func _ms(frames: int) -> int:
	return int(frames * 1000.0 / Engine.physics_ticks_per_second)


func _cell_of(pos: Variant) -> String:
	var cell: Variant = (pos / float(options.cell)).floor()
	return ",".join(_plain(cell).map(func(v: float) -> String: return str(int(v))))


## Turns engine types into JSON-friendly values: vectors become [x, y] lists rounded to 0.01.
func _plain(value: Variant) -> Variant:
	match typeof(value):
		TYPE_VECTOR2, TYPE_VECTOR2I:
			return [snappedf(value.x, 0.01), snappedf(value.y, 0.01)]
		TYPE_VECTOR3, TYPE_VECTOR3I:
			return [snappedf(value.x, 0.01), snappedf(value.y, 0.01), snappedf(value.z, 0.01)]
		TYPE_FLOAT:
			return snappedf(value, 0.001)
		TYPE_STRING_NAME, TYPE_NODE_PATH:
			return str(value)
		TYPE_DICTIONARY:
			var out := {}
			for key in value:
				out[str(key)] = _plain(value[key])
			return out
		TYPE_ARRAY, TYPE_PACKED_STRING_ARRAY, TYPE_PACKED_FLOAT32_ARRAY, TYPE_PACKED_INT32_ARRAY:
			var items: Array = []
			for item in value:
				items.append(_plain(item))
			return items
		TYPE_OBJECT:
			return str(value)
	return value


func _parse_args(args: PackedStringArray) -> String:
	var i := 0
	while i < args.size():
		var key := args[i].trim_prefix("--").replace("-", "_")
		if not options.has(key) or i + 1 >= args.size():
			return "unknown or incomplete option '%s'" % args[i]
		var value := args[i + 1]
		if options[key] is float:
			if not value.is_valid_float():
				return "--%s needs a number" % key
			options[key] = value.to_float()
		elif options[key] is int:
			if not value.is_valid_int():
				return "--%s needs a whole number" % key
			options[key] = value.to_int()
		else:
			options[key] = value
		i += 2
	if options.scene.is_empty():
		options.scene = str(ProjectSettings.get_setting("application/run/main_scene", ""))
	if options.run.is_empty():
		options.run = "%s-%d" % [options.policy, options.seed]
	if options.out.is_empty():
		options.out = "user://playtest/%s.jsonl" % options.run
	if not options.input in ["action", "event"]:
		return "--input must be action or event"
	if options.scene.is_empty():
		return "no --scene and no main scene in project.godot"
	return ""
