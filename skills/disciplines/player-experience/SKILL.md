---
name: player-experience
description: >
  Player experience (PX) design and measurement, engine-neutral with Godot 4.8 GDScript and C#
  code: a checklist for competence, autonomy, fairness and onboarding, behavioural proxies from an
  event stream (attempts and time to first success, voluntary retries, quit points, death clusters,
  hint use, idle, pace) and a skippable in-game micro-survey. Use when asking why players quit or
  rage, whether a level feels unfair, what to log in a playtest, which questionnaire to use (PENS,
  GEQ, PXI, BANGS) or whether a reward loop is a dark pattern. Not for juice (`game-feel`), HUD
  layout (`game-ui-ux`), level layout and pacing (`level-design`), the event logger itself
  (`godot-telemetry`) or runtime difficulty tuning (`adaptive-difficulty`).
---

# Player experience

Players keep playing when they feel capable, free to choose and connected, and when failure
teaches instead of punishing. This skill turns that into design checks and into numbers a game
can log: what happened (telemetry) next to how it felt (one short question at a natural break).
A behavioural proxy is never a mood. A death cluster shows *where* players die, not whether they
enjoyed it, so every proxy that drives a decision is paired with a self-report. Code targets
Godot 4.8 (GDScript here, C# in `references/csharp.md`); the principles hold in any engine.

## When to use

- Designing or reviewing onboarding, failure and retry loops, hints, rewards or session endings.
- Deciding what to log in a playtest or a release, and how to read it afterwards.
- Players quit at one spot, call a section unfair, or "the numbers look fine" but reviews do not.
- Choosing a questionnaire for a playtest, or adding an in-game question.
- Checking a reward, streak or shop design against dark patterns and current rules.

**Not this skill:** feedback juice (`game-feel`), HUD and menu layout (`game-ui-ux`, widgets in
`godot-ui-control`), room layout, gating and intensity curves (`level-design`), the logger,
JSONL schema, consent screen and upload (`godot-telemetry`), changing difficulty at runtime from
these signals (`adaptive-difficulty`), remapping and input accessibility (`input-systems`).

## Workflow

1. **Name the question first.** "Is 1-3 too hard?" needs attempts, deaths and a fairness item;
   "do players understand the grapple?" needs time to first success and hint use. Log what that
   question needs, nothing personal, and nothing "just in case".
2. **Run the design checklist** below on the feature. Fix what it finds before measuring; data
   cannot rescue an unreadable failure.
3. **Instrument the events** in `references/signals.md` (Pattern 1). Segment ids are the unit of
   analysis: a level, room, encounter or puzzle. Keep them stable across builds. With
   `godot-telemetry`, log through it: its own events where its schema has one (levels, deaths),
   `experience_*` for the rest (the naming rule in `references/signals.md`).
4. **Add one question at a natural break** (Pattern 3) for the construct you are deciding on.
   Use a validated questionnaire in a lab playtest instead when you need the whole picture
   (`references/evidence.md` compares PENS, BANGS, PXI, miniPXI, GEQ, flow scales and UPEQ).
5. **Compute the proxies** with `assets/px_metrics.gd` (`PxMetrics.session`,
   `death_clusters`, `survey`; `from_telemetry` first for `godot-telemetry` files, Pattern 5) and
   read them with the table below.
6. **Check it runs**: a GDScript test (Pattern 2) plays a scripted session through the real
   hooks and asserts the proxies; it passes with godot-dev-cycle's test runner
   (`godot --headless --path . --script res://tests/test_runner.gd`, "Results: N passed, 0
   failed"). Then play one session yourself and read the report: `problems` must be empty.
   Whether a change made the game *feel* better needs people; say so, and say how many.

## Design checklist

Each line names the construct it serves; the evidence and its strength are in
`references/evidence.md`.

- **Competence.** The player can see why they failed (cause on screen, telegraphed threat).
  A first success comes early and is clearly marked. Each new skill is taught where failure is
  cheap before it is tested under pressure (`level-design`).
- **Autonomy.** Real choices with visible consequences; optional content and routes; difficulty
  and assist options available at any time without shaming or locked rewards.
- **Relatedness.** In multiplayer, cooperation with shared goals and interdependence; no social
  pressure mechanics (invite-to-progress, guilt messages).
- **Challenge.** Do not assume one ideal difficulty or a 50 % success rate. Easier versions got
  more voluntary play in large experiments; in two commercial games harder levels went with less
  quitting, but sharp early spikes did not. Let players choose, and measure.
- **Curiosity.** Show the edges of what is unknown (a locked door, a silhouette, a "?" on the
  map) that the player can close by playing.
- **Learnability.** Tutorials pay off in complex or unconventional games and barely matter in
  simple ones; test before building a long one. Keep them skippable, and every control prompt
  matches the device in use (`input-systems`).
- **Feedback.** Every action answers at once with sound and motion; medium juice beat both none
  and extreme in a large experiment (`game-feel`). Every state the player must act on is readable
  without colour alone (`game-ui-ux`).
- **Fairness.** Players judge shown odds by feel, not arithmetic (a practitioner finding, so
  playtest it): keep consequential randomness visible and bounded. The game never punishes by a
  rule the player could not know.
- **Failure.** Retry is fast and cheap, the loss is proportional, and the next attempt starts
  where the learning happened (checkpoints).
- **Accessibility.** Remapping, subtitles, scalable text, reduce-motion, assists and difficulty
  that changes at any time without losing progress make feeling capable possible for more
  players; treat them as part of competence, not an extra.
- **Endings.** Sessions can end at natural stopping points without losing anything. Nothing
  punishes the player for leaving or for not coming back on a schedule.

## Construct → signal → reading

The event and result names are in `references/signals.md`; keep them identical across tools.

| Construct | Behavioural signal | How to compute | How to read it | Pair with |
|---|---|---|---|---|
| Competence, learnability | Attempts and active seconds to the first clear | `attempts_to_first_success`, `time_to_first_success_s`, `par_ratio` | Far over par: unclear goal or a spike. Far under: maybe trivial. | "How capable did you feel?" |
| Productive failure vs frustration | Fails in a row, chosen retries, what follows a fail | `max_fail_streak`, `retries`, `quit.state == "after_fail"` | Many fails, retries, then a clear: productive. A streak that ends the session: a frustration candidate. | "How fair did that feel?" |
| Where difficulty sits | Deaths per grid cell, over many sessions | `death_clusters(events, cell, min)` | Where players die, never why. Needs enough sessions per cell. | A question at the next break |
| Confusion | Help or hint requests | `hints`, `fails_before_first_hint` | Hint before any fail: the goal is unclear. After many fails: stuck. | "Did you know what to do?" |
| Engagement | Idle share and active time | `idle_ratio`, `active_s`, `session_s` | Idle in a puzzle can be thinking. Long sessions are not wellbeing. | "How much did you enjoy that?" |
| Intrinsic interest, mastery | Coming back to cleared content | `replays` | Meaningful only when the replay pays nothing; with rewards it may be grinding. | Interview |
| Pace | Time to first clear against the designer's par | `par_ratio` | A ratio, not a grade; compare builds, not players. | |
| How sessions end | State at the last event | `quit.state`: `after_success`, `after_fail`, `after_abandon`, `mid_attempt`, `elsewhere` | Many `after_fail` and `mid_attempt` quits at one segment: look there first. | |
| Self-report | Micro-survey answers | `survey()`: `median`, `counts`, `response_rate` | Ordinal: compare medians and distributions, not means. Falling response rate: the prompt annoys. | |

Read proxies as questions to ask, compare them between builds or segments rather than between
players, and report the number of sessions behind every figure.

## Patterns

### 1. Log the events

An in-memory log for prototypes, tests and games without `godot-telemetry`; it writes the
records `PxMetrics` reads. A game that ships with `godot-telemetry` calls its API instead
(`Telemetry.start_level(id)`, `death(cause, pos)`, `end_level(result)`, and
`Telemetry.track(name, data)` for `experience_*` events; the hook table is in
`references/signals.md`) and reads its files with Pattern 5. Every event this skill
owns is named `experience_*` in both, so the name in the telemetry file is the name in reports.

```gdscript
# px_log.gd, autoloaded as "Px" (Godot 4.8). Events: {"event": name, "t": seconds, ...fields}.
extends Node

var events: Array[Dictionary] = []
var _start_us := Time.get_ticks_usec()


func _ready() -> void:
    record("session_start", {"build": str(ProjectSettings.get_setting("application/config/version", ""))})


func record(event: String, fields := {}) -> void:
    var entry := fields.duplicate()
    entry[PxMetrics.NAME_KEY] = event
    entry[PxMetrics.TIME_KEY] = (Time.get_ticks_usec() - _start_us) / 1_000_000.0
    events.append(entry)


# On leaving the tree, never on NOTIFICATION_WM_CLOSE_REQUEST: the game may still cancel the quit.
func _exit_tree() -> void:
    record("session_end", {"reason": "quit"})
```

Each segment logs its attempts. A death is logged where it happened, and the attempt it ends is
logged right after it.

```gdscript
# level.gd: the hooks one segment (a level, room, encounter or puzzle) needs.
extends Node2D

@export var segment_id := "1-1"


func start_attempt(chosen_retry := false) -> void:
    # true only when the player chose to try again; an automatic restart passes false
    Px.record("attempt_start", {"segment": segment_id, "retry": chosen_retry})


func player_died(where: Vector2, cause: String) -> void:
    Px.record("death", {"segment": segment_id, "x": where.x, "y": where.y, "cause": cause})
    Px.record("attempt_end", {"segment": segment_id, "outcome": "fail"})


func goal_reached() -> void:
    Px.record("attempt_end", {"segment": segment_id, "outcome": "success"})


func restart_pressed() -> void:
    Px.record("attempt_end", {"segment": segment_id, "outcome": "abandon"})
    start_attempt(true)


func hint_opened(kind: String) -> void:
    Px.record("experience_hint", {"segment": segment_id, "kind": kind})
```

### 2. Read the proxies in a test

This test is the runnable check: it plays a session through the real hooks and asserts what the
report will say. Copy `assets/px_metrics.gd` into the project first.

```gdscript
# tests/test_px_level.gd, run by godot-dev-cycle's test runner.
extends RefCounted


func test_two_fails_then_a_clear(t) -> void:
    var first := Px.events.size()
    var level: Node = load("res://level.gd").new()
    t.scratch.add_child(level)
    level.start_attempt()
    level.player_died(Vector2(130, 40), "spikes")
    level.start_attempt(true)
    level.hint_opened("arrow")
    level.player_died(Vector2(140, 50), "spikes")
    level.start_attempt(true)
    level.goal_reached()
    var events := Px.events.slice(first)
    var report := PxMetrics.session(events, {"1-1": 90.0})
    var s: Dictionary = report.segments["1-1"]
    t.equal([3, 2, 2, 1], [s.attempts, s.fails, s.retries, s.fails_before_first_hint], "attempts, fails, retries, hint")
    t.equal(3, s.attempts_to_first_success, "cleared on the third try")
    t.equal([], report.problems, "every attempt_end has its attempt_start")
    t.equal(1, PxMetrics.death_clusters(events, 64.0, 2).size(), "both deaths share one 64 px cell")
```

### 3. Ask one question at a natural break

`assets/micro_survey.gd` (`MicroSurvey`) builds its own buttons, keeps its own limits (a gap
between prompts, a cap per session, sampling, a lasting opt-out) and logs
`experience_survey_shown`, `experience_survey_answer`, `experience_survey_skipped` and
`experience_survey_opt_out` through `observed`; connect it to `Px.record` or `Telemetry.track`
(the context goes into the line's `data`). Its buttons stay disabled for
`arm_delay_s` and focus lands on Skip, so a player mashing confirm through the results screen
cannot answer by accident.

```gdscript
# results_screen.gd: one question after a clear or a game over, never during play.
extends Control

const FAIR := {"id": "fair", "text": "How fair did that feel?", "low": "Unfair", "high": "Fair"}

@onready var survey: MicroSurvey = $MicroSurvey


func _ready() -> void:
    survey.observed.connect(Px.record)


func show_results(segment_id: String, outcome: String) -> void:
    show()
    if survey.ask(FAIR, {"segment": segment_id, "outcome": outcome}):
        await survey.closed
    $Continue.grab_focus()
```

Ask about the moment just played, one construct per item, with labelled ends. Enjoyment is the
single item with acceptable test-retest reliability; fairness or clarity items ("Did you know
what to do?") are design probes, not validated measures. Single items for immersion or mastery
are unreliable; use a full scale in a lab session. Styling the prompt as part of the results
screen, rather than an overlay form, kept presence and enjoyment higher in one study.

### 4. Pause and idle

`assets/idle_watch.gd` (`IdleWatch`) logs `experience_idle_start` after `idle_after_s` without
input and `experience_idle_end` on the next input. It treats held keys and held sticks as play,
ignores stick drift inside `stick_deadzone`, stops while the tree is paused and while
`suspended` is set (cutscenes, loading). `godot-telemetry`'s `hesitation` line is a shorter
signal (5 s of silence in a level: lost or thinking); `from_telemetry` reads it as idle only
when the file has no IdleWatch lines, so silence is never counted twice.

```gdscript
# game.gd: the gameplay scene owns the pause toggle and the idle watch.
extends Node

@onready var idle_watch: IdleWatch = $IdleWatch


func _ready() -> void:
    idle_watch.observed.connect(Px.record)


func set_paused(paused: bool) -> void:
    if paused == get_tree().paused:
        return
    get_tree().paused = paused
    Px.record("experience_pause" if paused else "experience_resume")
```

### 5. Read a telemetry log

A `godot-telemetry` session file (one per launch, schema v1) gives the same report once
`from_telemetry` has turned its lines into records: levels become segments and attempts, death
positions become `x`/`y`, a hesitation becomes an idle stretch and an app background a pause.
It also skips lines it cannot read (a torn last line after a crash, a newer schema version) and
says so in `problems`.

```gdscript
# px_report.gd: the proxies of one godot-telemetry session file (schema v1).
extends RefCounted


static func from_file(path: String, par_s := {}) -> Dictionary:
    var lines := []
    for text in FileAccess.get_file_as_string(path).split("\n", false):
        var json := JSON.new()
        # A line that does not parse is passed as null; from_telemetry reports it.
        lines.append(json.data if json.parse(text) == OK else null)
    var problems := []
    var report := PxMetrics.session(PxMetrics.from_telemetry(lines, problems), par_s)
    report.problems.append_array(problems)
    return report
```

Call it from a test or an editor tool with a file from `user://telemetry` or from the folder a
playtest passed with `--telemetry-dir`. For `death_clusters` and `survey` over many sessions,
append every file's records into one array.

## Ethical limits

These are design rules, not suggestions; the sources are in `references/evidence.md`.

- **Do not optimise for time played.** Large telemetry-plus-survey studies find playtime has
  little to do with wellbeing, while motivation does. A target like "raise session length"
  rewards compulsion as much as fun.
- **No paid randomness for children, and disclosed odds for everyone.** Apple's App Store rule
  3.1.1 requires odds before purchase; the FTC's 2025 HoYoverse order required odds, real-money
  prices and parental consent under 16; PEGI rates paid random items 16+ since June 2026.
- **Do not punish absence.** Expiring rewards, lost streaks and "come back or lose it" timers
  exploit loss aversion; PEGI now raises the age rating for them. If streaks exist, let a missed
  day be repaired.
- **Review against known dark patterns**: grinding and playing by appointment (time), pay to
  skip and pay to win (money), social pyramid schemes (social capital), confusing purchase
  buttons, hidden refunds. The FTC's 2022 Epic case was about these, not loot boxes.
- **Collect the minimum.** No names, emails, free text or precise location in PX events; a
  random install id is enough. Consent, age and storage rules belong to `godot-telemetry`.
- **Never segment vulnerable players for pressure.** Proxies that find a struggling player are
  for offering help (a hint, an assist), not for timing an offer.
- **Surveys are optional**: skippable, capped, never mid-action, and "Don't ask again" is
  remembered.

## Gotchas

- **A heatmap read as frustration.** Deaths, hints and idle say where and how often, not how it
  felt. Pair every decision-driving proxy with a self-report item and an observed session.
- **Retries inflated by auto-restart.** A game that restarts the attempt on death logs
  `retry = false`; only a chosen restart counts. In auto-restart games read `quit.state` and
  `max_fail_streak` instead of `retries`.
- **Idle reported during play**: a held key or a held stick sends no new events, and a worn stick
  sends motion forever. `IdleWatch` polls `Input.is_anything_pressed()`, tracks sticks held past
  the deadzone and ignores drift below it. Puzzle players thinking also look idle: raise
  `idle_after_s` there.
- **Idle counted in pause menus or cutscenes.** Pause with `get_tree().paused` (the watch stops)
  and set `suspended` for cutscenes; log `experience_pause`/`experience_resume` so the report
  subtracts them.
- **Hesitation read as absence.** `godot-telemetry`'s `hesitation` (5 s by default) marks a
  player stopping to think or search; IdleWatch (30 s) marks a player who is away. Both treat a
  held key or stick as play. Compare
  `idle_ratio` only between builds with the same source and threshold.
- **Unprefixed names in the telemetry file.** `Telemetry.track("hint_used")` is a name no reader
  knows; anything this skill owns is `experience_*` (the naming rule in `references/signals.md`).
  A project that records only core telemetry events (detail 0) drops `experience_*` lines.
- **Events sorted by timestamp.** A death and its `attempt_end` share a stamp and can swap. Keep
  log order; `PxMetrics` reports a timestamp that goes backwards as a problem.
- **No `session_end`.** A crash, a killed process (a stop from the editor) or a mobile OS closing
  a suspended app never logs it. The report then ends at the last event with `ended = false`; do
  not read those quits as choices. Log it on leaving the tree, not on the close request, which
  the game may still cancel.
- **A mashed confirm answers the survey.** Arm the buttons late and focus Skip (MicroSurvey does
  both); never pre-focus a value, which records answers nobody gave.
- **Survey fatigue.** Prompts after every level train players to skip. Cap per session, keep a
  gap, sample when many players hit the same break, and watch `response_rate`.
- **Averaging Likert answers.** They are ordinal: report medians and counts, compare
  distributions between builds, prefer "which of these two was more fun?" when you can.
- **Treating the GEQ as validated.** Its 7-factor structure was not supported in independent
  validation; prefer PXI, miniPXI or BANGS (licences and caveats in `references/evidence.md`).
- **Paying per administration by surprise.** FSS-2 and DFS-2 flow scales are licensed per use;
  the Flow Short Scale is CC BY-SA. PENS needs permission for commercial use.
- **Player "types" as segments.** Bartle's types were never validated, and motivation surveys
  find independent, continuous dimensions. Segment by behaviour and answers, not by type.
- **Death clusters from a handful of sessions.** A cell with 3 deaths from 2 players is noise.
  Report sessions per segment and raise `min_deaths` with the sample.
- **Segment ids that drift.** Renaming "1-3" or moving its checkpoint silently breaks build
  comparisons. Version the segment list with the build and log `build` at `session_start`.

## References

- `references/signals.md`: read when wiring events, writing a dashboard or aligning with
  `godot-telemetry`, `adaptive-difficulty` or an agent playtest: the naming rule, every event,
  the `godot-telemetry` hooks and how its lines map to records, every result key, formula and
  how reliable each proxy is.
- `references/evidence.md`: read when choosing a questionnaire, defending a design decision or
  checking a monetisation idea: constructs, instruments with length and licence, reward ethics,
  rules and motivation models, each with its evidence strength and source.
- `references/csharp.md`: read when the project uses C# (a `.csproj` next to `project.godot`):
  the patterns above and the C# twins of the assets (`assets/PxMetrics.cs`,
  `assets/MicroSurvey.cs`, `assets/IdleWatch.cs`).
- `assets/px_metrics.gd`, `assets/micro_survey.gd`, `assets/idle_watch.gd`: copy-ready
  GDScript (Godot 4.8).

## Related skills

- `game-feel`: the feedback that makes success and failure readable.
- `level-design`: teaching order, rest beats and the pacing curve the proxies check.
- `game-ui-ux`, `godot-ui-control`: the survey and results screen layout, focus and scaling.
- `input-systems`: remapping, prompts per device and input accessibility.
- `godot-telemetry`: the JSONL logger, consent and upload these events go through; its event
  schema (v1) is the contract `from_telemetry` reads.
- `adaptive-difficulty`: acting on these signals at runtime, inside the limits above.
- `godot-dev-cycle`: the test runner used by Pattern 2.

## Version notes

Last verified 2026-12-19.

- Godot 4.8: every GDScript block and asset is tested headless in
  `tests/test_player_experience.py`; the C# versions in `tests/test_csharp_player_experience.py`
  on the 4.8 .NET editor with .NET 10.
- `godot-telemetry` event schema v1: `from_telemetry` is tested on the schema's example session
  and on a longer session with a restart, a hesitation and a pause during an app background.
- Godot 4.8: `Dictionary.get_or_add()` (4.3+), `Input.is_anything_pressed()`,
  `SceneTree.create_timer(time_sec, process_always, process_in_physics, ignore_time_scale)`.
- PEGI criteria changed in June 2026 (paid random items 16+, pressure-to-play and
  absence-penalty descriptors): https://pegi.info/what-do-the-labels-mean
- Apple App Store Review Guideline 3.1.1, loot box odds before purchase:
  https://developer.apple.com/app-store/review/guidelines/
- FTC orders: Epic Games, 19 December 2022; HoYoverse, 17 January 2025 (https://www.ftc.gov).
- UK DCMS published its evaluation of the loot box industry principles on 4 December 2026 and
  did not rule out legislation.
