## Difficulty settings for one level or mode, saved as a .tres (Godot 4.8): the bounds the
## director may move in, how far and how often it may move, and the knobs it turns.
class_name DifficultyProfile
extends Resource

## Logged with every event, so play data can be traced back to this tuning.
@export var id: StringName = &"default"
@export var knobs: Array[DifficultyKnob] = []

@export_group("Level")
## Level for a new player, and the bounds the director never leaves (0 = easiest, 1 = hardest).
@export_range(0.0, 1.0) var start_level := 0.5
@export_range(0.0, 1.0) var min_level := 0.0
@export_range(0.0, 1.0) var max_level := 1.0

@export_group("Target")
## Share of attempts the player should clear, a costly clear counting as partial.
@export_range(0.05, 0.95) var target_success := 0.7
## What damage costs a clear: score = 1 - damage_weight * damage_taken_ratio.
@export_range(0.0, 1.0) var damage_weight := 0.5

@export_group("Stability")
## Gaps smaller than this between the wanted level and the current one are ignored.
@export_range(0.0, 0.5) var deadband := 0.05
## The larger gap needed to raise the level again after the last change lowered it
## (hysteresis). Easing off never waits for it: relief is cheap, tightening is reluctant.
@export_range(0.0, 0.5) var rebound_deadband := 0.12
## Largest single change up and down. Easing off faster than tightening is the usual choice.
@export_range(0.0, 1.0) var max_step_up := 0.1
@export_range(0.0, 1.0) var max_step_down := 0.15
## Play time and attempts that must pass between two changes.
@export var min_seconds_between_changes := 30.0
@export var min_attempts_between_changes := 2

@export_group("Assists")
## Failed attempts in a row before the director suggests offering help (0 = never).
@export var offer_assist_after := 5
