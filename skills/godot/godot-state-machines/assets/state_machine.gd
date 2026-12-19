## Runs one child State at a time and forwards the engine callbacks to it (Godot 4.8).
## Copy next to state.gd, add it under the node it controls, and add State nodes under it.
class_name StateMachine
extends Node

signal state_changed(from: State, to: State)

## Entered by start(). Must be a direct child of this machine.
@export var initial_state: State
## The node the states control. Empty means this machine's parent.
@export var actor: Node
## Enter initial_state on its own once the scene is ready. Off for a machine nested in a state.
@export var autostart := true
## Tick the current state every physics frame. Off when the actor calls physics_update()
## itself, for example to run it just before move_and_slide().
@export var drive_physics := true

var current: State
var previous: State
## Seconds of physics time since the current state was entered.
var time_in_state := 0.0
## While true, transition_to() ignores requests that are not forced (cutscenes, knockback).
var locked := false

var _queued: State
var _changing := false

func _ready() -> void:
	if actor == null:
		actor = get_parent()
	for child in get_children():
		if child is State:
			child.machine = self
	if autostart:
		start.call_deferred()            # after the actor and its other children are ready

## Enters initial_state through the same path as every other transition.
func start() -> void:
	if initial_state == null:
		push_error("%s: set initial_state to one of its child states" % get_path())
		return
	transition_to(initial_state, true)

## Leaves the current state without entering another one.
func stop() -> void:
	if current != null:
		current.exit(null)
	previous = current
	current = null

## Switches to next now. Called from inside enter() or exit(), the switch waits until that
## call returns. Ignored when next is already current or the machine is locked, unless forced.
func transition_to(next: State, force := false) -> void:
	if next == null or next.get_parent() != self:
		push_error("%s: %s is not a child state of this machine" % [get_path(), next])
		return
	if (locked or next == current) and not force:
		return
	_queued = next
	if _changing:
		return
	_changing = true
	while _queued != null:               # enter() may queue again; apply in order, never recurse
		var target := _queued
		_queued = null
		var from := current
		if from != null:
			from.exit(target)
		previous = from
		current = target
		time_in_state = 0.0
		target.enter(from)
		state_changed.emit(from, target)
	_changing = false

## One physics tick of the current state, then the transition it returned.
func physics_update(delta: float) -> void:
	if current == null:
		return
	time_in_state += delta
	var next := current.physics_update(delta)
	if next != null:
		transition_to(next)

func _physics_process(delta: float) -> void:
	if drive_physics:
		physics_update(delta)

func _process(delta: float) -> void:
	if current != null:
		current.update(delta)

func _unhandled_input(event: InputEvent) -> void:
	if current == null:
		return
	var next := current.handle_input(event)
	if next != null:
		transition_to(next)
