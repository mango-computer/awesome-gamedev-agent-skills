# Player-experience events and proxies

The single list of names that the logger, `PxMetrics`, dashboards, difficulty systems and agent
playtests share. Change a name here and in the code together; the repository test checks that
every event below appears in both the GDScript and the C# code.

Contents: event record · events · session results · segment results · death clusters · survey
results · how reliable each proxy is · integration notes

## Event record

One flat dictionary per event, in the order it was logged:

| Key | Type | Meaning |
|---|---|---|
| `event` | string | Event name from the table below (`PxMetrics.NAME_KEY`). |
| `t` | float | Real seconds since the session started (`PxMetrics.TIME_KEY`). Monotonic; not scaled by `Engine.time_scale`. |
| *fields* | per event | Flat: no nested dictionaries. Numbers may arrive as floats after a JSON round trip. |

Envelope keys a telemetry logger adds (schema version, session or install id, build) are ignored
by `PxMetrics`. If the logger nests the fields (`{"name": ..., "data": {...}}`), flatten each
record and rename its keys to `event` and `t`, or change the two constants. One session per call
to `session()`; `death_clusters()` and `survey()` accept any number of sessions at once.

## Events

| Event | Fields | Sent by | When |
|---|---|---|---|
| `session_start` | `build` | logger | First event of a run. |
| `session_end` | `reason` (`"quit"`) | logger | The window closes. Missing after a crash, Alt+F4 or a mobile OS kill. |
| `attempt_start` | `segment`, `retry` (bool) | segment | An attempt begins. `retry` is true only when the player chose to try again. |
| `attempt_end` | `segment`, `outcome` (`"success"`, `"fail"`, `"abandon"`) | segment | The attempt ends: cleared, failed, or left/restarted. |
| `death` | `segment`, `x`, `y` (3D: `x`, `y`, `z`), `cause` | segment | The player character dies; logged before the `attempt_end` it causes. |
| `hint_used` | `segment`, `kind` | segment | The player opens help or a hint. |
| `pause` | (none) | pause owner | The game pauses (menu, focus loss). |
| `resume` | (none) | pause owner | Play resumes. |
| `idle_start` | `after_s` | `IdleWatch` | `after_s` seconds passed with no input; the idle stretch began `after_s` earlier. |
| `idle_end` | (none) | `IdleWatch` | The next input after `idle_start`. |
| `survey_shown` | `item` + context | `MicroSurvey` | A question opened. Context is what the caller passed (`segment`, `outcome`). |
| `survey_answer` | `item`, `value` (1..`scale`), `scale`, `latency_s` + context | `MicroSurvey` | The player picked a value. |
| `survey_skipped` | `item` + context | `MicroSurvey` | Skip or Back. |
| `survey_opt_out` | `item` + context | `MicroSurvey` | "Don't ask again". Persist the choice in settings. |

Segment ids are stable strings per level, room, encounter or puzzle (`"1-3"`, `"boss_crab"`).
Restarting an attempt without logging `attempt_end` counts the open one as abandoned.

## Session results

`PxMetrics.session(events, par_s, quit_window_s)` in GDScript, `PxMetrics.Session(events, parS,
quitWindowS)` in C#. Defaults: no par times, 60 s quit window.

| GDScript key | C# member | Meaning |
|---|---|---|
| `session_s` | `SessionS` | From `session_start` (or the first event) to `session_end` (or the last event). |
| `paused_s` | `PausedS` | Sum of `pause`→`resume` stretches; an open one ends with the session. |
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
| `hints` | `Hints` | `hint_used` count. |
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

- **Telemetry**: keep these names and fields; add envelope keys freely. A JSONL line parses to a
  dictionary with `JSON.parse_string` (C# `Json.ParseString(...).AsGodotDictionary()`).
- **Adaptive difficulty**: `fail_streak`, `max_fail_streak`, `retries`, `hints` and
  `fails_before_first_hint` can be read live from the session so far. Use them to offer help
  (an assist, a hint, a checkpoint), announce or allow opting out of changes, and never to time
  offers or purchases.
- **Agent playtests**: run the same events through `PxMetrics` and label the report as a bot
  run. A bot's attempts and deaths locate problems; they say nothing about how a person feels.
