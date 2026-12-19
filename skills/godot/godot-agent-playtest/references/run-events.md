# Run events: the playtest log format (version 1)

The one format both harnesses (`playtest_run.gd`, `PlaytestRun.cs`) write and
`scripts/playtest_report.py` reads. It follows `godot-telemetry`'s event contract. Read this when
writing another tool that reads the logs, adding a game event, or merging these logs with
`godot-telemetry`.

Contents: the line · harness events · game events · the probe contract · reading rules ·
the telemetry contract

## The line

One JSON object per line (JSON Lines), UTF-8, flushed after every line so a crash keeps
everything written before it.

```json
{"v":1,"event":"death","seq":12,"run":"random-7","frame":156,"game_ms":2600,"data":{"cause":"spikes","pos":[218.0,181.92],"attempt":1,"level_ms":2600,"since_checkpoint_ms":800,"checkpoint":"144,176"}}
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

Only `run_start.data.ts`, `run_end.data.wall_ms`, `level_end.data.real_ms`,
`playtest_frames.data.frame_ms` and `hitch` events depend on the clock; everything else repeats
exactly for the same seed, build and machine.

## Harness events

| Event | When | `data` |
|---|---|---|
| `run_start` | first line | `schema` ("godot-agent-playtest"), `policy`, `seed`, `scene`, `engine`, `ticks`, `headless`, `input`, `time_limit`, `cell`, `probe` (bool), `ts` (UTC) |
| `playtest_input` | the held actions change | `actions`: sorted list; `[]` releases everything |
| `playtest_sample` | every 30 physics frames | `pos` (or null), `status`, `cells` (distinct cells visited) |
| `playtest_frames` | every second of game time, and at the end | `frame_ms` (each frame since the last `playtest_frames`, ms), `mem_static` (bytes), `objects`, `nodes`, `orphans` |
| `hitch` | a frame at least `--hitch-ms` long | `ms`, `pos` |
| `error` | an engine or script error was logged | `kind` (`error`, `script`, `shader`), `message` (200 characters at most), `source` (`res://path:line` of the innermost project frame when there is one, else the engine file and line), `function` |
| `playtest_stuck` | movement held `--stuck-seconds` without getting `--stuck-radius` away | `pos`, `actions`, `seconds` |
| `playtest_unstuck` | an escape direction took the player a whole `--cell` away | `pos`, `seconds` |
| `playtest_softlock` | eight escape directions, half a second each, all failed | `pos`, `seconds` |
| `playtest_unreachable` | the seeker found no path for one second | `kind`, `from`, `to`, `path_end` |
| `playtest_no_goal` | the seeker got no 2D `player` and `goal` | `kind`, `message` |
| `run_end` | last line of a finished run | `result`, `run_ms` (game time of the run), `reason`, `frames`, `pos`, `cells`, `deaths`, `errors`, `wall_ms` |

`run_end.data.result` is telemetry's run result: `win` (the probe's status became "won"),
`lose` ("lost") or `abandon` (the bot stopped first). `reason` says what ended the run: `won`,
`lost`, `time_limit`, `softlock`, `unreachable`, `no_goal` or `route_end`. A log without
`run_end` is a crash, a hang or a kill.

## Game events

Anything the probe's `game_event` signal sends is logged under its own name, with the
player's position added as `pos` when the game did not send one. To `level_start`,
`checkpoint`, `death` and `level_end` the harness also adds the other fields the telemetry
contract requires, counted from the game's own `level_start` and `checkpoint` events; a field the
game sends is kept as sent.

| Event | Send when | The game sends | The harness adds |
|---|---|---|---|
| `level_start` | a level (re)starts | optional `level` (its id) | `attempt`: 1 for the first start of that `level` in the run |
| `checkpoint` | a checkpoint is reached | `id` | `level_ms` |
| `death` | the player dies or loses a life | `cause` | `attempt`, `level_ms`, `since_checkpoint_ms`, `checkpoint` (id or null) |
| `level_end` | a level ends | `result`: `complete`, `fail`, `quit` or `restart` | `attempt`, `level_ms`, `real_ms` (wall clock), `deaths` (in this attempt) |
| `playtest_near_miss` | the player barely avoided a hazard | nothing required | |

`level_ms` is game time since the last `level_start`; before the first one, the run start
counts as the start of attempt 1. The report reads `death` (`cause`, `pos`), `checkpoint` and
`playtest_near_miss`, and counts every game event as "something happened" for the
quiet-stretch check.

Other names (`pickup`, `door_opened`) are logged as sent. A game event under another telemetry
core name (`progress`, `economy`) carries that event's fields from the contract; the harness
adds nothing to it. Leave the harness names above and the `playtest_` prefix to this skill.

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

## The telemetry contract

`godot-telemetry`'s `references/event-schema.md` is the one event contract of these skills, and
this log follows its event rules: a line with a core name (`run_start`, `run_end`,
`level_start`, `level_end`, `checkpoint`, `death`, `hitch`, `error`) carries every `data` field
the contract requires, plus extra keys such as `pos`, and every event only a bot writes starts
with `playtest_`. A tool that reads `death` or `level_end` from player sessions reads them from
bot runs the same way.

What stays bot-specific:

- **Envelope.** `frame` takes the place of `session`, `build`, `ts`, `t_ms` and `level`; `run`
  is a readable run id, not 32 hex characters. `v` versions this format, which
  `run_start.data.schema` names.
- **Game time.** `game_ms` is physics frames over ticks per second. Telemetry's game time
  stops while the tree is paused and follows `Engine.time_scale`; the two agree while the bot
  never pauses and the time scale is 1.
- **Frame times.** `playtest_frames` lists every frame time each second, where telemetry's
  `perf` summarizes 10-second windows; the report computes the percentiles. `hitch` lines are
  not capped per window, and every error is logged with paths as the engine wrote them, since
  bot logs stay on the machine that ran them.
- **Positions** are rounded to 0.01 instead of 0.1, fine enough to compare replays.

A game that reports through the telemetry autoload can send the same events to the probe with
the game's own fields (`cause`, `id`, `result`): each stream then has every event once, under
the same name and with the same fields.
