# telemetry.gd (Godot 4.5+): local-first gameplay telemetry written as versioned JSON Lines.
# Register it as an autoload named "Telemetry" (Project Settings > Globals > Autoload). Do not
# give it a class_name: the autoload name already makes it global.
#
# Each session (one launch) writes user://telemetry/<UTC start>_<session>.jsonl, one JSON object
# per line. The line format is the godot-telemetry skill's references/event-schema.md (schema 1).
# Nothing is recorded until the player consents (telemetry/require_consent), and a sampled-out
# session records nothing at all. Settings are read from project settings named telemetry/<var>,
# for example telemetry/sample_rate=0.25. `-- --telemetry-dir=/abs/path` on the command line
# writes to another folder (automated playtests).
extends Node

const SCHEMA_VERSION := 1
const WRITER := "telemetry.gd/1"
enum Detail { CORE, STANDARD, VERBOSE }
# Upper edges of the frame-time histogram, in ms: refresh intervals of 120, 90, 60, 50, 40, 30,
# 20 and 15 Hz plus 0.1 ms of tolerance, then 100 ms, 250 ms and 1 s. The last bucket is slower.
const FT_EDGES: Array[float] = [8.4, 11.2, 16.8, 20.0, 25.0, 33.4, 50.0, 66.8, 100.0, 250.0, 1000.0]
# Written to disk at once, so a crash or a killed app loses as little as possible.
const URGENT := ["session_start", "session_end", "level_end", "run_end", "app_background", "error"]
const SETTINGS := ["enabled", "require_consent", "sample_rate", "detail", "directory",
	"flush_interval_s", "flush_events", "max_session_bytes", "keep_files", "perf_window_s",
	"hitch_ms", "hesitation_s", "max_error_events"]

var enabled := true
var require_consent := true
var sample_rate := 1.0              # share of sessions recorded, decided once per session
var detail := Detail.STANDARD       # events above this detail level are not recorded
var directory := "user://telemetry"
var flush_interval_s := 5.0
var flush_events := 50
var max_session_bytes := 4 * 1024 * 1024
var keep_files := 30                # newest session files kept; older ones are deleted
var perf_window_s := 10.0           # one perf event per window; 0 turns the sampler off
var hitch_ms := 50.0                # a frame at least this long is a hitch (3 frames at 60 Hz)
var hesitation_s := 5.0             # nothing pressed, held or moved this long during play; 0 = off
var max_error_events := 50
var expect_input := true            # set false in cutscenes so silence is not hesitation

var session_id := ""
var run_id := ""
var level_id := ""
var file_path := ""

var _consent := "unknown"
var _recording := false
var _build := ""
var _seq := 0
var _buffer := PackedStringArray()
var _bytes := 0
var _dropped := 0
var _start_usec := 0
var _game_ms := 0.0
var _since_flush := 0.0
var _end_reason := "quit"
var _run_start_ms := 0.0
var _attempts := {}
var _level_start_ms := 0.0
var _level_start_usec := 0
var _level_deaths := 0
var _checkpoint_id := ""
var _checkpoint_ms := 0.0
var _last_input_usec := 0
var _held_axes := {}                # Vector2i(device, axis) of sticks pushed past 0.5
var _idle_since_ms := -1.0
var _background_usec := 0
var _last_frame_usec := 0
var _compiles := 0
var _frames := FrameStats.new()
var _window_hitch_events := 0
var _tap := ErrorTap.new()
var _error_total := 0
var _error_events := 0
var _error_seen := {}


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	# get_setting() ignores feature-tag overrides such as require_consent.editor=false, and
	# get_setting_with_override() warns about keys that do not exist: read only the keys present.
	var present := {}
	for property in ProjectSettings.get_property_list():
		if str(property.name).begins_with("telemetry/"):
			present[str(property.name).get_slice(".", 0)] = true
	for key in SETTINGS:
		if present.has("telemetry/" + key):
			set(key, ProjectSettings.get_setting_with_override("telemetry/" + key))
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--telemetry-dir="):
			directory = arg.trim_prefix("--telemetry-dir=")
	_build = str(ProjectSettings.get_setting("application/config/version", ""))
	if _build.is_empty():
		_build = "dev"
	var config := ConfigFile.new()
	if config.load(directory.path_join("consent.cfg")) == OK:
		_consent = str(config.get_value("telemetry", "consent", "unknown"))
	OS.add_logger(_tap)
	start_session()


