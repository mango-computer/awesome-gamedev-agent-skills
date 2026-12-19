# Player-experience events and proxies

The single list of names that the logger, `PxMetrics`, dashboards, difficulty systems and agent
playtests share. Change a name here and in the code together; the repository tests check that
every event below appears in both the GDScript and the C# code, and that every telemetry event
the adapter reads is defined in godot-telemetry's event schema.

Contents: naming rule · event record · events · logging with godot-telemetry · reading
godot-telemetry logs · session results · segment results · death clusters · survey results · how
reliable each proxy is · integration notes

## Naming rule

The shared contract is godot-telemetry's `references/event-schema.md` (schema v1). This skill
follows it with one rule:

- **What the schema already has keeps the schema's event.** Sessions, level attempts
  (`level_start`, `level_end`), deaths, silences (`hesitation`) and app suspension
  (`app_background`, `app_foreground`) are logged through godot-telemetry's API, never again
  under another name.
- **Every event this skill owns is `experience_*`, wherever it appears**: in the telemetry file
  (`Telemetry.track`), in the in-memory log, in `MicroSurvey` and `IdleWatch` signals, in
  `PxMetrics` and in dashboards. No unprefixed player-experience name enters the telemetry stream.
- **`PxMetrics` reads flat records.** `PxMetrics.from_telemetry()` (C# `FromTelemetry`) turns
  telemetry lines into records; the in-memory log of SKILL.md Pattern 1 writes records directly.
  `attempt_start` and `attempt_end` exist only as records: with godot-telemetry they come from
  `level_start` and `level_end`.

## Event record

One flat dictionary per event, in the order it was logged:

| Key | Type | Meaning |
|---|---|---|
| `event` | string | Event name from the table below (`PxMetrics.NAME_KEY`). |
| `t` | float | Real seconds since the session started (`PxMetrics.TIME_KEY`). Monotonic; not scaled by `Engine.time_scale`. |
| *fields* | per event | Flat: no nested dictionaries. Numbers may arrive as floats after a JSON round trip. |

Other keys are ignored. godot-telemetry lines keep their fields under `data` and their time in
`t_ms`: pass them through `from_telemetry()` (below) rather than reading them directly. One
session per call to `session()` (one godot-telemetry file is one session); `death_clusters()` and
`survey()` accept any number of sessions at once.

## Events

| Event | Fields | Sent by | When |
|---|---|---|---|
| `session_start` | `build` | logger | First event of a run. |
| `session_end` | `reason` (`"quit"`; godot-telemetry also `"window_closed"`, `"crash"`) | logger | The logger leaves the tree as the game exits (never on the close request, which the game may cancel). Missing after a crash, a kill or a stop from the editor, or when a mobile OS closes a suspended app. |
| `attempt_start` | `segment`, `retry` (bool) | segment (from `level_start`) | An attempt begins. `retry` is true only when the player chose to try again. |
| `attempt_end` | `segment`, `outcome` (`"success"`, `"fail"`, `"abandon"`) | segment (from `level_end`) | The attempt ends: cleared, failed, or left/restarted. |
| `death` | `segment`, `x`, `y` (3D: `x`, `y`, `z`), `cause` | segment | The player character dies; logged before the `attempt_end` it causes. |
| `experience_hint` | `segment`, `kind` | segment | The player opens help or a hint. |
| `experience_pause` | (none) | pause owner (also from `app_background`) | The game pauses (menu, focus loss). |
| `experience_resume` | (none) | pause owner (also from `app_foreground`) | Play resumes. |
| `experience_idle_start` | `after_s` | `IdleWatch` (also from `hesitation`) | `after_s` seconds passed with no input; the idle stretch began `after_s` earlier. |
| `experience_idle_end` | (none) | `IdleWatch` (also from `hesitation`) | The next input after `experience_idle_start`. |
| `experience_survey_shown` | `item` + context | `MicroSurvey` | A question opened. Context is what the caller passed (`segment`, `outcome`). |
| `experience_survey_answer` | `item`, `value` (1..`scale`), `scale`, `latency_s` + context | `MicroSurvey` | The player picked a value. |
| `experience_survey_skipped` | `item` + context | `MicroSurvey` | Skip or Back. |
| `experience_survey_opt_out` | `item` + context | `MicroSurvey` | "Don't ask again". Persist the choice in settings. |

Segment ids are stable strings per level, room, encounter or puzzle (`"1-3"`, `"boss_crab"`).
Restarting an attempt without logging `attempt_end` counts the open one as abandoned.

## Logging with godot-telemetry

The same hooks, written to the shared telemetry file through the `Telemetry` autoload (C#
`Telemetry.Instance`, method names in PascalCase):

| Hook | In-memory log (SKILL.md Pattern 1) | With godot-telemetry |
|---|---|---|
| Attempt starts | `attempt_start` {`segment`, `retry`} | `Telemetry.start_level(segment, {"retry": chosen})` |
| Player dies | `death` {`segment`, `x`, `y`, `cause`} | `Telemetry.death(cause, position)` |
| Attempt ends | `attempt_end` {`segment`, `outcome`} | `Telemetry.end_level("complete")`, `"fail"` or `"quit"`; starting the same level again writes `"restart"` |
| Hint | `experience_hint` {`segment`, `kind`} | `Telemetry.track("experience_hint", {"kind": kind})` |
| Pause menu | `experience_pause`, `experience_resume` | `Telemetry.track("experience_pause")`, `Telemetry.track("experience_resume")` |
| Survey, idle | connect `observed` to `Px.record` | connect `observed` to `Telemetry.track` (C# a lambda: `(name, fields) => Telemetry.Instance.Track(name, fields)`) |

- The segment is the level id: `start_level` puts it on every line until `end_level`. A survey
  asked after `end_level` passes `segment` in its context, which ends up in `data`.
- `retry` is an extra `data` field on `level_start` (the schema allows extra keys). Without it a
  start right after a `restart` still counts as chosen; one after a `fail` does not.
- `experience_*` lines are recorded at godot-telemetry's standard detail (1, its default); a
  project that records only core events (detail 0) drops them.
- Hesitation and idle answer different questions. godot-telemetry's `hesitation` (default 5 s
  with nothing pressed, held or moved, inside a level) finds where players stop to think or
  search. IdleWatch's idle (default 30 s) finds stretches when the player is away, to take them
  out of active time. Both treat a held key or stick as play. When IdleWatch lines are in the file, `hesitation` lines stay as they are and
  only IdleWatch counts as idle; without them, each hesitation is the idle signal, and
  `idle_ratio` is not comparable with an IdleWatch build.
- `level_ms` and `game_ms` already leave pauses out, but `PxMetrics` works in real time minus
  logged pauses: log the pause menu with `experience_pause`/`experience_resume`.

## Reading godot-telemetry logs

`PxMetrics.from_telemetry(lines, problems)` (C# `FromTelemetry(lines, problems)`) takes the
parsed lines of one or more files in file order and returns records:

| Telemetry line | Record | How |
|---|---|---|
| every schema v1 line | same name unless below | `data` flattened into the record; `t` = `t_ms` / 1000 (real time, like the in-memory log); the envelope's `level` becomes `segment` (a line outside a level keeps `data.segment`); other envelope keys are dropped |
| `session_start` | `session_start` | `build` copied from the envelope |
| `level_start` | `attempt_start` | `retry` = `data.retry` when the game passed it, else true right after a `restart` of the same level |
| `level_end` | `attempt_end` | `outcome` from `result`: `complete` → `success`, `fail` → `fail`, `quit` and `restart` → `abandon`; any other value is kept, and `session()` reports it |
| `death` | `death` | `pos` (`[x, y]` or `[x, y, z]`) → `x`, `y`, `z`; a `null` coordinate is left out |
| `hesitation` | `experience_idle_start` + `experience_idle_end` | both at the line's time (it is written when the silence ends) with `after_s` = `idle_ms` / 1000, so the stretch is backdated; kept as a `hesitation` record instead when the input has `experience_idle_start` lines |
| `app_background`, `app_foreground` | `experience_pause`, `experience_resume` | merged with the game's own `experience_pause`/`experience_resume`: one paused stretch while either holds |
| another schema version, or not an event | none | skipped; one line per skip is appended to `problems` |

Pause and restart state starts over at each new `session` id, so concatenated files stay apart.

## Session results

`PxMetrics.session(events, par_s, quit_window_s)` in GDScript, `PxMetrics.Session(events, parS,
quitWindowS)` in C#. Defaults: no par times, 60 s quit window.

| GDScript key | C# member | Meaning |
|---|---|---|
| `session_s` | `SessionS` | From `session_start` (or the first event) to `session_end` (or the last event). |
| `paused_s` | `PausedS` | Sum of `experience_pause`→`experience_resume` stretches; an open one ends with the session. |
| `idle_s` | `IdleS` | Sum of idle stretches, each backdated by its `after_s`. |
| `active_s` | `ActiveS` | `session_s` minus the union of pause and idle (overlaps counted once). |
| `idle_ratio` | `IdleRatio` | `idle_s / (session_s - paused_s)`; 0 when that is 0. |
| `ended` | `Ended` | A `session_end` was logged. |
| `quit` | `Quit` | `state`, `segment`, `since_last_s` (C# `State`, `Segment`, `SinceLastS`), below. |
| `segments` | `Segments` | Segment id → segment results. |
| `problems` | `Problems` | Data problems: time going backwards, an `attempt_end` without its start, an unknown outcome (counted as abandon). Empty for a clean log. |

`quit.state` is `mid_attempt` when an attempt was still open at the end, `after_success`,
`after_fail` or `after_abandon` when the session ended within `quit_window_s` of that outcome,
and `elsewhere` otherwise (menus, hub, long after the last attempt).

## Segment results

| GDScript key | C# member | Meaning |
|---|---|---|
| `attempts` | `Attempts` | `attempt_start` count. |
| `successes`, `fails`, `abandons` | `Successes`, `Fails`, `Abandons` | Attempts by outcome. |
| `deaths` | `Deaths` | `death` count. |
| `hints` | `Hints` | `experience_hint` count. |
| `retries` | `Retries` | Chosen retries (`retry: true`) before the first clear. |
| `replays` | `Replays` | Attempts started after the segment was cleared. |
| `fail_streak` | `FailStreak` | Fails in a row at the end of the session. |
| `max_fail_streak` | `MaxFailStreak` | Longest run of fails; a success resets it, an abandon does not. |
| `active_s` | `ActiveS` | Seconds inside attempts, minus pause and idle. |
| `attempts_to_first_success` | `AttemptsToFirstSuccess` | Attempts up to and including the first clear; GDScript -1, C# null when never cleared. |
| `time_to_first_success_s` | `TimeToFirstSuccessS` | `active_s` accumulated up to the first clear; -1 / null. |
| `fails_before_first_hint` | `FailsBeforeFirstHint` | Fails logged before the first hint; -1 / null without hints. |
| `par_ratio` | `ParRatio` | `time_to_first_success_s / par_s[segment]`; -1 / null without par or clear. |

## Death clusters

`death_clusters(events, cell_size = 64, min_deaths = 3, axes = ["x", "y"])`; C#
`DeathClusters(events, cellSize, minDeaths, axisX, axisY)`. Deaths without both position fields
are skipped. Each cluster: `segment`, `cell` (Vector2i, floor of position / cell size),
`center` (mean death position), `deaths`, `share` (of that segment's positioned deaths). Sorted
by deaths, then segment and cell. For 3D, pass `["x", "z"]` (C# `"x", "z"`).

## Survey results

`survey(events)`; C# `Survey(events)`. Item id → `shown`, `answered`, `skipped`,
`response_rate` (answered / shown), `median` (-1 / null without answers) and `counts`
(value → answers). No mean: the answers are ordinal.

## How reliable each proxy is

| Proxy | Reliable for | Not evidence of | Strength |
|---|---|---|---|
| Session length, playtime | Predicting who leaves (churn models) | Enjoyment or wellbeing | Strong for churn, weak for experience |
| Deaths and death clusters | Where difficulty or flow problems sit | Frustration or fun | Strong for "where" |
| Hint and help use | Which puzzle or goal stalls players | Whether being stuck was pleasant | Moderate |
| Fail streaks, retries, quick re-deaths | Candidates for frustration, to observe | Frustration itself (players react differently) | Weak to moderate |
| Quit points | Where sessions end | The reason; crashes look the same without `session_end` | Moderate as location |
| Time and attempts to first success, pace vs par | Comparing builds and segments | Comparing players' skill or mood | Not validated: design heuristic |
| Idle share | Long input gaps | Boredom (thinking and waiting look the same) | Not validated: design heuristic |
| Micro-survey single items | Enjoyment (fair test-retest reliability) | Immersion, mastery, challenge (poor reliability) | Moderate for enjoyment |

Sources and full citations are in the evidence reference.

## Integration notes

- **Telemetry**: log with the hooks above and read files with SKILL.md Pattern 5 (C#
  `PxReport.FromFile` in `references/csharp.md`). A new event this skill needs is
  `experience_*`; propose it to godot-telemetry's schema only when several readers need it.
- **Adaptive difficulty**: `fail_streak`, `max_fail_streak`, `retries`, `hints` and
  `fails_before_first_hint` can be read live from the session so far. Use them to offer help
  (an assist, a hint, a checkpoint), announce or allow opting out of changes, and never to time
  offers or purchases.
- **Agent playtests**: run the same events through `PxMetrics` (bot telemetry files through
  `from_telemetry`) and label the report as a bot run. A bot's attempts and deaths locate
  problems; they say nothing about how a person feels.
