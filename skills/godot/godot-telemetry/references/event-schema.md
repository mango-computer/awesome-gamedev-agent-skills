# Telemetry event schema, version 1

Contents: [File format](#file-format) · [Envelope](#envelope) · [Versioning rules](#versioning-rules) ·
[Detail levels](#detail-levels) · [Core events](#core-events) · [Performance events](#performance-events) ·
[Errors](#errors) · [Adding events from other skills](#adding-events-from-other-skills) ·
[Reading the logs](#reading-the-logs) · [Example session](#example-session)

This is the contract between the game (`assets/telemetry.gd`, `assets/Telemetry.cs`) and every
tool that reads its logs (`scripts/analyze_telemetry.py`, playtest agents, difficulty tuning,
dashboards). `assets/event-schema.json` is the same contract as a JSON Schema (draft 2020-12).
Both writers produce the same lines; a reader never needs to know which one wrote a file.

## File format

- [JSON Lines](https://jsonlines.org/): UTF-8, one JSON object per line, each line ends with `\n`.
- One file per session: `<directory>/<UTC start, YYYYMMDDTHHMMSSZ>_<first 8 hex of session>.jsonl`.
  The default directory is `user://telemetry`; `-- --telemetry-dir=/abs/path` overrides it.
  Sorting file names sorts sessions by start time.
- Lines are appended in batches. A file whose last line is not `session_end` belongs to a
  session that crashed, was killed, was stopped from the editor, or is still running.
- A reader skips a line that is not valid JSON (a torn last line after a crash) and reports it.

## Envelope

Every line has all of these keys, in this order when written:

| Key | Type | Meaning |
|---|---|---|
| `v` | integer | Schema major version. This document is `1`. |
| `event` | string | Event name, `snake_case`. |
| `seq` | integer | 0-based position in the session. A gap means lines were lost. `(session, seq)` is the unique id of an event, used to drop duplicates after an upload retry. |
| `session` | string | 32 lowercase hex characters, random per launch. Never derived from the device. |
| `run` | string or null | 32 hex, random per run (new game, roguelike run) between `run_start` and `run_end`; null outside a run. |
| `build` | string | `application/config/version`, or `"dev"` when it is empty. Put the commit in it at export time (`1.4.0+3f2a9c1`) so findings point at a build. |
| `ts` | string | Wall clock in UTC, `YYYY-MM-DDTHH:MM:SSZ`. Player clocks are wrong or change; use it to place a session in calendar time, never to order or time events. |
| `t_ms` | integer | Real milliseconds since the session started, from a monotonic clock. Includes pauses and time in the background. |
| `game_ms` | integer | Game milliseconds since the session started: only while the tree is not paused, scaled by `Engine.time_scale`. Durations of play use this. |
| `level` | string or null | Current level id, set between `level_start` and `level_end`. |
| `data` | object | Event fields below. `{}` when there are none. Extra keys are allowed. |

Numbers are JSON numbers. Positions are arrays `[x, y]` or `[x, y, z]` in world units, rounded to
0.1. Values that are not finite (NaN, infinity) are written as `null`.

## Versioning rules

- **Additive changes keep `v`**: a new optional field, a new event, a new value of an open
  string field. Readers ignore keys and events they do not know.
- **Breaking changes increase `v`**: renaming or removing a field, changing a type or unit, or
  changing what an event means. Readers that only know `v: 1` skip lines with a higher `v` and
  say so; they never guess.
- Writers identify themselves in `session_start.data.writer` (`telemetry.gd/1`,
  `Telemetry.cs/1`), so a bug in one writer can be found in old logs.

## Detail levels

Each event has a detail level. The game records events at or below `telemetry/detail`
(default 1):

| Level | Name | Events |
|---|---|---|
| 0 | core | session, run, level, checkpoint, death, progress, errors, app background |
| 1 | standard | economy, hesitation, setting, perf, hitch, and custom events by default |
| 2 | verbose | developer chatter, only in internal builds |

## Core events

`R` = always present, `O` = optional. All `*_ms` fields are integers.

| Event | Detail | `data` fields |
|---|---|---|
| `session_start` | 0 | R `writer`, `platform` (`OS.get_name()`), `engine`, `debug` (bool), `locale` (language code only), `sample_rate`, `detail` |
| `session_end` | 0 | R `reason`: `quit` (the game quit), `window_closed` (a close request came first), `crash` (desktop crash handler); R `events` (lines in the session), `dropped` (lines refused by the size cap), `errors` (errors seen, logged or not) |
| `app_background` | 0 | none. Mobile: the app was suspended; it may be killed without another line. |
| `app_foreground` | 0 | R `background_ms` |
| `run_start` | 0 | O anything the game passes (`mode`, `seed`, `difficulty`) |
| `run_end` | 0 | R `result` (`win`, `lose`, `abandon`, or the game's own), `run_ms` |
| `level_start` | 0 | R `attempt` (1 for the first start of this level in the session); O `retry` (true when the player chose to play it again) |
| `level_end` | 0 | R `result`, `attempt`, `level_ms` (game time in the level), `real_ms`, `deaths` (in this attempt); O `score` |
| `checkpoint` | 0 | R `id`, `level_ms` |
| `death` | 0 | R `cause`, `attempt`, `level_ms`, `since_checkpoint_ms` (game time since the last checkpoint or the level start), `checkpoint` (id or null); O `pos` |
| `progress` | 0 | R `step` (a funnel step id: `tutorial_jump`, `quest_2_accepted`) |
| `economy` | 1 | R `currency`, `delta` (positive = source, negative = sink), `balance` (after the change), `reason` (`pickup`, `shop:sword`) |
| `hesitation` | 1 | R `idle_ms` (nothing pressed, held or moved for this long during play), `level_ms` (when the silence began), `checkpoint` (id or null) |
| `setting` | 1 | R `key`, `value` |

`level_end.result` is one of:

| Value | Meaning |
|---|---|
| `complete` | the level was finished |
| `fail` | the attempt ended in failure (game over, time out) |
| `quit` | the player left the level unfinished (menu, another level) |
| `restart` | the player restarted the level |

A death that respawns the player at a checkpoint does not end the attempt: it is a `death` line
and the attempt goes on. Starting a level while another is active ends the active one with
`restart` (same id) or `quit` (another id). A session that ends inside a level has a non-null
`level` on its `session_end` line: the player quit (or the game crashed) mid-level.

`cause`, `step`, `currency`, `reason` and level ids are stable identifiers chosen by the game,
`lowercase_with_underscores`, optionally namespaced with `:` (`enemy:slime`). Never put
player-typed text in them.

## Performance events

| Event | Detail | `data` fields |
|---|---|---|
| `perf` | 1 | R `window_ms`, `frames`, `fps`, `ft_p50`, `ft_p95`, `ft_p99`, `ft_max` (frame times in ms, nearest-rank percentiles of the window), `ft_worst1` (mean of the slowest 1% of frames, at least one: the frame-time form of "1% low" FPS), `hitches` (frames at or over `telemetry/hitch_ms`, default 50), `hist`; O `mem_mb` (static memory, 0 in release exports), `vram_mb`, `draw_calls`, `nodes` |
| `hitch` | 1 | R `ms` (one frame's wall time); O `compiles` (pipeline compilations during that frame, Godot 4.4+ monitors) |

- A `perf` window covers `telemetry/perf_window_s` seconds (default 10) of frames and never spans
  two levels: starting or ending a level closes the window early.
- Frame time is the wall time between two `_process` calls of the autoload, not `delta`.
- `hist` has 12 integer counts. Bucket `i` counts frames with time `<= edges[i]`, and the last
  bucket counts the slower ones. Edges, in ms:
  `[8.4, 11.2, 16.8, 20.0, 25.0, 33.4, 50.0, 66.8, 100.0, 250.0, 1000.0]`.
  Percentiles cannot be averaged across windows; add the histograms and read the percentile
  from the sum (the analyzer reports the bucket's upper edge).
- At most 5 `hitch` lines are written per window; `perf.hitches` counts all of them.

## Errors

| Event | Detail | `data` fields |
|---|---|---|
| `error` | 0 | R `kind` (`error`, `script`, `shader`), `message` (at most 200 characters, absolute paths replaced by `user://` and `~`), `source` (`res://path.gd:line` when a script frame is known, else the engine file and line); O `function` |

Warnings are not recorded. The same `source` and `message` is logged 3 times per session at
most, and 50 error lines at most; `session_end.errors` counts every error. In release exports
`source` is the engine location unless `debug/settings/gdscript/always_track_call_stacks` is on.

## Adding events from other skills

- Use the envelope unchanged and put everything in `data`.
- Name new events with the owning skill's prefix: `playtest_` (`godot-agent-playtest`),
  `difficulty_` (`adaptive-difficulty`), `experience_` (`player-experience`), `drama_`
  (`interactive-drama`), `fsm_` (`godot-csharp-state-machines`).
  Core names (the tables above) are reserved.
- Record them through the same autoload (`Telemetry.track("difficulty_adjusted", {...})`), so
  they share session, seq, clocks, consent, sampling and flushing.
- Prefer fields that already exist (`level_ms`, `attempt`, `cause`, `pos`) over new names for
  the same idea. Document the event's fields with its skill; propose it here when several
  readers need it.

## Reading the logs

- Group by `session`, order by `seq`. Never sort by `ts`.
- Weight a session by `1 / session_start.data.sample_rate` when estimating totals; rates and
  percentages need no weighting because sampling keeps or drops whole sessions.
- Treat a missing `session_end` as an unclean end. If the last line is `app_background`, the
  mobile OS probably closed the app; otherwise it crashed or was killed.
- Compare builds by `build`, platforms by `session_start.data.platform`.
- Durations of play come from `level_ms`, `run_ms` and `game_ms`; `real_ms` and `t_ms` include
  pause menus and loading.

## Example session

```json
{"v":1,"event":"session_start","seq":0,"session":"a2ec063702778fb23336f57aa4641bfb","run":null,"build":"1.2.0","ts":"2026-12-19T13:33:24Z","t_ms":0,"game_ms":0,"level":null,"data":{"writer":"telemetry.gd/1","platform":"Linux","engine":"4.8-stable (official)","debug":true,"locale":"en","sample_rate":1.0,"detail":1}}
{"v":1,"event":"level_start","seq":1,"session":"a2ec063702778fb23336f57aa4641bfb","run":null,"build":"1.2.0","ts":"2026-12-19T13:33:24Z","t_ms":3,"game_ms":0,"level":"forest_1","data":{"attempt":1}}
{"v":1,"event":"death","seq":2,"session":"a2ec063702778fb23336f57aa4641bfb","run":null,"build":"1.2.0","ts":"2026-12-19T13:33:31Z","t_ms":7310,"game_ms":7300,"level":"forest_1","data":{"cause":"enemy:slime","attempt":1,"level_ms":7300,"since_checkpoint_ms":7300,"checkpoint":null,"pos":[412.3,-96.0]}}
{"v":1,"event":"level_end","seq":3,"session":"a2ec063702778fb23336f57aa4641bfb","run":null,"build":"1.2.0","ts":"2026-12-19T13:34:02Z","t_ms":38021,"game_ms":38000,"level":"forest_1","data":{"result":"complete","attempt":1,"level_ms":38000,"real_ms":38018,"deaths":1}}
{"v":1,"event":"session_end","seq":4,"session":"a2ec063702778fb23336f57aa4641bfb","run":null,"build":"1.2.0","ts":"2026-12-19T13:34:05Z","t_ms":41200,"game_ms":38000,"level":null,"data":{"reason":"quit","events":5,"dropped":0,"errors":0}}
```