func _exit_tree() -> void:
	end_session(_end_reason)
	OS.remove_logger(_tap)


func _notification(what: int) -> void:
	match what:
		NOTIFICATION_WM_CLOSE_REQUEST:
			_end_reason = "window_closed"   # the game may still cancel; the session ends on exit
			flush()
		NOTIFICATION_APPLICATION_FOCUS_OUT:
			flush()
		NOTIFICATION_APPLICATION_PAUSED:
			# Mobile: the OS may kill a suspended app without another callback.
			_background_usec = Time.get_ticks_usec()
			track("app_background", {}, Detail.CORE)
		NOTIFICATION_APPLICATION_RESUMED:
			if _background_usec > 0:
				track("app_foreground", {"background_ms": (Time.get_ticks_usec() - _background_usec) / 1000}, Detail.CORE)
			_background_usec = 0
			_last_frame_usec = 0            # the time away is not a frame
		NOTIFICATION_CRASH:
			end_session("crash")


func _process(delta: float) -> void:
	if not _recording:
		return
	var now := Time.get_ticks_usec()
	if get_tree().paused:
		_last_input_usec = now          # time in a pause menu is not hesitation
	else:
		_game_ms += delta * 1000.0      # delta already follows Engine.time_scale
		if Input.is_anything_pressed() or not _held_axes.is_empty():
			_last_input_usec = now      # holding a key, button or stick is play, not hesitation
	_drain_errors()
	_sample_frame(now)
	_watch_hesitation(now)
	_since_flush += delta
	if _since_flush >= flush_interval_s:
		flush()


func _input(event: InputEvent) -> void:
	var active := true
	if event is InputEventJoypadMotion:
		active = absf(event.axis_value) > 0.5
		if active:
			_held_axes[Vector2i(event.device, event.axis)] = true
		else:
			_held_axes.erase(Vector2i(event.device, event.axis))
	elif not (event is InputEventMouseMotion or event is InputEventScreenDrag):
		active = event.is_pressed() and not event.is_echo()
	if active:
		_close_hesitation()
		_last_input_usec = Time.get_ticks_usec()


# --- Consent ---------------------------------------------------------------------------------

func consent_state() -> String:
	return _consent                     # "unknown", "granted" or "denied"


func set_consent(granted: bool) -> void:
	_consent = "granted" if granted else "denied"
	DirAccess.make_dir_recursive_absolute(directory)
	var config := ConfigFile.new()
	config.set_value("telemetry", "consent", _consent)
	config.save(directory.path_join("consent.cfg"))
	if granted:
		start_session()
	else:
		_recording = false              # opting out stops at once and erases what was kept
		_buffer.clear()
		delete_data()


func delete_data() -> void:
	for file in DirAccess.get_files_at(directory):
		if file.ends_with(".jsonl"):
			DirAccess.remove_absolute(directory.path_join(file))


# --- Session ---------------------------------------------------------------------------------

func is_recording() -> bool:
	return _recording


