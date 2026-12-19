# Signals and events

The names the director reads (signals) and writes (events), and how its events join the
`godot-telemetry` stream, so telemetry readers and player-experience proxies use the same
words. Read it when deciding what an attempt reports, scoring it, or sending `event_logged` to
telemetry. Event version 1, 2026-12-19, for telemetry schema 1 (`godot-telemetry`'s
`references/event-schema.md`).

Contents: attempts · signals · scoring · events · into the telemetry stream · example lines ·
proxies · reading a session

## Attempts

An attempt is the smallest unit the player retries: an encounter, a room, a lap, a puzzle, a
checkpoint-to-checkpoint segment. Report each attempt once, when it ends, with
`record_attempt(cleared, damage_taken_ratio, signals)`. A quit or a reload in the middle is an
attempt that ended uncleared, with `quit_mid_attempt: true`.

## Signals

Keys in the `signals` dictionary, snake_case, values as String, number or bool.

| Signal | Type and unit | Meaning | Used by the template |
|---|---|---|---|
| `cleared` | bool | the attempt's goal was met | score (always present) |
| `damage_taken_ratio` | float 0-1 | damage taken / max health over the attempt | score, through `damage_weight` (always present) |
| `deaths` | int | deaths in the attempt, for games with lives or respawns inside it, as in telemetry's `level_end` | log only |
| `retries` | int | earlier attempts at this same attempt id | log only |
| `attempt_id` | String | stable id of the encounter or segment, such as `forest_1:bridge`; telemetry's id rules apply (`lowercase_with_underscores`, `:` before a namespace, never text the player typed) | log only |
| `duration_ms` | int, ms of play | game time the attempt took, on the director's clock (`level_ms` is the same idea for a whole level) | log only |
| `accuracy` | float 0-1 | hits / shots | log only |
| `near_misses` | int | hazards or attacks avoided by a small margin the game defines | log only |
| `hints_used` | int | hints shown or taken | log only |
| `assists` | String, comma-separated | assist options switched on, such as `game_speed_80,invincible` | log only |
| `quit_mid_attempt` | bool | the player quit or reloaded before it ended | log only |

"Log only" signals are candidates. Promote one into the score only after play data shows it
predicts quitting or a failed next attempt; until then it adds noise to the estimate.

## Scoring

```text
score = cleared ? 1 - damage_weight * clamp(damage_taken_ratio, 0, 1) : 0
```

A clean clear is 1, a failure 0. With `damage_weight` 0.5 a clear at one hit point left scores
about 0.5. `target_success` is then a target mean score, not a strict clear rate; set
`damage_weight` to 0 to make it a clear rate.

## Events

Every event is a flat dictionary with String keys: `event` is its name and the other keys are
its fields. The director's `level` property is logged as `difficulty` (and as `from` and `to`
in a change), because `level` in the telemetry envelope is the level id. These fields are on
every event:

| Field | Type | Meaning |
|---|---|---|
| `event` | String | `difficulty_attempt`, `difficulty_adjusted` or `difficulty_assist_offered`; in telemetry, the envelope's `event` |
| `profile` | String | the `DifficultyProfile.id` in use, often the same as the level id |
| `play_ms` | int, ms | the director's clock (its `play_time` property, in seconds) as integer milliseconds: unpaused play it has counted; its cooldown between changes is measured on it |

`difficulty_attempt`, one per `record_attempt()`:

| Field | Type | Meaning |
|---|---|---|
| `difficulty` | float 0-1 | the difficulty the attempt was played at |
| `outcome` | float 0-1 | the score above |
| `expected` | float 0-1 | the success the estimate predicted before the attempt |
| `skill`, `uncertainty` | float | the estimate after the attempt |
| `signals` | dictionary | the signals above, as reported |

`difficulty_adjusted`, one per difficulty change and one per `use_profile()`:

