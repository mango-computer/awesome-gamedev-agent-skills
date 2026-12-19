## One tunable value that the difficulty level moves between an easy end and a hard end
## (Godot 4.8). Knobs live inside a DifficultyProfile .tres. `easy` may be larger than `hard`,
## as for a spawn interval or a parry window.
class_name DifficultyKnob
extends Resource

## The name game code asks for: director.value(&"enemy_damage").
@export var id: StringName
## Value at level 0 (easiest) and at level 1 (hardest).
@export var easy := 1.0
@export var hard := 1.0
## Round to this step, 1 for whole numbers such as enemy counts; 0 keeps the exact value.
## Put both ends on the step, or the hard end gets clamped off it.
@export var step := 0.0

## The value at `level`, never outside the easy-hard range.
func value_at(level: float) -> float:
	var value := lerpf(easy, hard, clampf(level, 0.0, 1.0))
	if step > 0.0:
		value = snappedf(value, step)
	return clampf(value, minf(easy, hard), maxf(easy, hard))
