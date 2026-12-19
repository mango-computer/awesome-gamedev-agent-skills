## Estimates the player's skill on the same 0-1 scale as the difficulty level (Godot 4.8).
## Each attempt is scored like an Elo match between the player and the level they faced: a
## result the model expected moves the estimate a little, a surprise moves it a lot, and the
## step shrinks as evidence builds up.
class_name SkillEstimator
extends RefCounted

## Level gap that turns an even chance into about 73 %. It sets how fast the estimate moves,
## not where the director settles; the profile's target_success decides that.
var scale := 0.1
## Step size with no evidence (uncertainty 1) and once the estimate has settled (uncertainty 0).
var gain_new := 0.2
var gain_settled := 0.03
## Uncertainty is multiplied by this after every attempt.
var settle_rate := 0.85

## The estimate, in level units. Save it with the player's profile.
var skill := 0.5
## 1 = no evidence yet, 0 = well known. Save it too.
var uncertainty := 1.0
var attempts := 0

## Chance the model gives this player of clearing an attempt at `level`.
func expected(level: float) -> float:
	return 1.0 / (1.0 + exp((level - skill) / scale))

## Updates the estimate from one attempt. outcome: 1 = clean clear, 0 = failed, in between
## for a clear that cost a lot.
func observe(outcome: float, level: float) -> void:
	var gain := lerpf(gain_settled, gain_new, uncertainty)
	skill += gain * (clampf(outcome, 0.0, 1.0) - expected(level))
	uncertainty *= settle_rate
	attempts += 1

## The level at which this player clears attempts with chance `target`.
func level_for(target: float) -> float:
	return skill - scale * log(target / (1.0 - target))

## Sets the estimate so that level_for(target) is `level`, with no evidence behind it.
func calibrate(level: float, target: float) -> void:
	skill = level + scale * log(target / (1.0 - target))
	uncertainty = 1.0
	attempts = 0

## Keeps level_for(target) inside [low, high]. A player pinned at a bound then banks no surplus
## skill that a long losing streak must spend before the level can move.
func clamp_to(low: float, high: float, target: float) -> void:
	var offset := scale * log(target / (1.0 - target))
	skill = clampf(skill, low + offset, high + offset)

## Lets the estimate move fast again: after a long break, or when a new mechanic appears.
func forget(amount: float) -> void:
	uncertainty = clampf(uncertainty + amount, 0.0, 1.0)