| Field | Type | Meaning |
|---|---|---|
| `reason` | String | `too_easy` (raised), `too_hard` (lowered) or `profile` (a new level's profile) |
| `from`, `to` | float 0-1 | difficulty before and after |
| `skill`, `uncertainty` | float | the estimate that drove the change |
| `expected` | float 0-1 | predicted success at the new difficulty |
| `knobs` | dictionary String to float | every knob's value at the new difficulty |

`difficulty_assist_offered`, once per streak of `offer_assist_after` failures:

| Field | Type | Meaning |
|---|---|---|
| `difficulty` | float 0-1 | the difficulty when help was offered |
| `failures` | int | failed attempts in a row |

The game logs the player's answer itself, as `difficulty_assist_answered` with `accepted`
(bool) and `assist` (String), so the offer and the answer can be paired:
`Telemetry.track("difficulty_assist_answered", {"accepted": true, "assist": "game_speed_80"})`.

Durations and clocks in events are integer milliseconds with a `_ms` suffix, as every `*_ms`
field in the telemetry contract. Only the director's own settings and properties stay in
seconds (`play_time`, `min_seconds_between_changes`), where a designer reads them.

The telemetry envelope around each line carries the schema version, the session, run and level
ids, the build and the clocks (`v`, `seq`, `session`, `run`, `build`, `ts`, `t_ms`, `game_ms`,
`level`). Never add a field with one of those names. Adding a field is compatible; renaming or
removing one is a new event version.

## Into the telemetry stream

`godot-telemetry`'s `Telemetry` autoload writes the plugin's one event contract. Each director
event becomes one line through one `Telemetry.track(event, fields)` call:

- `event`, with its `difficulty_` prefix, becomes the envelope's `event`; the other keys become
  `data` unchanged, `signals` and `knobs` as nested objects.
- The envelope adds `level`, the level id the game passed to `Telemetry.start_level()`, so a
  line says where it happened (`level`) and how hard it was (`data.difficulty`).
- The line is recorded at the standard detail level: consent, sampling, the size cap and
  flushing apply as to every other event.
- `play_ms` and the envelope's `game_ms` both count unpaused, time-scaled play in
  milliseconds, from the director's start and from the telemetry session's start. Order and
  time lines by `seq` and `game_ms` as for any event; `play_ms` stays because the cooldown is
  measured on it.

The sink is an autoload listed after `Telemetry` and `Difficulty` (C#: `references/csharp.md`):

```gdscript
# res://difficulty/difficulty_telemetry.gd: one telemetry line per director event.
extends Node

func _ready() -> void:
    Difficulty.event_logged.connect(_on_event_logged)

func _on_event_logged(event: Dictionary) -> void:
    var fields := event.duplicate()      # the director keeps the original in its events
    fields.erase("event")                # the name goes in the envelope, not in data
    Telemetry.track(event["event"], fields)
```

`run_start` in the same contract takes an optional `difficulty` field: pass the director's
level there (`Telemetry.start_run({"difficulty": Difficulty.level})`) to record where a run
began.

## Example lines

Two director events as `events` holds them (values illustrative):

```json
{"event": "difficulty_attempt", "difficulty": 0.5, "outcome": 0.875, "expected": 0.7, "skill": 0.61,
 "uncertainty": 0.85, "signals": {"cleared": true, "damage_taken_ratio": 0.25, "duration_ms": 12000,
 "enemy_count": 4}, "profile": "forest_1", "play_ms": 512400}
{"event": "difficulty_adjusted", "reason": "too_hard", "from": 0.5, "to": 0.35, "skill": 0.43,
 "uncertainty": 0.44, "expected": 0.69, "knobs": {"enemy_damage": 0.845, "spawn_interval": 4.95,
 "pack_size": 3.0, "health_drop_chance": 0.2625}, "profile": "forest_1", "play_ms": 655000}
```

The first one as the sink writes it to the telemetry file, one line (wrapped here):

```json
{"v":1,"event":"difficulty_attempt","seq":41,"session":"a2ec063702778fb23336f57aa4641bfb","run":null,
 "build":"1.2.0","ts":"2026-12-19T13:42:01Z","t_ms":515230,"game_ms":512400,"level":"forest_1",
 "data":{"difficulty":0.5,"outcome":0.875,"expected":0.7,"skill":0.61,"uncertainty":0.85,
 "signals":{"cleared":true,"damage_taken_ratio":0.25,"duration_ms":12000,"enemy_count":4},
 "profile":"forest_1","play_ms":512400}}
```

## Proxies

What the director's data can suggest about a player's experience. These are proxies: confirm
them against playtest observation or questionnaires before acting on them.

| Proxy | Built from | Suggests |
|---|---|---|
| `failure_streak` | `difficulty_attempt` with `signals.cleared` false in a row | frustration risk; the assist offer fires on it |
| `retry_count` | `retries` per `attempt_id` | a spike in that spot |
| `quit_after_failure` | a `level_end` with `quit`, or a `session_end`, right after an uncleared attempt | the strongest frustration sign in the log |
| `clear_rate_recent` | mean `outcome` over the last 10 attempts | distance from `target_success` |
| `time_at_max` | play time with `difficulty` at the profile's `max_level` | boredom risk, or bounds set too low |
| `time_at_min` | play time with `difficulty` at `min_level` | the game is still too hard at its easiest |
| `changes_per_10_min` | `difficulty_adjusted` count per 600 000 ms of `play_ms` (of `game_ms` in telemetry) | over one or two, the guards are too loose |
| `surprise` | mean absolute `outcome - expected` | high while the estimate is still learning |

## Reading a session

1. Plot `difficulty` and `outcome` against `play_ms` (in telemetry, against `game_ms`, split
   by the envelope's `level`); mark `difficulty_adjusted` and offers.
2. Check the difficulty settles, then moves rarely; long climbs or slides mean a bound or a
   knob is off.
3. Compare the recent clear rate with `target_success` per profile.
4. Find each `quit_after_failure` and the attempt before it.
