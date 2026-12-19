# Run events: the playtest log format (version 1)

The one format both harnesses (`playtest_run.gd`, `PlaytestRun.cs`) write and
`scripts/playtest_report.py` reads. Read this when writing another tool that reads the logs,
adding a game event, or merging these logs with `godot-telemetry`.

Contents: the line · harness events · game events · the probe contract · reading rules ·
aligning with godot-telemetry

## The line

One JSON object per line (JSON Lines), UTF-8, flushed after every line so a crash keeps
everything written before it.

```json
{"v":1,"event":"death","seq":12,"run":"random-7","frame":156,"game_ms":2600,"data":{"cause":"spikes","pos":[218.0,181.92]}}
```

| Key | Type | Meaning |
|---|---|---|
| `v` | int | Log format version. Readers refuse a version they do not know. |
| `event` | string | Event name (below). |
| `seq` | int | 0, 1, 2... per run. A gap means lost lines. |
| `run` | string | Run id: `--run`, or `<policy>-<seed>`. |
| `frame` | int | Physics frames since the bot started. |
| `game_ms` | int | `frame * 1000 / physics_ticks_per_second`, truncated. Game time, not wall time. |
| `data` | object | The event's fields. Vectors are lists rounded to 0.01 (`[x, y]` or `[x, y, z]`). |

Only `run_start.data.ts`, `run_end.data.wall_ms`, `perf.data.frame_ms` and `hitch` events
depend on the clock; everything else repeats exactly for the same seed, build and machine.

## Harness events

| Event | When | `data` |
|---|---|---|
| `run_start` | first line | `schema` ("godot-agent-playtest"), `policy`, `seed`, `scene`, `engine`, `ticks`, `headless`, `input`, `time_limit`, `cell`, `probe` (bool), `ts` (UTC) |
| `input` | the held actions change | `actions`: sorted list; `[]` releases everything |
| `sample` | every 30 physics frames | `pos` (or null), `status`, `cells` (distinct cells visited) |
| `perf` | every second of game time, and at the end | `frame_ms` (each frame since the last `perf`, ms), `mem_static` (bytes), `objects`, `nodes`, `orphans` |
| `hitch` | a frame at least `--hitch-ms` long | `ms`, `pos` |
| `error` | an engine or script error was logged | `message`, `file`, `line`, `kind` (`error`, `script`, `shader`) |
| `stuck` | movement held `--stuck-seconds` without getting `--stuck-radius` away | `pos`, `actions`, `seconds` |
| `unstuck` | an escape direction took the player a whole `--cell` away | `pos`, `seconds` |
| `softlock` | eight escape directions, half a second each, all failed | `pos`, `seconds` |
| `unreachable` | the seeker found no path for one second | `kind`, `from`, `to`, `path_end` |
| `no_goal` | the seeker got no 2D `player` and `goal` | `kind`, `message` |
| `run_end` | last line of a finished run | `result`, `frames`, `pos`, `cells`, `deaths`, `errors`, `wall_ms` |

`run_end.data.result` is `complete` (probe status "won"), `fail` ("lost"), `time_limit`,
`softlock`, `unreachable`, `no_goal` or `route_end`. A log without `run_end` is a crash, a hang
or a kill.

## Game events

Anything the probe's `game_event` signal sends is logged under its own name, with the
player's position added as `pos` when the game did not send one. The report reads these:

| Event | Send when | Fields the report uses |
|---|---|---|
| `death` | the player dies or loses a life | `cause`, `pos` |
| `checkpoint` | a checkpoint is reached | `id` |
| `level_start` | a level (re)starts | `attempt` if you count them |
| `level_end` | a level ends | `result`: `complete` or `fail` |
| `near_miss` | the player barely avoided a hazard | `pos` |

Other names (`pickup`, `progress`, `economy`) are logged and count as "something happened" for
the quiet-stretch check. Avoid the harness names above for game events.

## The probe contract

A node in group `playtest_probe` with:

- `observe()` (C#: `Observe()`) returning a dictionary: `player` (Vector2 or Vector3, or
  null), `goal` (Vector2 for the seeker, optional), `status` (`playing`, `won`, `lost`). Other
  keys are ignored.
- A signal `game_event(event_name: String, data: Dictionary)` (C#: `GameEvent`).

Without a probe the harness reads `global_position` of the first node in group `player`, and
`run_start.data.probe` is false.

## Reading rules

- Group by `run`; order by `seq`.
- Skip a last line that does not parse: the process died while writing it.
- Treat unknown events and unknown `data` keys as additions, not errors.
- Compare runs by `(event, frame, data)` without the clock-dependent fields listed above.

## Aligning with godot-telemetry

`godot-telemetry` (built in parallel; schema 1 in its `references/event-schema.md`, read as
drafted on 2026-12-19) records the same kind of events from real players. This format already
uses its key names (`v`, `event`, `seq`, `run`, `game_ms`, `data`), its `[x, y]` positions and
its event names where the meaning is the same (`run_start`, `run_end` with `data.result`,
`death` with `cause` and `pos`, `checkpoint` with `id`, `level_start`, `level_end` with
`result`, `error`, `hitch`, `perf`). To unify at integration:

1. **Envelope.** Telemetry lines always carry `session`, `build`, `ts`, `t_ms` and `level`;
   playtest lines carry `frame` instead. Either make those optional for bot runs or fill them
   (`session` = run id, `build` from `application/config/version`, `t_ms` from the wall clock).
2. **Two meanings of `v`.** Both are 1 but version different formats. Name the format in
   the start event (`run_start.data.schema` here, `session_start.data.writer` there) and keep it.
3. **`game_ms`.** Telemetry stops it while the tree is paused and scales it by
   `Engine.time_scale`; here it is physics frames over ticks. Equal when the bot never pauses
   and the time scale is 1.
4. **`perf`.** Telemetry writes window summaries (`ft_p50`, `ft_p95`, `ft_p99`, `ft_max`,
   `ft_worst1`, `hitches`, `hist`) every 10 s; this harness writes every frame time
   (`frame_ms`) every second. Let the bot add the summary fields, and let the report read
   either form (sum the histograms when only those exist).
5. **`error`.** Telemetry uses `source` (`res://path.gd:12`) and caps `message` at 200
   characters; this harness uses `file` and `line`. Move to `source`.
6. **Event names.** Telemetry reserves its core names and asks other skills to prefix new ones
   (`playtest_`). The bot-only events (`input`, `sample`, `stuck`, `unstuck`, `softlock`,
   `unreachable`, `no_goal`) would become `playtest_input` and so on if both streams ever share
   one file; the report would need the same rename.
7. **Positions.** Telemetry rounds to 0.1, this harness to 0.01 (fine enough to compare replays).
8. **One source of game events.** A game with the telemetry autoload can report through it and
   forward the same events to the probe, so each event is written once and both tools see it.
