---
name: interactive-drama
description: >
  Builds cinematic interactive dramas in Godot 4 (GDScript or C#): scenes as a beat graph in
  JSON, timed choices with a default, investigation hubs, quick-time events that fail forward,
  trust meters, several protagonists, delayed consequences, a branch flowchart, mid-branch saves
  and a checker that walks every path for dead ends and endings never reached. Use for a
  Telltale-style choice game, a narrative thriller with QTEs, or "my choices don't matter". Not
  for reading-first visual novels (`visual-novel`), Ink or Yarn dialogue (`dialogue-systems`) or
  save slots (`save-systems`).
---

# Interactive drama

Owns the flow of a story the player steers through scenes: who acts, what they can choose,
how time pressure, investigation and action sequences feed one story state, and how that
state pays off later. Targets **Godot 4.8**, GDScript first and C# in `references/csharp.md`.
The beat graph is plain JSON, so writers, the game, the tests and `scripts/check_beat_graph.py`
all read the same file.

## When to use

- A narrative game where scenes branch on choices, some under a timer, with investigation,
  QTEs, relationship or trust meters and endings that depend on earlier decisions.
- Planning the branch structure of chapters, keeping the combinations under control, and
  proving every ending can be reached.
- Adding a flowchart of branches taken, mid-scene saves, choice telemetry or replay features.

**When not to use:** a game that is mostly reading with character art (`visual-novel`); the
script language and runtime for conversations (`dialogue-systems`, which owns Ink and Yarn
code); save slots, versioning and migration (`save-systems`); text boxes and menus
(`godot-ui-control`); translation files (`godot-localization`).

## The flow model

Four layers, one direction of data:

1. **Beat graph (data).** A beat is one unit of a scene: some lines and one way out. The
   ways out are edges, and every condition and consequence lives on an edge.
2. **Story state (data).** The `vars` of the graph: flags (`lied`), counters (`trust`,
   `clues`) and nothing else. Every system reads and writes this one store.
3. **Director (logic).** `assets/story_director.gd` walks the graph: it offers the choices
   whose conditions hold, applies consequences on the edge taken, records the path and saves.
4. **Scene layer (presentation).** Plays the beat (camera, animation, lines), shows choices,
   runs the timer or the QTE, and reports the result back. It never changes story state.

| Way out | Meaning | Player sees |
|---|---|---|
| `next` | continue when the beat has played | nothing to decide |
| `choices` | edges with optional `if`; `timer` + `default` makes it timed | a menu, maybe a countdown |
| `qte` | a `success` and a `fail` edge, both moving the story on | a button prompt |
| `branch` | the first edge whose `if` holds (a delayed consequence) | the story reacting |
| `ending` | an ending id | the ending, then the flowchart |

## Workflow

1. **Inspect the project.** Look for `*.beats.json`, `.ink`, `.yarn`, a Dialogic or Dialogue
   Manager addon, and a `.csproj` next to `project.godot` (then use C#). Keep what exists.
2. **Pick where scenes are written.** Conversations inside a beat can stay in Ink, Yarn or
   Dialogue Manager (`dialogue-systems`); the beat graph above them carries the branches that
   change the story. `references/flow-design.md` compares the Godot tools.
3. **Draw the chapter map first.** Each chapter opens at a bottleneck every route shares,
   branches inside, and closes by folding its outcome into a few story variables. Write the
   endings and the variables each one needs on the map.
4. **Write the beats as data** (Pattern 1). Lines are string IDs, conditions and
   consequences sit on edges, and every variable is declared with its start value.
5. **Run the checker** (path relative to this skill folder):
   `python3 scripts/check_beat_graph.py path/to/game/story/` (one file, or a folder searched
   for `*.beats.json`). Fix every `ERROR`; read each `WARNING`. The notes give, per ending, the
   number of routes and the shortest one: turn those into route tests (Pattern 4). Add `--json`
   for tools.
6. **Wire the scene** (Pattern 2) with `assets/timed_choice.gd` and
   `assets/quick_time_event.gd`, then saves (Pattern 3) and `assets/flowchart_record.gd`.
7. **Check it.** Run the checker (exit 0), the route tests and a mid-branch save test headless
   (`godot --headless --path . --script res://tests/test_runner.gd`, from `godot-dev-cycle`),
   then play one route by hand: the timers, QTE prompts and pacing need a person.

## Design checklist

- **Choices under a timer.** No studio publishes its timer lengths: tune them by playtest
  (the example uses 6 s). The default is a meaningful outcome (hesitation, or silence only
  when silence was shown), never a random pick. Offer a timer-off or slower setting.
- **Investigation.** A hub beat whose clue choices hide once taken and add to `clues`; a later
  choice or branch reads the count, so a careful search opens an option, not the only path.
- **QTEs fail forward.** Failure costs something (injury, trust, a lost chance) and the scene
  continues. A death removes a character from later scenes; it never shows a game-over.
- **Meters.** A few counters with visible thresholds, changed by edges in steps of 1. More
  meters multiply the states to test.
- **Several protagonists.** Alternate them by chapter; let one character's outcome change what
  another sees through shared flags, and give each a defining choice.
- **Delayed consequences.** A flag set now and read chapters later, by a `branch` or a choice
  `if`. Pay off every flag; the checker warns about flags no condition reads.
- **Flowchart and replay.** After each chapter show the chapter's beats, with branches never
  taken as locked nodes, and allow replay from any chapter start.
- **Combinatorics.** Bottleneck every chapter, fold scene results into a few variables at the
  chapter's end, and keep fully separate routes for the decisions that define the story.

## Patterns

### 1. The beat graph

```json
{
  "story": "night_ferry", "version": 1, "start": "radio",
  "vars": {"trust": 0, "lied": false},
  "endings": ["together", "alone"],
  "beats": {
    "radio": {
      "chapter": "storm", "who": "operator", "lines": ["FERRY_RADIO_01"],
      "timer": 6, "default": "hesitate",
      "choices": [
        {"id": "truth", "text": "FERRY_RADIO_TRUTH", "to": "dock", "add": {"trust": 1}},
        {"id": "lie", "text": "FERRY_RADIO_LIE", "to": "dock", "set": {"lied": true}},
        {"id": "hesitate", "text": "FERRY_RADIO_SILENT", "to": "dock", "add": {"trust": -1}}
      ]
    },
    "dock": {
      "chapter": "storm", "who": "pilot", "lines": ["FERRY_DOCK_01"],
      "branch": [
        {"id": "help", "to": "together", "if": [["lied", "==", false], ["trust", ">=", 1]]},
        {"id": "no_help", "to": "alone"}
      ]
    },
    "together": {"chapter": "dawn", "lines": ["FERRY_END_TOGETHER"], "ending": "together"},
    "alone": {"chapter": "dawn", "lines": ["FERRY_END_ALONE"], "ending": "alone"}
  }
}
```

A condition is `[var, op, value]` with `==`, `!=`, `<`, `<=`, `>`, `>=`, and all of an edge's
conditions must hold. `set` assigns, `add` adds to a counter. `assets/night_ferry.beats.json`
is a full example with an investigation hub and a QTE; the checker passes it.

### 2. Play beats in a scene

```gdscript
# drama_scene.gd: plays the director's beats with a label and buttons. Swap them for your
# dialogue box and choice menu; the flow stays the same.
extends Control

@export_file("*.json") var story_path := "res://story/night_ferry.beats.json"

var director: StoryDirector

@onready var lines: Label = %Lines
@onready var choice_box: VBoxContainer = %Choices
@onready var timed_choice: TimedChoice = %TimedChoice
@onready var qte: QuickTimeEvent = %QuickTimeEvent


func _ready() -> void:
	director = StoryDirector.new(StoryDirector.load_graph(story_path))
	director.beat_entered.connect(_show_beat)
	timed_choice.resolved.connect(func(choice_id: String, _timed_out: bool) -> void: director.choose(choice_id))
	qte.resolved.connect(director.resolve_qte)
	director.start()


func _show_beat(_beat_id: String, beat: Dictionary) -> void:
	lines.text = "\n".join(beat.get("lines", []).map(func(id: String) -> String: return tr(id)))
	for button in choice_box.get_children():
		button.queue_free()
	if beat.has("choices"):
		for choice: Dictionary in director.available_choices():
			var button := Button.new()
			button.text = tr(choice.text)
			button.pressed.connect(timed_choice.pick.bind(choice.id))
			choice_box.add_child(button)
		timed_choice.open(beat.get("timer", 0.0), beat.get("default", ""))
	elif beat.has("qte"):
		qte.open(beat.qte.action, beat.qte.window, int(beat.qte.get("presses", 1)))
	elif not beat.has("ending"):
		director.advance.call_deferred()      # a real scene waits for its lines and camera first
```

`TimedChoice.open(seconds, default_id)` counts down in `_process`, so pausing the tree pauses
it; `timer_scale` (0 = no timer) is the accessibility setting. `QuickTimeEvent.open(action,
window, presses)` takes one press or a mash count, ignores key repeat, and has `auto_succeed`
and `window_scale` for accessibility. Both emit `resolved` exactly once per `open()`.

### 3. Save and load in the middle of a branch

```gdscript
# story_save.gd: one slot per file. Save at beat entry, where the director's state is whole;
# loading re-enters the beat, so its lines replay and a timer starts again from full.
class_name StorySave
extends RefCounted


static func write(director: StoryDirector, file_path: String) -> Error:
	var file := FileAccess.open(file_path, FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	file.store_string(JSON.stringify(director.to_save(), "\t"))
	return OK


## False when the file is missing or unreadable, or the director refuses it; then nothing changed.
static func read(director: StoryDirector, file_path: String) -> bool:
	if not FileAccess.file_exists(file_path):
		return false
	var data: Variant = JSON.parse_string(FileAccess.get_file_as_string(file_path))
	return data is Dictionary and director.load_save(data)
```

The save holds the beat id, every variable and the path taken. `load_save()` refuses a save
for another story, a newer save format or a beat that no longer exists; variables added since
the save keep their start value. Version and migrate slots with `save-systems`. Keep the
flowchart in its own file (`FlowchartRecord.save()`), shared by every slot.

### 4. Route tests from the checker

```gdscript
# res://tests/test_routes.gd: one test per ending, from the routes check_beat_graph.py prints
# ("shortest: radio:truth > dock:leave > ..."). A story edit that breaks a route fails here.
extends RefCounted

const STORY := "res://story/night_ferry.beats.json"


## Plays "beat:edge" steps; beats with nothing to decide advance by themselves. Returns the
## beat where the route went off script, or "" when every step was taken.
static func play(director: StoryDirector, steps: Array[String]) -> String:
	director.start()
	for step in steps:
		_settle(director)
		var beat_id := step.get_slice(":", 0)
		var edge := step.get_slice(":", 1)
		if director.beat_id != beat_id:
			return director.beat_id
		if director.beat().has("qte"):
			director.resolve_qte(edge == "success")
		elif not director.choose(edge):
			return beat_id
	_settle(director)
	return ""


static func _settle(director: StoryDirector) -> void:
	while director.beat().has("next") or director.beat().has("branch"):
		var steps_before := director.path.size()
		director.advance()
		if director.path.size() == steps_before:
			return                              # no branch edge matched; the director logged it


func test_truth_and_a_clean_jump_end_together(t) -> void:
	var director := StoryDirector.new(StoryDirector.load_graph(STORY))
	t.equal("", play(director, ["radio:truth", "dock:leave", "boathouse:guess", "jump:success"]), "off route at")
	t.equal("dawn_together", director.beat().get("ending", ""), "ending")


func test_two_clues_and_a_lie_end_alone(t) -> void:
	var director := StoryDirector.new(StoryDirector.load_graph(STORY))
	var route: Array[String] = ["radio:lie", "dock:rope", "dock:prints", "dock:leave", "boathouse:deduce", "jump:success"]
	t.equal("", play(director, route), "off route at")
	t.equal("found_alone", director.beat().get("ending", ""), "ending")


func test_a_failed_jump_after_a_lie_is_lost(t) -> void:
	var director := StoryDirector.new(StoryDirector.load_graph(STORY))
	t.equal("", play(director, ["radio:lie", "dock:leave", "boathouse:guess", "jump:fail"]), "off route at")
	t.equal("lost_at_sea", director.beat().get("ending", ""), "ending")
```

## Gotchas

- **The story stops after a choice** → every option on offer is gated, a `branch` has no edge
  without `if`, or a timer's default is gated. The checker reports it as `stuck` with the
  route; keep one unconditional option or a final unconditional branch edge.
- **A consequence is paid twice** → `set`/`add` placed where a revisit repeats it, such as an
  investigation hub that loops back. Put effects on edges and hide a clue once taken.
- **The checker stops at its state limit** → a loop adds to a counter with no guard, so the
  state space has no end. Gate the looping edge with a flag or a maximum.
- **The timer runs during the pause menu, or a click after the timeout changes the story** →
  the countdown uses wall-clock time, or picks are not closed when time runs out. Count down in
  `_process` (paused with the tree) and ignore picks once resolved; `director.choose()` also
  refuses a choice that is no longer on offer.
- **Holding the button wins a mash QTE** → key repeat counted as presses. React to
  `event.is_action_pressed(action)` (echo is off by default), not to polling.
- **An ending fires twice or a beat is skipped** → `advance()` called synchronously inside a
  `beat_entered` handler re-enters the director. Defer it (`advance.call_deferred()`) or wait
  for the scene to finish.
- **`{"trust": 1} == loaded_vars` is false after a load** → `JSON.parse_string()` returns every
  number as a float, and dictionary equality checks types (`1 == 1.0` is true, `{"k": 1} ==
  {"k": 1.0}` is not). Compare values, not dictionaries; format counters with `%d`.
- **A save loads at the wrong place after a patch** → a released beat was renamed or removed.
  Keep released beat ids (redirect with `next`); when `load_save()` refuses, offer the
  chapter start.
- **The flowchart forgets branches** → it was stored in the save slot or cleared on new game.
  Keep it in its own file and merge each run's path into it.
- **Failing a QTE feels like nothing happened** → the `fail` edge goes where `success` goes
  with no consequence (`qte-no-consequence` warning). Give failure a cost the story reads.
- **Choices feel fake** → flags set and never read (`unread-var` warning) or branches that
  merge with no visible change. Pay every important choice off in a later line or option.
- **Choice percentages are skewed** → reloads and replays count as new choices. Log the first
  pick per run with the run id and whether the timer chose it (`references/flow-design.md`).

## References

- `references/flow-design.md`: read when choosing a branch structure, keeping combinations
  under control, designing a genre element in depth, picking a Godot narrative tool (Ink with
  GodotInk, Yarn Spinner, Dialogic, Dialogue Manager, plain JSON), choice telemetry, or
  localising branching text.
- `references/csharp.md`: read when the project uses C# (a `.csproj` next to `project.godot`):
  Patterns 2-4 in C#, the C# twins of the assets, and the C# traps.
- `assets/story_director.gd`, `timed_choice.gd`, `quick_time_event.gd` and
  `flowchart_record.gd` are copy-ready (C#: `StoryDirector.cs`, `TimedChoice.cs`,
  `QuickTimeEvent.cs`, `FlowchartRecord.cs`); `assets/night_ferry.beats.json` is the example
  story the patterns and tests use.
- `scripts/check_beat_graph.py`: the path walk for step 5; `--help` shows the options.

Related: `visual-novel` (reading conveniences: backlog, skip, auto), `dialogue-systems` (Ink and
Yarn inside a beat), `save-systems` (slots, versioning), `godot-ui-control` and `game-ui-ux`
(choice menus, countdown bars, QTE prompts), `godot-localization` (string tables),
`camera-systems` (cinematic framing), `godot-dev-cycle` (the test runner and gate),
`godot-telemetry` (the event log that choice telemetry writes to).

## Version notes

Last verified: 2026-12-19 on Godot 4.8-stable (.NET build): every pattern and asset runs
headless in `tests/test_interactive_drama.py`, the C# versions in
`tests/test_csharp_interactive_drama.py`, and the checker in `tests/test_check_beat_graph.py`.

- `JSON.parse_string()` returns numbers as floats in 4.8 (checked headless), and
  `JSON.stringify()` writes an int as `2` and a float as `2.0`.
- Tool versions and licences are in `references/flow-design.md` (checked 2026-12-19).
