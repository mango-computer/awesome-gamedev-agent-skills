# GDScript test runner for Godot 4.8 that finds tests on its own, so each iteration only adds a
# file. Copy it to res://tests/test_runner.gd and run:
#   godot --headless --path . --script res://tests/test_runner.gd
#   godot --headless --path . --script res://tests/test_runner.gd -- --filter door --timeout 5
#
# It runs every method named test_* in every res://tests/**/test_*.gd script (except itself).
# A test takes one argument, the context `t`, which mirrors godot-csharp-headless-testing's C#
# TestContext: t.check(), t.equal(), await t.process_frames(), await t.physics_frames(),
# await t.seconds(), t.load(), t.tree and t.scratch (a fresh node, freed after the test).
#
# A test fails on a failed check, on any engine or script error logged while it runs (unless
# t.expect_error() names it), and when it does not finish within --timeout seconds (default 10).
# Prints PASS/FAIL per test and "Results: N passed, M failed"; exits 1 when anything failed or
# when no test matched, so a typo in --filter cannot pass.
extends SceneTree

const RUNNER_PATH := "res://tests/test_runner.gd"


class TestContext:
	var tree: SceneTree
	var scratch: Node
	var failures: Array[String] = []
	var finished := false
	var _expected_errors: Array[String] = []

	func check(condition: bool, label: String) -> void:
		if not condition:
			failures.append(label)

	func equal(expected: Variant, actual: Variant, label: String) -> void:
		if typeof(expected) != typeof(actual) or expected != actual:
			failures.append("%s: expected %s, got %s" % [label, var_to_str(expected), var_to_str(actual)])

	## The next logged error containing this text is expected and does not fail the test.
	func expect_error(text: String) -> void:
		_expected_errors.append(text)

	func process_frames(count: int) -> void:
		for i in count:
			await tree.process_frame

	func physics_frames(count: int) -> void:
		for i in count:
			await tree.physics_frame

	func seconds(duration: float) -> void:
		await tree.create_timer(duration, true, false, true).timeout

	func load(path: String) -> Resource:
		return ResourceLoader.load(path)

	func take_unexpected(errors: Array[String]) -> Array[String]:
		var unexpected: Array[String] = []
		for message in errors:
			var index := _expected_errors.find_custom(func(text: String) -> bool: return message.contains(text))
			if index == -1:
				unexpected.append(message)
			else:
				_expected_errors.remove_at(index)
		return unexpected


## Collects engine and script errors while a test runs. Godot may call it from other threads.
class ErrorCatcher extends Logger:
	var _mutex := Mutex.new()
	var _errors: Array[String] = []

	func _log_error(_function: String, file: String, line: int, code: String, rationale: String,
			_editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		if error_type == ERROR_TYPE_WARNING:
			return
		_mutex.lock()
		_errors.append("%s (%s:%d)" % [rationale if not rationale.is_empty() else code, file, line])
		_mutex.unlock()

	func _log_message(_message: String, _error: bool) -> void:
		pass

	func take() -> Array[String]:
		_mutex.lock()
		var errors := _errors.duplicate()
		_errors.clear()
		_mutex.unlock()
		return errors


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var filter := ""
	var timeout := 10.0
	var args := OS.get_cmdline_user_args()
	for i in args.size():
		if args[i] == "--filter" and i + 1 < args.size():
			filter = args[i + 1]
		elif args[i] == "--timeout" and i + 1 < args.size():
			timeout = args[i + 1].to_float()
	var catcher := ErrorCatcher.new()
	OS.add_logger(catcher)
	var passed := 0
	var failed := 0
	for path in _test_files("res://tests"):
		var script := load(path) as GDScript
		if script == null or not script.can_instantiate():
			failed += 1
			printerr("FAIL %s: does not compile or cannot be instantiated" % path)
			continue
		for method in script.get_script_method_list():
			var test_name := "%s::%s" % [path.get_file().get_basename(), method.name]
			if not method.name.begins_with("test_") or (not filter.is_empty() and not test_name.containsn(filter)):
				continue
			var reasons := await _run_one(script, method.name, timeout, catcher)
			if reasons.is_empty():
				passed += 1
				print("PASS %s" % test_name)
			else:
				failed += 1
				printerr("FAIL %s: %s" % [test_name, "; ".join(reasons)])
	OS.remove_logger(catcher)
	if passed + failed == 0:
		printerr("FAIL runner: no test_* methods in res://tests/test_*.gd matched '%s'" % filter)
		failed = 1
	print("Results: %d passed, %d failed" % [passed, failed])
	quit(1 if failed > 0 else 0)


func _run_one(script: GDScript, method: String, timeout: float, catcher: ErrorCatcher) -> Array[String]:
	catcher.take()                                  # errors from before this test are not its own
	var context := TestContext.new()
	context.tree = self
	context.scratch = Node.new()
	context.scratch.name = "TestScratch"
	root.add_child(context.scratch)
	var instance: Object = script.new()
	_call_test(instance, method, context)
	var deadline := Time.get_ticks_msec() + int(timeout * 1000.0)
	var errors: Array[String] = []
	var frames_since_error := 0
	while not context.finished and Time.get_ticks_msec() < deadline:
		errors.append_array(catcher.take())
		if not errors.is_empty():
			frames_since_error += 1
			if frames_since_error > 2:
				break                               # a script error aborted the coroutine
		await process_frame
	errors.append_array(catcher.take())
	var reasons: Array[String] = context.failures.duplicate()
	for message in context.take_unexpected(errors):
		reasons.append("error: " + message)
	if not context.finished and reasons.is_empty():
		reasons.append("timed out after %s s" % timeout)
	elif not context.finished:
		reasons.append("did not finish")
	context.scratch.queue_free()
	if instance is Node:
		instance.free()
	await process_frame
	return reasons


func _call_test(instance: Object, method: String, context: TestContext) -> void:
	await instance.call(method, context)
	context.finished = true


func _test_files(folder: String) -> Array[String]:
	var found: Array[String] = []
	for file in DirAccess.get_files_at(folder):
		var path := folder.path_join(file)
		if file.begins_with("test_") and file.ends_with(".gd") and path != RUNNER_PATH:
			found.append(path)
	for sub in DirAccess.get_directories_at(folder):
		found.append_array(_test_files(folder.path_join(sub)))
	found.sort()
	return found