func start_session() -> void:
	# A refusal always wins, even where consent is not required (editor runs).
	if _recording or not enabled or _consent == "denied" or (require_consent and _consent != "granted"):
		return
	session_id = Crypto.new().generate_random_bytes(16).hex_encode()
	if sample_rate < 1.0 and session_id.left(8).hex_to_int() / 4294967296.0 >= sample_rate:
		return                          # the same id always gives the same decision
	DirAccess.make_dir_recursive_absolute(directory)
	_prune_files()
	var stamp := Time.get_datetime_string_from_system(true).replace("-", "").replace(":", "")
	file_path = directory.path_join("%sZ_%s.jsonl" % [stamp, session_id.left(8)])
	_seq = 0
	_bytes = 0
	_dropped = 0
	_buffer.clear()
	_start_usec = Time.get_ticks_usec()
	_game_ms = 0.0
	_since_flush = 0.0
	_end_reason = "quit"
	_attempts.clear()
	run_id = ""
	level_id = ""
	_frames = FrameStats.new()
	_frames.hitch_ms = hitch_ms
	_last_frame_usec = 0
	_compiles = _pipeline_compiles()
	_last_input_usec = _start_usec
	_idle_since_ms = -1.0
	_tap.take()                         # errors from before the session are not counted
	_error_total = 0
	_error_events = 0
	_error_seen.clear()
	_recording = true
	track("session_start", {
		"writer": WRITER,
		"platform": OS.get_name(),
		"engine": Engine.get_version_info().string,
		"debug": OS.is_debug_build(),
		"locale": OS.get_locale_language(),
		"sample_rate": sample_rate,
		"detail": detail,
	}, Detail.CORE)
	if OS.is_debug_build() or directory != "user://telemetry":
		print("TELEMETRY session=%s file=%s" % [session_id, ProjectSettings.globalize_path(file_path)])


func end_session(reason := "quit") -> void:
	if not _recording:
		return
	_drain_errors()
	_close_hesitation()
	_emit_perf_window()
	track("session_end", {"reason": reason, "events": _seq + 1, "dropped": _dropped, "errors": _error_total}, Detail.CORE)
	_recording = false


# --- Gameplay events ---------------------------------------------------------------------------

func track(event_name: String, data := {}, event_detail := Detail.STANDARD) -> bool:
	if not _recording or event_detail > detail:
		return false
	# Standard and verbose events stop at three quarters of the cap: the last quarter is kept for
	# core events (errors, deaths, the ends of levels and of the session), so noise never hides them.
	var cap := max_session_bytes if event_detail == Detail.CORE else max_session_bytes - max_session_bytes / 4
	if _bytes >= cap and event_name != "session_end":
		_dropped += 1
		return false
	var line := JSON.stringify({
		"v": SCHEMA_VERSION,
		"event": event_name,
		"seq": _seq,
		"session": session_id,
		"run": run_id if not run_id.is_empty() else null,
		"build": _build,
		"ts": Time.get_datetime_string_from_system(true) + "Z",
		"t_ms": (Time.get_ticks_usec() - _start_usec) / 1000,
		"game_ms": int(_game_ms),
		"level": level_id if not level_id.is_empty() else null,
		"data": _jsonable(data),
	}, "", false)
	_seq += 1
	_buffer.append(line)
	_bytes += line.to_utf8_buffer().size() + 1
	if event_name in URGENT or _buffer.size() >= flush_events:
		flush()
	return true


func start_run(data := {}) -> void:
	run_id = Crypto.new().generate_random_bytes(16).hex_encode()
	_run_start_ms = _game_ms
	track("run_start", data, Detail.CORE)


func end_run(result: String, data := {}) -> void:
	var payload := {"result": result, "run_ms": int(_game_ms - _run_start_ms)}
	payload.merge(data)                 # the game's extra fields never replace the core ones
	track("run_end", payload, Detail.CORE)
	run_id = ""


func start_level(id: String, data := {}) -> void:
	if not level_id.is_empty():
		end_level("restart" if id == level_id else "quit")
	_emit_perf_window()                 # perf windows never mix two levels
	level_id = id
	_attempts[id] = int(_attempts.get(id, 0)) + 1
	_level_start_ms = _game_ms
	_level_start_usec = Time.get_ticks_usec()
	_level_deaths = 0
	_checkpoint_id = ""
	_checkpoint_ms = _game_ms
	_last_input_usec = Time.get_ticks_usec()
	var payload := {"attempt": _attempts[id]}
	payload.merge(data)
	track("level_start", payload, Detail.CORE)


