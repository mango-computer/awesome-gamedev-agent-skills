## Player-experience proxies computed from logged events (Godot 4.8). No nodes, no I/O.
## Copy to the project (for example res://px/px_metrics.gd). Events are flat Dictionaries in the
## order they were logged: {"event": name, "t": seconds since the session started, ...fields}.
## references/signals.md lists every event, field and result key. godot-telemetry lines (schema
## v1) become such records with from_telemetry(). Do not sort events by time: two events with the
## same stamp (a death and its attempt_end) would swap.
class_name PxMetrics
extends RefCounted

const NAME_KEY := "event"
const TIME_KEY := "t"
const OUTCOMES := ["success", "fail", "abandon"]
const GAP_START := {"experience_pause": "paused", "experience_idle_start": "idle"}
const GAP_END := {"experience_resume": "paused", "experience_idle_end": "idle"}
const TELEMETRY_VERSION := 1
const RESULT_OUTCOME := {"complete": "success", "fail": "fail", "quit": "abandon", "restart": "abandon"}
const PAUSE_SOURCE := {"app_background": "app", "app_foreground": "app",
		"experience_pause": "game", "experience_resume": "game"}


## Proxies for one session. par_s maps a segment id to the designer's target seconds for a first
## clear. A session that ends within quit_window_s of an attempt counts as quitting right after it.
static func session(events: Array, par_s := {}, quit_window_s := 60.0) -> Dictionary:
	var report := {"session_s": 0.0, "active_s": 0.0, "paused_s": 0.0, "idle_s": 0.0, "idle_ratio": 0.0,
			"ended": false, "quit": {}, "segments": {}, "problems": []}
	if events.is_empty():
		return report
	var start: float = events[0][TIME_KEY]
	var end: float = events[-1][TIME_KEY]
	for e: Dictionary in events:
		if e[NAME_KEY] == "session_start":
			start = e[TIME_KEY]
		elif e[NAME_KEY] == "session_end":
			end = e[TIME_KEY]
			report.ended = true
	var gaps := _gaps(events, start, end)
	var inactive := _merge(gaps)
	report.session_s = end - start
	report.paused_s = _total(gaps, "paused")
	report.idle_s = _total(gaps, "idle")
	report.active_s = report.session_s - _overlap(inactive, start, end)
	var awake: float = report.session_s - report.paused_s
	report.idle_ratio = report.idle_s / awake if awake > 0.0 else 0.0

	var segments: Dictionary = report.segments
	var open := ""          # segment of the attempt in progress, "" when none
	var open_t := 0.0
	var last := {}          # the latest finished attempt: segment, outcome, t
	var latest := start
	for e: Dictionary in events:
		var event: String = e[NAME_KEY]
		var t: float = e[TIME_KEY]
		if t < latest:
			report.problems.append("time goes backwards at %s (t=%.3f)" % [event, t])
		latest = maxf(latest, t)
		var id: String = e.get("segment", open)
		if id.is_empty() or not event in ["attempt_start", "attempt_end", "death", "experience_hint"]:
			continue
		var s: Dictionary = segments.get_or_add(id, _new_segment())
		match event:
			"attempt_start":
				if not open.is_empty():     # a restart without attempt_end abandons the open attempt
					_finish(segments[open], "abandon", open_t, t, inactive)
					last = {"segment": open, "outcome": "abandon", "t": t}
				s.attempts += 1
				if s.successes > 0:
					s.replays += 1          # came back to something already cleared
				elif e.get("retry", false):
					s.retries += 1          # chose to try again; auto-restarts log retry = false
				open = id
				open_t = t
			"attempt_end":
				if open != id:
					report.problems.append("attempt_end in %s without its attempt_start" % id)
					continue
				var outcome: String = e.get("outcome", "")
				if not outcome in OUTCOMES:
					report.problems.append("unknown outcome '%s' in %s, counted as abandon" % [outcome, id])
					outcome = "abandon"
				_finish(s, outcome, open_t, t, inactive)
				last = {"segment": id, "outcome": outcome, "t": t}
				open = ""
			"death":
				s.deaths += 1
			"experience_hint":
				s.hints += 1
				if s.fails_before_first_hint < 0:
					s.fails_before_first_hint = s.fails

	if not open.is_empty():
		_finish(segments[open], "abandon", open_t, end, inactive)
		report.quit = {"state": "mid_attempt", "segment": open, "since_last_s": 0.0}
	elif not last.is_empty() and end - last.t <= quit_window_s:
		report.quit = {"state": "after_" + last.outcome, "segment": last.segment, "since_last_s": end - last.t}
	else:
		report.quit = {"state": "elsewhere", "segment": last.get("segment", ""),
				"since_last_s": end - last.get("t", start)}
	for id: String in segments:
		var s: Dictionary = segments[id]
		if par_s.has(id) and s.time_to_first_success_s >= 0.0:
			s.par_ratio = s.time_to_first_success_s / float(par_s[id])
	return report


