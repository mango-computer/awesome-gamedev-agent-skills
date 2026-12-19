# flowchart_record.gd for Godot 4.8 (copy to your project): which edges of the beat graph the player has uncovered, across every
# run and save slot, for the end-of-chapter flowchart. Kept in its own file, not in a slot.
class_name FlowchartRecord
extends RefCounted

const PATH := "user://flowchart.json"

var taken_ever: Dictionary = {}     # "beat>edge" -> true


func record(run_path: Array[String]) -> void:
	for step in run_path:
		taken_ever[step] = true


## One chapter as rows for the flowchart screen: "this_run", "before" (another run) or
## "locked" (never taken: draw it as a closed node so the player knows a branch exists).
func chapter_rows(graph: Dictionary, chapter: String, run_path: Array[String]) -> Array[Dictionary]:
	var rows: Array[Dictionary] = []
	for beat_id: String in graph.beats:
		var beat: Dictionary = graph.beats[beat_id]
		if beat.get("chapter", "") != chapter:
			continue
		for edge: Dictionary in StoryDirector.edges_of(beat):
			var key := "%s>%s" % [beat_id, edge.id]
			var status := "this_run" if run_path.has(key) else ("before" if taken_ever.has(key) else "locked")
			rows.append({"beat": beat_id, "edge": edge.id, "to": edge.to, "status": status})
	return rows


## Share of all edges ever taken, for a "42% uncovered" label.
func completion(graph: Dictionary) -> float:
	var total := 0
	var found := 0
	for beat_id: String in graph.beats:
		for edge: Dictionary in StoryDirector.edges_of(graph.beats[beat_id]):
			total += 1
			found += int(taken_ever.has("%s>%s" % [beat_id, edge.id]))
	return float(found) / total if total > 0 else 0.0


func save(file_path := PATH) -> void:
	var file := FileAccess.open(file_path, FileAccess.WRITE)
	file.store_string(JSON.stringify(taken_ever.keys()))


func load_from(file_path := PATH) -> void:
	var keys: Variant = JSON.parse_string(FileAccess.get_file_as_string(file_path)) if FileAccess.file_exists(file_path) else []
	taken_ever.clear()
	for key in keys if keys is Array else []:
		taken_ever[key] = true