# result: "complete", "fail" (the attempt is over), "quit" (left unfinished) or "restart".
func end_level(result: String, data := {}) -> void:
	if level_id.is_empty():
		return
	_close_hesitation()
	_emit_perf_window()
	var payload := {
		"result": result,
		"attempt": _attempts.get(level_id, 1),
		"level_ms": int(_game_ms - _level_start_ms),
		"real_ms": (Time.get_ticks_usec() - _level_start_usec) / 1000,
		"deaths": _level_deaths,
	}
	payload.merge(data)
	track("level_end", payload, Detail.CORE)
	level_id = ""


func checkpoint(id: String, data := {}) -> void:
	_checkpoint_id = id
	_checkpoint_ms = _game_ms
	var payload := {"id": id, "level_ms": int(_game_ms - _level_start_ms)}
	payload.merge(data)
	track("checkpoint", payload, Detail.CORE)


# cause: a stable id such as "enemy:slime", "fall" or "spikes". pos: Vector2 or Vector3.
func death(cause: String, pos: Variant = null, data := {}) -> void:
	_level_deaths += 1
	var payload := {
		"cause": cause,
		"attempt": _attempts.get(level_id, 0),
		"level_ms": int(_game_ms - _level_start_ms),
		"since_checkpoint_ms": int(_game_ms - _checkpoint_ms),
		"checkpoint": _checkpoint_id if not _checkpoint_id.is_empty() else null,
	}
	if pos is Vector2 or pos is Vector3 or pos is Vector2i or pos is Vector3i:
		var axes: Array = [pos.x, pos.y] if (pos is Vector2 or pos is Vector2i) else [pos.x, pos.y, pos.z]
		payload["pos"] = axes.map(func(value) -> float: return snappedf(value, 0.1))
	payload.merge(data)
	track("death", payload, Detail.CORE)


func progress(step: String, data := {}) -> void:
	var payload := {"step": step}
	payload.merge(data)
	track("progress", payload, Detail.CORE)


# delta > 0 is a source (reward, pickup), delta < 0 a sink (shop, upgrade, death penalty).
func economy(currency: String, delta: float, balance: float, reason: String) -> void:
	track("economy", {"currency": currency, "delta": delta, "balance": balance, "reason": reason})


func setting(key: String, value: Variant) -> void:
	track("setting", {"key": key, "value": value})


func flush() -> void:
	_since_flush = 0.0
	if _buffer.is_empty() or file_path.is_empty():
		return
	# Open, append and close each time: on the Web, user:// reaches IndexedDB only when a file
	# written to is closed, and a closed file survives a crash.
	var file := FileAccess.open(file_path, FileAccess.READ_WRITE if FileAccess.file_exists(file_path) else FileAccess.WRITE)
	if file == null:
		_recording = false              # unwritable folder: stop instead of failing every frame
		_buffer.clear()
		return
	file.seek_end()
	file.store_string("\n".join(_buffer) + "\n")
	file.close()
	_buffer.clear()


# --- Internals -------------------------------------------------------------------------------

func _prune_files() -> void:
	var files: Array = Array(DirAccess.get_files_at(directory)).filter(
		func(name: String) -> bool: return name.ends_with(".jsonl"))
	files.sort()                        # names start with the UTC start time
	while files.size() >= maxi(keep_files, 1):
		DirAccess.remove_absolute(directory.path_join(files.pop_front()))


func _sample_frame(now: int) -> void:
	if perf_window_s <= 0.0:
		return
	var compiles := _pipeline_compiles()
	if _last_frame_usec > 0:
		# Wall time between frames, measured here because delta can be clamped or scaled.
		var ms := (now - _last_frame_usec) / 1000.0
		if _frames.add(ms) and _window_hitch_events < 5:
			_window_hitch_events += 1
			track("hitch", {"ms": snappedf(ms, 0.1), "compiles": compiles - _compiles})
		if _frames.total_ms >= perf_window_s * 1000.0:
			_emit_perf_window()
	_compiles = compiles
	_last_frame_usec = now