## Grid cells where deaths pile up, over any number of sessions: cells with at least min_deaths,
## most deaths first. axes names the two position fields (["x", "z"] for a 3D ground plane).
static func death_clusters(events: Array, cell_size := 64.0, min_deaths := 3, axes := ["x", "y"]) -> Array[Dictionary]:
	var cells := {}
	var per_segment := {}
	for e: Dictionary in events:
		if e[NAME_KEY] != "death" or not e.has(axes[0]) or not e.has(axes[1]):
			continue
		var segment: String = e.get("segment", "")
		var where := Vector2(e[axes[0]], e[axes[1]])
		var cell := Vector2i((where / cell_size).floor())
		var c: Dictionary = cells.get_or_add("%s|%d|%d" % [segment, cell.x, cell.y],
				{"segment": segment, "cell": cell, "deaths": 0, "center": Vector2.ZERO, "share": 0.0})
		c.deaths += 1
		c.center += where
		per_segment[segment] = per_segment.get(segment, 0) + 1
	var clusters: Array[Dictionary] = []
	for c: Dictionary in cells.values():
		if c.deaths >= min_deaths:
			c.center /= float(c.deaths)
			c.share = c.deaths / float(per_segment[c.segment])
			clusters.append(c)
	clusters.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		if a.deaths != b.deaths:
			return a.deaths > b.deaths
		return [a.segment, a.cell.x, a.cell.y] < [b.segment, b.cell.x, b.cell.y])
	return clusters


## Micro-survey results per item over any number of sessions. Answers are ordinal, so the summary
## is a median and the count of each value, not a mean.
static func survey(events: Array) -> Dictionary:
	var items := {}
	for e: Dictionary in events:
		var event: String = e[NAME_KEY]
		if not event in ["experience_survey_shown", "experience_survey_answer", "experience_survey_skipped"]:
			continue
		var s: Dictionary = items.get_or_add(e.get("item", ""),
				{"shown": 0, "answered": 0, "skipped": 0, "response_rate": 0.0, "median": -1.0, "counts": {}})
		match event:
			"experience_survey_shown":
				s.shown += 1
			"experience_survey_skipped":
				s.skipped += 1
			"experience_survey_answer":
				s.answered += 1
				var value := int(e.value)
				s.counts[value] = s.counts.get(value, 0) + 1
	for s: Dictionary in items.values():
		s.response_rate = s.answered / float(s.shown) if s.shown > 0 else 0.0
		var values: Array[int] = []
		for value: int in s.counts:
			for i in s.counts[value]:
				values.append(value)
		values.sort()
		if not values.is_empty():
			var middle := values.size() / 2.0
			s.median = (values[ceili(middle) - 1] + values[floori(middle)]) / 2.0
	return items


