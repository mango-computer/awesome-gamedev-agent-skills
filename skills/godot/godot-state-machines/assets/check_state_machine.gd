# Headless check of the state machines in a Godot 4.8 scene, before anyone plays it. It finds
# every node that has an `initial_state` property and a `transition_to()` method, or the C#
# `InitialState` and `TransitionTo()` (the bundled StateMachine.gd or StateMachine.cs, or one
# with the same shape), and reports:
#   - an initial_state that is empty or not a direct child of its machine
#   - children that are not states (no enter()/physics_update()), which the machine ignores
#   - states that define _process/_physics_process/_input themselves, so they run while inactive
#   - an autostarting machine that never entered a state, and states that flip back and forth
# It then runs the scene for some physics frames and prints each machine's transition path.
#
# Run from the project folder (in a C# project, run `dotnet build` first):
#   godot --headless --path . --script /abs/path/to/check_state_machine.gd -- res://player.tscn
# Options after the scene:
#   --frames N   physics frames to run (default 120)
# Exit code 0 means no errors (warnings may remain), 1 means errors, 2 means bad arguments.
extends SceneTree

const ENGINE_CALLBACKS := ["_process", "_physics_process", "_input", "_unhandled_input",
		"_unhandled_key_input", "_shortcut_input", "_Process", "_PhysicsProcess", "_Input",
		"_UnhandledInput", "_UnhandledKeyInput", "_ShortcutInput"]
const FLICKER_PER_SECOND := 6.0  # more transitions per second than this on one machine is suspect

var _errors := 0
var _warnings := 0


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty() or args[0] in ["-h", "--help"]:
		print("usage: godot --headless --path . --script check_state_machine.gd -- res://scene.tscn [--frames N]")
		quit(0 if not args.is_empty() else 2)
		return
	var frames := 120
	var at := args.find("--frames")
	if at != -1:
		frames = args[at + 1].to_int() if at + 1 < args.size() else 0
		if frames <= 0:
			printerr("--frames needs a positive number")
			quit(2)
			return
	var packed := load(args[0]) as PackedScene
	if packed == null:
		_error("cannot load %s as a scene" % args[0])
		quit(1)
		return
	var scene := packed.instantiate()
	root.add_child(scene)
	var machines: Array[Node] = []
	for node in [scene] + scene.find_children("*", "", true, false):
		if ("initial_state" in node and node.has_method("transition_to")) \
				or ("InitialState" in node and node.has_method("TransitionTo")):
			machines.append(node)
	if machines.is_empty():
		_error("no state machine (a node with initial_state and transition_to()) in %s" % args[0])
	var paths := {}
	for machine in machines:
		var path: Array[String] = []
		paths[machine] = path
		for signal_name in ["state_changed", "StateChanged"]:
			if machine.has_signal(signal_name):
				machine.connect(signal_name, func(_from, to): path.append(str(to.name) if to else "<none>"))
		_check_structure(scene, machine)
	for i in frames:
		await physics_frame
	for machine in machines:
		_check_running(scene, machine, paths[machine], frames)
	print("Results: %d error(s), %d warning(s)" % [_errors, _warnings])
	quit(1 if _errors > 0 else 0)


func _check_structure(scene: Node, machine: Node) -> void:
	var label := str(scene.get_path_to(machine))
	var initial = _member(machine, "initial_state", "InitialState")
	if initial == null:
		_error("%s: initial_state is empty, so start() has nothing to enter" % label)
	elif initial.get_parent() != machine:
		_error("%s: initial_state %s is not a direct child of the machine" % [label, initial.name])
	for child in machine.get_children():
		if not ((child.has_method("enter") and child.has_method("physics_update"))
				or (child.has_method("Enter") and child.has_method("PhysicsUpdate"))):
			_warning("%s/%s is not a state (no enter()/physics_update()); the machine ignores it" % [label, child.name])
			continue
		var script := child.get_script() as Script
		if script != null:
			for method in script.get_script_method_list():
				if method.name in ENGINE_CALLBACKS:
					_warning("%s/%s defines %s(), which keeps running while the state is inactive; use physics_update(), update() or handle_input()" % [label, child.name, method.name])


func _check_running(scene: Node, machine: Node, path: Array[String], frames: int) -> void:
	var label := str(scene.get_path_to(machine))
	var autostart = _member(machine, "autostart", "Autostart")
	if _member(machine, "current", "Current") == null and autostart != false:
		_error("%s: never entered a state; start() did not run or initial_state is wrong" % label)
	var seconds := frames / float(Engine.physics_ticks_per_second)
	if path.size() > 1 and path.size() / seconds > FLICKER_PER_SECOND:
		_warning("%s: %d transitions in %.1f s; check for states that undo each other (add hysteresis or a minimum time in state)" % [label, path.size(), seconds])
	print("%s: %s" % [label, " -> ".join(path) if not path.is_empty() else "(no transitions)"])


# GDScript members are snake_case and C# members PascalCase; read whichever the node has.
func _member(node: Object, snake: String, pascal: String) -> Variant:
	return node.get(snake) if snake in node else node.get(pascal)


func _error(message: String) -> void:
	_errors += 1
	printerr("ERROR: " + message)


func _warning(message: String) -> void:
	_warnings += 1
	print("WARNING: " + message)