func _emit_perf_window() -> void:
	_window_hitch_events = 0
	if _frames.count() == 0:
		return
	var data := _frames.take()
	# MEMORY_STATIC is 0 in release exports; video memory and draw calls are not.
	data["mem_mb"] = snappedf(Performance.get_monitor(Performance.MEMORY_STATIC) / 1048576.0, 0.1)
	data["vram_mb"] = snappedf(Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0, 0.1)
	data["draw_calls"] = int(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))
	data["nodes"] = int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT))
	track("perf", data)


func _pipeline_compiles() -> int:
	var total := 0.0
	for monitor in [Performance.PIPELINE_COMPILATIONS_CANVAS, Performance.PIPELINE_COMPILATIONS_MESH,
			Performance.PIPELINE_COMPILATIONS_SURFACE, Performance.PIPELINE_COMPILATIONS_DRAW,
			Performance.PIPELINE_COMPILATIONS_SPECIALIZATION]:
		total += Performance.get_monitor(monitor)
	return int(total)


func _watch_hesitation(now: int) -> void:
	if hesitation_s <= 0.0 or level_id.is_empty() or not expect_input or get_tree().paused:
		_last_input_usec = now if _idle_since_ms < 0.0 else _last_input_usec
		return
	if _idle_since_ms < 0.0 and now - _last_input_usec >= int(hesitation_s * 1000000.0):
		_idle_since_ms = _game_ms - _level_start_ms - hesitation_s * 1000.0


func _close_hesitation() -> void:
	if _idle_since_ms < 0.0:
		return
	var idle_ms := (Time.get_ticks_usec() - _last_input_usec) / 1000
	track("hesitation", {"idle_ms": idle_ms, "level_ms": int(maxf(_idle_since_ms, 0.0)),
		"checkpoint": _checkpoint_id if not _checkpoint_id.is_empty() else null})
	_idle_since_ms = -1.0


func _drain_errors() -> void:
	for error in _tap.take():
		_error_total += 1
		var key := "%s|%s" % [error["source"], error["message"]]
		_error_seen[key] = int(_error_seen.get(key, 0)) + 1
		if _error_seen[key] > 3 or _error_events >= max_error_events:
			continue                    # repeats are counted in session_end, not logged
		_error_events += 1
		track("error", {"kind": error["kind"], "message": _scrub(error["message"]),
			"source": _scrub(error["source"]), "function": error["function"]}, Detail.CORE)


# Absolute paths in engine messages contain the player's account name.
static func _scrub(text: String) -> String:
	text = text.replace(OS.get_user_data_dir(), "user:/")
	for variable in ["HOME", "USERPROFILE"]:
		var home := OS.get_environment(variable)
		if home.length() > 1:
			text = text.replace(home, "~")
	text = " ".join(text.split("\n", false)).strip_edges()
	return text.left(200)


# JSON.stringify turns a Vector2 into the string "(1, 2)" and NAN into null; INF is invalid.
static func _jsonable(value: Variant) -> Variant:
	match typeof(value):
		TYPE_FLOAT:
			return value if is_finite(value) else null
		TYPE_VECTOR2, TYPE_VECTOR2I:
			return [_jsonable(value.x), _jsonable(value.y)]
		TYPE_VECTOR3, TYPE_VECTOR3I:
			return [_jsonable(value.x), _jsonable(value.y), _jsonable(value.z)]
		TYPE_DICTIONARY:
			var out := {}
			for key in value:
				out[str(key)] = _jsonable(value[key])
			return out
		TYPE_NIL, TYPE_BOOL, TYPE_INT, TYPE_STRING:
			return value
	if typeof(value) == TYPE_ARRAY or typeof(value) >= TYPE_PACKED_BYTE_ARRAY:
		var items := []
		for item in value:
			items.append(_jsonable(item))
		return items
	return str(value)