## Records for session(), death_clusters() and survey() from godot-telemetry lines (schema v1),
## each parsed from one JSONL line, in file order. data is flattened, t = t_ms / 1000 and the
## envelope's level becomes segment; level_start/level_end become attempt_start/attempt_end;
## death pos becomes x, y (and z); a hesitation becomes an experience_idle_start/_end pair (unless
## IdleWatch lines are present) and app_background/app_foreground a pause. Lines that are not schema v1 events are skipped and
## described in problems.
static func from_telemetry(lines: Array, problems := []) -> Array[Dictionary]:
	var valid: Array[Dictionary] = []
	for i in lines.size():
		var line: Variant = lines[i]
		if not line is Dictionary or not line.get("event") is String \
				or not typeof(line.get("t_ms")) in [TYPE_INT, TYPE_FLOAT] \
				or not typeof(line.get("v")) in [TYPE_INT, TYPE_FLOAT]:
			problems.append("line %d is not a telemetry event: skipped" % (i + 1))
		elif line.v != TELEMETRY_VERSION:
			problems.append("line %d has schema v%d, not v%d: skipped" % [i + 1, int(line.v), TELEMETRY_VERSION])
		else:
			valid.append(line)
	# With IdleWatch lines in the stream, hesitation stays a plain record: no silence counted twice.
	var idle_watch := valid.any(func(line: Dictionary) -> bool: return line.event == "experience_idle_start")
	var records: Array[Dictionary] = []
	var session: Variant = null
	var holds := {}             # what keeps the game paused: "game" (pause menu), "app" (background)
	var restarted := {}         # levels whose last attempt ended in "restart"
	for line: Dictionary in valid:
		if line.get("session") != session:      # a new session starts with nothing paused
			session = line.get("session")
			holds.clear()
			restarted.clear()
		var event: String = line.event
		var t: float = line.t_ms / 1000.0
		var record: Dictionary = line.data.duplicate() if line.get("data") is Dictionary else {}
		if line.get("level") is String:
			record["segment"] = line.level      # outside a level, data.segment (survey context) stays
		var segment := str(record.get("segment", ""))
		match event:
			"session_start":
				record["build"] = line.get("build", "")
			"level_start":
				event = "attempt_start"
				# The schema has no "player chose this" flag: data.retry when the game passed it,
				# else a start right after the player restarted the same level.
				record["retry"] = record.get("retry", restarted.has(segment))
				restarted.erase(segment)
			"level_end":
				event = "attempt_end"
				var result := str(record.get("result", ""))
				record["outcome"] = RESULT_OUTCOME.get(result, result)  # session() reports others
				if result == "restart":
					restarted[segment] = true
			"death":
				var pos: Variant = record.get("pos")
				record.erase("pos")
				if pos is Array:
					for axis in mini(pos.size(), 3):
						if typeof(pos[axis]) in [TYPE_INT, TYPE_FLOAT]:     # null when not finite
							record[["x", "y", "z"][axis]] = pos[axis]
			"hesitation":
				if not idle_watch:
					# Written when the silence ends: the start is backdated by the whole silence.
					var start := record.duplicate()
					start["after_s"] = float(record.get("idle_ms", 0.0)) / 1000.0
					records.append(_record("experience_idle_start", t, start))
					event = "experience_idle_end"
			"app_background", "app_foreground", "experience_pause", "experience_resume":
				var was_paused := not holds.is_empty()
				if event in ["app_background", "experience_pause"]:
					holds[PAUSE_SOURCE[event]] = true
				else:
					holds.erase(PAUSE_SOURCE[event])
				if was_paused != holds.is_empty():
					continue                    # no change: still held, or nothing was paused
				event = "experience_resume" if was_paused else "experience_pause"
		records.append(_record(event, t, record))
	return records


static func _record(event: String, t: float, fields: Dictionary) -> Dictionary:
	fields[NAME_KEY] = event
	fields[TIME_KEY] = t
	return fields


static func _new_segment() -> Dictionary:
	return {"attempts": 0, "successes": 0, "fails": 0, "abandons": 0, "deaths": 0, "hints": 0,
			"retries": 0, "replays": 0, "fail_streak": 0, "max_fail_streak": 0, "active_s": 0.0,
			"attempts_to_first_success": -1, "time_to_first_success_s": -1.0,
			"fails_before_first_hint": -1, "par_ratio": -1.0}


static func _finish(s: Dictionary, outcome: String, from: float, to: float, inactive: Array) -> void:
	s.active_s += to - from - _overlap(inactive, from, to)
	if outcome == "success":
		s.successes += 1
		s.fail_streak = 0
		if s.attempts_to_first_success < 0:
			s.attempts_to_first_success = s.attempts
			s.time_to_first_success_s = s.active_s
	elif outcome == "fail":
		s.fails += 1
		s.fail_streak += 1
		s.max_fail_streak = maxi(s.max_fail_streak, s.fail_streak)
	else:
		s.abandons += 1


## [from, to, kind] for every pause and idle stretch, clipped to the session; open ones end with it.
static func _gaps(events: Array, start: float, end: float) -> Array:
	var gaps := []
	var open := {}
	for e: Dictionary in events:
		var event: String = e[NAME_KEY]
		var t: float = e[TIME_KEY]
		if GAP_START.has(event) and not open.has(GAP_START[event]):
			# experience_idle_start is logged after_s seconds into the quiet stretch, so it starts earlier
			open[GAP_START[event]] = maxf(start, t - float(e.get("after_s", 0.0)))
		elif GAP_END.has(event) and open.has(GAP_END[event]):
			var kind: String = GAP_END[event]
			gaps.append([open[kind], minf(t, end), kind])
			open.erase(kind)
	for kind: String in open:
		gaps.append([open[kind], end, kind])
	return gaps


## Overlapping gaps (idle inside a pause) joined, so no second is subtracted twice.
static func _merge(gaps: Array) -> Array:
	var sorted := gaps.duplicate()
	sorted.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	var merged := []
	for gap: Array in sorted:
		if not merged.is_empty() and gap[0] <= merged[-1][1]:
			merged[-1][1] = maxf(merged[-1][1], gap[1])
		else:
			merged.append([gap[0], gap[1]])
	return merged


static func _overlap(merged: Array, from: float, to: float) -> float:
	var total := 0.0
	for gap: Array in merged:
		total += maxf(0.0, minf(to, gap[1]) - maxf(from, gap[0]))
	return total


static func _total(gaps: Array, kind: String) -> float:
	var total := 0.0
	for gap: Array in gaps:
		if gap[2] == kind:
			total += gap[1] - gap[0]
	return total
