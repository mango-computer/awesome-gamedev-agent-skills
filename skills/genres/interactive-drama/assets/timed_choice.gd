# timed_choice.gd for Godot 4.8 (copy to your project): the countdown of a timed choice. When time runs out it picks the default.
class_name TimedChoice
extends Node

signal resolved(choice_id: String, timed_out: bool)

## Accessibility: 2.0 doubles every timer, 0.0 turns timers off (the menu waits).
@export_range(0.0, 4.0, 0.25) var timer_scale := 1.0

var time_left := 0.0
var duration := 0.0
var _default_id := ""
var _open := false


## seconds <= 0 opens an untimed choice.
func open(seconds: float, default_id: String) -> void:
	duration = seconds * timer_scale
	time_left = duration
	_default_id = default_id
	_open = true


## The player picked a choice. Ignored once the choice is closed (a click after the timeout).
func pick(choice_id: String) -> void:
	if _open:
		_open = false
		resolved.emit(choice_id, false)


func _process(delta: float) -> void:
	tick(delta)


## Driven by _process, so a paused tree pauses the countdown too.
func tick(delta: float) -> void:
	if not _open or duration <= 0.0:
		return
	time_left = maxf(time_left - delta, 0.0)
	if time_left == 0.0:
		_open = false
		resolved.emit(_default_id, true)
