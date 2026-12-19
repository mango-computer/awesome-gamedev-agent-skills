## Logs idle stretches (Godot 4.8): experience_idle_start after idle_after_s without player
## input, experience_idle_end on the next input. Copy to the project (for example
## res://px/idle_watch.gd), add it to the gameplay scene and connect `observed` to the event
## logger. It stops with the tree, so a pause menu is not idle time; set `suspended` during
## cutscenes and loading, when no input is expected.
class_name IdleWatch
extends Node

## An event for the logger (Px.record or Telemetry.track): experience_idle_start (with after_s)
## or experience_idle_end.
signal observed(event: String, fields: Dictionary)

## Puzzle and strategy players think without touching anything: raise it there.
@export var idle_after_s := 30.0
## Stick motion inside this is drift, not input. Worn sticks send small motion forever.
@export_range(0.0, 1.0) var stick_deadzone := 0.2

var idle := false
var suspended := false:
	set(value):
		suspended = value
		_quiet_s = 0.0

var _quiet_s := 0.0
var _tilted := {}                    # sticks held past the deadzone: holding is playing


func _input(event: InputEvent) -> void:
	if event is InputEventJoypadMotion:
		var stick := "%d:%d" % [event.device, event.axis]
		if absf(event.axis_value) < stick_deadzone:
			_tilted.erase(stick)
			return
		_tilted[stick] = true
	_activity()


func _process(delta: float) -> void:
	# A held key or button sends no new events, so ask whether anything is still down.
	if Input.is_anything_pressed() or not _tilted.is_empty():
		_activity()
		return
	if suspended or idle:
		return
	_quiet_s += delta                # game time: it stops while the tree is paused
	if _quiet_s >= idle_after_s:
		idle = true
		observed.emit("experience_idle_start", {"after_s": idle_after_s})


func _activity() -> void:
	_quiet_s = 0.0
	if idle:
		idle = false
		observed.emit("experience_idle_end", {})
