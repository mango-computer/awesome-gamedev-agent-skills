## One state of a StateMachine (Godot 4.8). Copy next to state_machine.gd.
##
## Override only what the state needs. The machine calls these methods; a state never calls
## its own enter() or exit(), and never defines _physics_process(), _process() or _input(),
## because those would keep running while the state is inactive.
@abstract
class_name State
extends Node

## The machine that owns this state. Set in the machine's _ready(), before any enter().
var machine: StateMachine

## The state became active. previous is null for the first state.
func enter(_previous: State) -> void:
	pass

## The state is about to be left for next (null when the machine stops).
func exit(_next: State) -> void:
	pass

## One physics tick while active. Return the state to switch to, or null to stay.
func physics_update(_delta: float) -> State:
	return null

## One rendered frame while active. For visuals only; gameplay belongs in physics_update().
func update(_delta: float) -> void:
	pass

## Unhandled input while active. Return the state to switch to, or null to stay.
func handle_input(_event: InputEvent) -> State:
	return null
