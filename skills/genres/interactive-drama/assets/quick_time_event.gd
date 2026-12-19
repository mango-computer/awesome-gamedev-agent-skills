# quick_time_event.gd for Godot 4.8 (copy to your project): press (or mash) an action before the window closes. Both results
# are outcomes: the beat graph sends "fail" somewhere, it never ends the game.
class_name QuickTimeEvent
extends Node

signal resolved(success: bool)

## Accessibility: QTEs succeed on their own.
@export var auto_succeed := false
## Accessibility: 2.0 doubles every window.
@export_range(0.5, 4.0, 0.25) var window_scale := 1.0

var action: StringName = &"ui_accept"
var presses_needed := 1
var presses := 0
var time_left := 0.0
var _open := false


func open(action_name: StringName, window: float, needed := 1) -> void:
	action = action_name
	presses_needed = needed
	presses = 0
	time_left = window * window_scale
	_open = true
	if auto_succeed:
		_finish.call_deferred(true)     # after the caller has connected and drawn the prompt


func _process(delta: float) -> void:
	tick(delta)


func tick(delta: float) -> void:
	if not _open:
		return
	time_left = maxf(time_left - delta, 0.0)
	if time_left == 0.0:
		_finish(false)


func _unhandled_input(event: InputEvent) -> void:
	if _open and event.is_action_pressed(action):      # echoes off: holding a key is one press
		get_viewport().set_input_as_handled()
		presses += 1
		if presses >= presses_needed:
			_finish(true)


func _finish(success: bool) -> void:
	if _open:
		_open = false
		resolved.emit(success)
