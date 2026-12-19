# Runs an interactive-drama beat graph (*.beats.json) for Godot 4.8. Copy to your project.
# Pure logic with no nodes: scenes listen to beat_entered and call back with the player's
# input, so route tests, saves and scripts/check_beat_graph.py all see the rules the game plays.
class_name StoryDirector
extends RefCounted

signal beat_entered(beat_id: String, beat: Dictionary)
signal ending_reached(ending_id: String)

const SAVE_FORMAT := 1

var graph: Dictionary
var beat_id := ""
## Story state: flags and counters, starting from the graph's "vars". Numbers read from JSON
## are floats in Godot, so compare and print them as such.
var vars: Dictionary = {}
## Every edge taken this run, in order, as "beat>edge". The flowchart and telemetry read it.
var path: Array[String] = []


static func load_graph(file_path: String) -> Dictionary:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(file_path))
	if parsed is Dictionary:
		return parsed
	push_error("not a beat graph: %s" % file_path)
	return {}


## The ways out of a beat as {id, to, if?, set?, add?}, whatever its kind.
static func edges_of(beat: Dictionary) -> Array:
	if beat.has("next"):
		return [{"id": "next", "to": beat.next}]
	if beat.has("qte"):
		return [beat.qte.success.merged({"id": "success"}), beat.qte.fail.merged({"id": "fail"})]
	return beat.get("choices", beat.get("branch", []))


func _init(story: Dictionary) -> void:
	graph = story


func start() -> void:
	vars = graph.vars.duplicate(true)
	path.clear()
	_enter(graph.start)


func beat() -> Dictionary:
	return graph.beats[beat_id]


func is_ended() -> bool:
	return beat().has("ending")


## The choices whose conditions hold now. Show only these.
func available_choices() -> Array:
	return beat().get("choices", []).filter(func(choice: Dictionary) -> bool: return check(choice.get("if", [])))


## Returns false and changes nothing when the choice is not on offer (a late click, a stale menu).
func choose(choice_id: String) -> bool:
	for choice: Dictionary in available_choices():
		if choice.id == choice_id:
			_take(choice)
			return true
	return false


## The timer of a timed choice ran out: take the beat's default.
func time_out() -> bool:
	return choose(beat().get("default", ""))


## Both outcomes continue the story; failing only takes the other edge.
func resolve_qte(success: bool) -> void:
	if beat().has("qte"):
		_take(edges_of(beat())[0 if success else 1])


## For "next" and "branch" beats: call when the scene has finished playing.
func advance() -> void:
	var current := beat()
	if not (current.has("next") or current.has("branch")):
		return
	for edge: Dictionary in edges_of(current):
		if check(edge.get("if", [])):
			_take(edge)
			return
	push_error("no branch edge matches in '%s'" % beat_id)


func check(conditions: Array) -> bool:
	for condition: Array in conditions:
		var value: Variant = vars[condition[0]]
		var target: Variant = condition[2]
		var holds: bool
		match condition[1]:
			"==": holds = value == target
			"!=": holds = value != target
			"<": holds = value < target
			"<=": holds = value <= target
			">": holds = value > target
			">=": holds = value >= target
		if not holds:
			return false
	return true


func to_save() -> Dictionary:
	return {"format": SAVE_FORMAT, "story": graph.get("story", ""), "version": graph.get("version", 1),
			"beat": beat_id, "vars": vars.duplicate(), "path": path.duplicate()}


## Restores a save made by to_save() and re-enters its beat. Returns false, changing nothing,
## when the save is for another story or a newer save format, or its beat no longer exists.
func load_save(data: Dictionary) -> bool:
	if data.get("story", "") != graph.get("story", "") or int(data.get("format", 0)) > SAVE_FORMAT:
		return false
	if not graph.beats.has(data.get("beat", "")):
		return false
	var restored: Dictionary = graph.vars.duplicate(true)       # variables added since keep their start value
	for key: String in data.get("vars", {}):
		if restored.has(key):                                   # variables removed since are dropped
			restored[key] = data.vars[key]
	vars = restored
	path.assign(data.get("path", []))
	_enter(data.beat)
	return true


func _take(edge: Dictionary) -> void:
	var effects: Dictionary = edge.get("set", {})
	for key: String in effects:
		vars[key] = effects[key]
	effects = edge.get("add", {})
	for key: String in effects:
		vars[key] += effects[key]
	path.append("%s>%s" % [beat_id, edge.id])
	_enter(edge.to)


func _enter(id: String) -> void:
	beat_id = id
	var entered := beat()            # a listener may move on before this returns
	beat_entered.emit(id, entered)
	if entered.has("ending"):
		ending_reached.emit(entered.ending)
