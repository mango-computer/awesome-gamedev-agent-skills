# perf_probe.gd (Godot 4.4+): frame, GPU and stall log for testing on a phone.
# Add it as an autoload in the build you install, then read the log on the host:
#   adb logcat -s godot:I
# Every `interval` seconds it prints one PERF line. Any frame longer than `stall_ms` gets its own
# "PERF stall" line at once, with the pipelines compiled since the previous frame, so a freeze
# can be told apart: shader/pipeline compilation, loading, or script work.
# PerfProbe.measure("label", callable) times one step (scene load, mesh build) and prints it.
extends Node

@export var interval := 2.0
@export var stall_ms := 500.0

var _elapsed := 0.0
var _frames := 0
var _worst_ms := 0.0
var _last_usec := 0
var _compiles_at_last_frame := 0


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)
	print("PERF start renderer=%s gpu=\"%s\" device=\"%s\"" % [
		RenderingServer.get_current_rendering_method(),
		RenderingServer.get_video_adapter_name(),
		OS.get_model_name(),
	])
	_last_usec = Time.get_ticks_usec()
	_compiles_at_last_frame = _pipeline_compiles()


func _process(_delta: float) -> void:
	# Wall time between frames: `delta` is clamped and would hide a 20-second freeze.
	var now := Time.get_ticks_usec()
	var frame_ms := (now - _last_usec) / 1000.0
	_last_usec = now
	var compiles := _pipeline_compiles()
	if frame_ms > stall_ms:
		print("PERF stall %d ms in %s, pipelines compiled meanwhile: %d" % [
			frame_ms, _scene_name(), compiles - _compiles_at_last_frame])
	_compiles_at_last_frame = compiles
	_elapsed += frame_ms / 1000.0
	_frames += 1
	_worst_ms = maxf(_worst_ms, frame_ms)
	if _elapsed < interval:
		return
	var vp := get_viewport().get_viewport_rid()
	print("PERF %s fps=%.1f worst=%dms gpu=%.1fms cpu_render=%.1fms tris=%dk draws=%d vram=%dMB pipelines=%d scale3d=%.2f" % [
		_scene_name(),
		_frames / _elapsed,
		_worst_ms,
		RenderingServer.viewport_get_measured_render_time_gpu(vp),
		RenderingServer.viewport_get_measured_render_time_cpu(vp) + RenderingServer.get_frame_setup_time_cpu(),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME) / 1000,
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576,
		compiles,
		get_viewport().scaling_3d_scale,
	])
	_elapsed = 0.0
	_frames = 0
	_worst_ms = 0.0


## Runs `step`, prints how long it took and returns its result.
static func measure(label: String, step: Callable) -> Variant:
	var start := Time.get_ticks_usec()
	var result: Variant = step.call()
	print("PERF step %s: %d ms" % [label, (Time.get_ticks_usec() - start) / 1000])
	return result


func _pipeline_compiles() -> int:
	# Pipelines compiled so far (Godot 4.4+ monitors). Specializations compile in the background.
	var total := 0
	for monitor in [Performance.PIPELINE_COMPILATIONS_CANVAS, Performance.PIPELINE_COMPILATIONS_MESH,
			Performance.PIPELINE_COMPILATIONS_SURFACE, Performance.PIPELINE_COMPILATIONS_DRAW]:
		total += int(Performance.get_monitor(monitor))
	return total


func _scene_name() -> String:
	var scene := get_tree().current_scene
	return scene.scene_file_path.get_file().get_basename() if scene else "-"
