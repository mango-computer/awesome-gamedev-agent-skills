## A one-question micro-survey for natural breaks (Godot 4.8): a level clear, a results screen,
## back at the hub. Never mid-action. Copy to the project (for example res://px/micro_survey.gd),
## add a MicroSurvey node to a CanvasLayer, connect `observed` to the event logger, then:
##     if survey.ask({"id": "fair", "text": "How fair did that feel?", "low": "Unfair", "high": "Fair"},
##             {"segment": "1-3"}):
##         await survey.closed
class_name MicroSurvey
extends PanelContainer

## An event for the logger (Px.record or Telemetry.track): experience_survey_shown,
## experience_survey_answer, experience_survey_skipped or experience_survey_opt_out.
signal observed(event: String, fields: Dictionary)
## The prompt closed. value is 1..scale_points, or 0 when skipped or opted out.
signal closed(item_id: String, value: int)

@export_range(2, 7) var scale_points := 5
## Real seconds that must pass between two prompts.
@export var min_gap_s := 300.0
@export var max_per_session := 3
## Share of eligible breaks that ask; lower it when many players see the same break.
@export_range(0.0, 1.0) var sample_rate := 1.0
## The buttons stay disabled this long, so a confirm press mashed through the break cannot answer.
@export var arm_delay_s := 0.6

## The player chose "Don't ask again". Save it with the settings and restore it on load.
var opted_out := false
var asked := 0

var _last_ms := -1
var _opened_ms := 0
var _opens := 0
var _item := {}
var _context := {}
var _question := Label.new()
var _low := Label.new()
var _high := Label.new()
var _values: Array[Button] = []
var _skip := Button.new()
var _stop := Button.new()


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS     # breaks are often paused
	hide()
	_question.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_question.custom_minimum_size.x = 320.0     # autowrap needs a width
	var row := HBoxContainer.new()
	row.add_child(_low)
	for value in range(1, scale_points + 1):
		var button := Button.new()
		button.name = "Value%d" % value
		button.text = str(value)
		button.pressed.connect(_finish.bind("experience_survey_answer", value))
		_values.append(button)
		row.add_child(button)
	row.add_child(_high)
	_skip.name = "Skip"
	_skip.text = "Skip"
	_skip.pressed.connect(_finish.bind("experience_survey_skipped", 0))
	_stop.name = "Stop"
	_stop.text = "Don't ask again"
	_stop.pressed.connect(_finish.bind("experience_survey_opt_out", 0))
	var actions := HBoxContainer.new()
	actions.add_child(_skip)
	actions.add_child(_stop)
	var column := VBoxContainer.new()
	column.add_child(_question)
	column.add_child(row)
	column.add_child(actions)
	add_child(column)


## True when a prompt may open now: not opted out, under the session cap and past the gap.
func can_ask() -> bool:
	if opted_out or visible or asked >= max_per_session:
		return false
	return _last_ms < 0 or Time.get_ticks_msec() - _last_ms >= min_gap_s * 1000.0


## Opens the prompt for item {"id", "text", "low", "high"}. context (segment, outcome) is copied
## into every event. Returns false, and shows nothing, when it may not ask now.
func ask(item: Dictionary, context := {}) -> bool:
	if not can_ask() or (sample_rate < 1.0 and randf() >= sample_rate):
		return false
	asked += 1
	_opens += 1
	_last_ms = Time.get_ticks_msec()
	_opened_ms = _last_ms
	_item = item
	_context = context
	_question.text = item.get("text", "")
	_low.text = item.get("low", "")
	_high.text = item.get("high", "")
	_set_armed(false)
	show()
	_emit("experience_survey_shown", {})
	# Real time, and running while paused or in hit-stop.
	get_tree().create_timer(arm_delay_s, true, false, true).timeout.connect(_arm.bind(_opens))
	return true


func _arm(open_id: int) -> void:
	if open_id == _opens and visible:           # a timer from an earlier prompt does nothing
		_set_armed(true)
		_skip.grab_focus()                      # confirming the default skips; it never picks a value


func _set_armed(armed: bool) -> void:
	for button: Button in _values:
		button.disabled = not armed
	_skip.disabled = not armed
	_stop.disabled = not armed


func _unhandled_input(event: InputEvent) -> void:
	if visible and not _skip.disabled and event.is_action_pressed("ui_cancel"):
		get_viewport().set_input_as_handled()
		_finish("experience_survey_skipped", 0)


func _finish(event: String, value: int) -> void:
	if not visible:
		return
	var fields := {}
	if value > 0:
		fields = {"value": value, "scale": scale_points, "latency_s": (Time.get_ticks_msec() - _opened_ms) / 1000.0}
	if event == "experience_survey_opt_out":
		opted_out = true
	_emit(event, fields)
	hide()
	closed.emit(_item.get("id", ""), value)


func _emit(event: String, fields: Dictionary) -> void:
	var data := _context.duplicate()
	data.merge(fields, true)
	data["item"] = _item.get("id", "")
	observed.emit(event, data)