# Frame times of one perf window: exact percentiles for the window, plus a histogram on fixed
# edges (FT_EDGES) so an analyzer can merge windows and sessions without averaging percentiles.
class FrameStats:
	var hitch_ms := 50.0
	var total_ms := 0.0
	var _times := PackedFloat32Array()
	var _hist := PackedInt32Array()
	var _hitches := 0

	func _init() -> void:
		_hist.resize(FT_EDGES.size() + 1)

	func count() -> int:
		return _times.size()

	# Returns true when the frame is a hitch.
	func add(ms: float) -> bool:
		_times.append(ms)
		total_ms += ms
		var bucket := FT_EDGES.size()
		for i in FT_EDGES.size():
			if ms <= FT_EDGES[i]:
				bucket = i
				break
		_hist[bucket] += 1
		if ms >= hitch_ms:
			_hitches += 1
			return true
		return false

	func take() -> Dictionary:
		var sorted := _times.duplicate()
		sorted.sort()
		var result := {
			"window_ms": int(total_ms),
			"frames": sorted.size(),
			"fps": snappedf(sorted.size() * 1000.0 / maxf(total_ms, 0.001), 0.1),
			"ft_p50": snappedf(percentile(sorted, 50.0), 0.01),
			"ft_p95": snappedf(percentile(sorted, 95.0), 0.01),
			"ft_p99": snappedf(percentile(sorted, 99.0), 0.01),
			"ft_max": snappedf(sorted[sorted.size() - 1], 0.01),
			"ft_worst1": snappedf(worst_mean(sorted, 1.0), 0.01),
			"hitches": _hitches,
			"hist": Array(_hist),
		}
		_times.clear()
		_hist.fill(0)
		_hitches = 0
		total_ms = 0.0
		return result

	# Mean of the slowest p percent of frames (at least one): the frame-time form of "1% low" FPS.
	static func worst_mean(sorted: PackedFloat32Array, p: float) -> float:
		if sorted.is_empty():
			return 0.0
		var n := maxi(1, ceili(p / 100.0 * sorted.size()))
		var total := 0.0
		for i in range(sorted.size() - n, sorted.size()):
			total += sorted[i]
		return total / n

	# Nearest-rank percentile of an ascending array.
	static func percentile(sorted: PackedFloat32Array, p: float) -> float:
		if sorted.is_empty():
			return 0.0
		var rank := ceili(p / 100.0 * sorted.size())
		return sorted[clampi(rank - 1, 0, sorted.size() - 1)]


# Receives engine and script errors (OS.add_logger, Godot 4.5+). The engine may call it from any
# thread, so it only queues; Telemetry drains the queue on the main thread. Never print or
# push_error from here: the logger would receive its own output.
class ErrorTap extends Logger:
	const KINDS := {ERROR_TYPE_ERROR: "error", ERROR_TYPE_SCRIPT: "script", ERROR_TYPE_SHADER: "shader"}
	var _mutex := Mutex.new()
	var _queue: Array[Dictionary] = []

	func _log_error(function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, script_backtraces: Array[ScriptBacktrace]) -> void:
		if not KINDS.has(error_type):
			return                      # warnings are too noisy for telemetry
		var source := "%s:%d" % [file, line]
		# The innermost project frame, when there is one. Release exports have empty backtraces
		# unless always_track_call_stacks is on. Only res:// paths: a C# frame can carry the
		# absolute source path of the machine that built the game.
		for trace in script_backtraces:
			if trace.get_frame_count() > 0 and trace.get_frame_file(0).begins_with("res://"):
				source = "%s:%d" % [trace.get_frame_file(0), trace.get_frame_line(0)]
				break
		var message := code if rationale.is_empty() else "%s %s" % [rationale, code]
		_mutex.lock()
		if _queue.size() < 1000:
			_queue.append({"kind": KINDS[error_type], "message": message, "source": source, "function": function})
		_mutex.unlock()

	func take() -> Array[Dictionary]:
		_mutex.lock()
		var taken := _queue.duplicate()
		_queue.clear()
		_mutex.unlock()
		return taken
