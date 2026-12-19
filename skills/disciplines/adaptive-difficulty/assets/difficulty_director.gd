## Moves a bounded difficulty level toward the player's estimated skill and logs every change
## (Godot 4.8). Register it as an autoload so the estimate carries across levels: start() for a
## new player, use_profile() when a level loads, record_attempt() when an attempt ends, and
## value() when something spawns or respawns, never in the middle of a fight.
class_name DifficultyDirector
extends Node

## Every logged event as plain data (String keys and values, numbers, bools) for a log sink:
## "event" is the telemetry event name and the other keys are its data. `level` is logged as
## "difficulty", because "level" in telemetry is the level id (references/signals-and-events.md).
signal event_logged(event: Dictionary)
signal difficulty_changed(from_level: float, to_level: float)
## Enough failed attempts in a row that help should be offered. Offer it; never switch it on.
signal assist_suggested(failures: int)

@export var profile: DifficultyProfile
## Off: the level stays where start(), use_profile() or the options menu put it. Attempts are
## still scored and logged.
@export var adaptive := true
## The oldest events are dropped beyond this; a telemetry sink keeps the full record.
@export var max_events := 1000

var estimator := SkillEstimator.new()
var level := 0.5
## Seconds of unpaused play. The director keeps its own clock so pauses and menus do not count.
## Events log it as integer milliseconds, "play_ms", like every *_ms field in telemetry.
var play_time := 0.0
var events: Array[Dictionary] = []
var failures_in_a_row := 0

var _last_change_time := -INF
var _attempts_since_change := 0
var _last_direction := 0.0

func _ready() -> void:
	if profile != null:
		start(profile)

func _process(delta: float) -> void:
	advance(delta)

## Adds play time. _process() calls it; a test calls it directly.
func advance(seconds: float) -> void:
	play_time += seconds

## A new player: the level goes to the profile's start level and the estimate starts there with
## no evidence. After loading a save, set estimator.skill and uncertainty, then use_profile().
func start(next: DifficultyProfile) -> void:
	profile = next
	level = clampf(profile.start_level, profile.min_level, profile.max_level)
	estimator = SkillEstimator.new()
	estimator.calibrate(level, profile.target_success)
	failures_in_a_row = 0
	_last_change_time = -INF
	_attempts_since_change = 0
	_last_direction = 0.0

## The next level's profile. The estimate carries over and the level is derived from it inside
## the new bounds; logged as a change with reason "profile".
func use_profile(next: DifficultyProfile) -> void:
	profile = next
	var wanted := estimator.level_for(profile.target_success) if adaptive else level
	_change_to(wanted, "profile")

## Call once when an attempt ends: an encounter, a room, a lap, a checkpoint segment.
## `signals` adds raw measurements to the log, named as in references/signals-and-events.md.
func record_attempt(cleared: bool, damage_taken_ratio := 0.0, signals := {}) -> void:
	var outcome := (1.0 - profile.damage_weight * clampf(damage_taken_ratio, 0.0, 1.0)) if cleared else 0.0
	var expected := estimator.expected(level)
	estimator.observe(outcome, level)
	estimator.clamp_to(profile.min_level, profile.max_level, profile.target_success)
	_attempts_since_change += 1
	failures_in_a_row = 0 if cleared else failures_in_a_row + 1
	var measured := {"cleared": cleared, "damage_taken_ratio": damage_taken_ratio}
	measured.merge(signals)
	_log({"event": "difficulty_attempt", "difficulty": level, "outcome": outcome, "expected": expected,
			"skill": estimator.skill, "uncertainty": estimator.uncertainty, "signals": measured})
	if profile.offer_assist_after > 0 and failures_in_a_row == profile.offer_assist_after:
		_log({"event": "difficulty_assist_offered", "difficulty": level, "failures": failures_in_a_row})
		assist_suggested.emit(failures_in_a_row)
	if adaptive:
		_maybe_adjust()

## The knob's value at the current level, or `fallback` (with an error) if the profile lacks it.
func value(id: StringName, fallback := 0.0) -> float:
	for knob in profile.knobs:
		if knob.id == id:
			return knob.value_at(level)
	push_error("DifficultyDirector: profile '%s' has no knob '%s'" % [profile.id, id])
	return fallback

func _maybe_adjust() -> void:
	if _attempts_since_change < profile.min_attempts_between_changes:
		return
	if play_time - _last_change_time < profile.min_seconds_between_changes:
		return
	var wanted := clampf(estimator.level_for(profile.target_success), profile.min_level, profile.max_level)
	var gap := wanted - level
	# Hysteresis: raising the level right after lowering it needs a larger gap.
	var needed := profile.rebound_deadband if gap > 0.0 and _last_direction < 0.0 else profile.deadband
	if is_zero_approx(gap) or absf(gap) < needed:
		return
	var step := clampf(gap, -profile.max_step_down, profile.max_step_up)
	_change_to(level + step, "too_easy" if step > 0.0 else "too_hard")

func _change_to(next_level: float, reason: String) -> void:
	var from := level
	level = clampf(next_level, profile.min_level, profile.max_level)
	if not is_equal_approx(level, from):
		_last_direction = signf(level - from)
	_last_change_time = play_time
	_attempts_since_change = 0
	var knob_values := {}
	for knob in profile.knobs:
		knob_values[String(knob.id)] = knob.value_at(level)
	_log({"event": "difficulty_adjusted", "reason": reason, "from": from, "to": level,
			"skill": estimator.skill, "uncertainty": estimator.uncertainty,
			"expected": estimator.expected(level), "knobs": knob_values})
	difficulty_changed.emit(from, level)

func _log(event: Dictionary) -> void:
	event["profile"] = String(profile.id)
	event["play_ms"] = roundi(play_time * 1000.0)
	events.append(event)
	if events.size() > max_events:
		events.pop_front()
	event_logged.emit(event)
