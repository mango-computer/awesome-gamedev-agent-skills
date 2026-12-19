# Signals and events

The names the director reads (signals) and writes (events), so a telemetry sink and
player-experience proxies can use the same words. Read it when deciding what an attempt
reports, scoring it, or connecting `event_logged` to a log. Event version 1, 2026-12-19.

Contents: attempts · signals · scoring · events · example lines · proxies · reading a session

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
| `deaths` | int | deaths in the attempt, for games with lives or respawns inside it | log only |
| `retries` | int | earlier attempts at this same attempt id | log only |
| `attempt_id` | String | stable name of the encounter or segment, such as `forest_1/bridge` | log only |
| `duration_s` | float, seconds of play | play time the attempt took, on the director's clock | log only |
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

Every event is a flat dictionary with String keys plus these common fields:

| Field | Type | Meaning |
|---|---|---|
| `event` | String | `difficulty_attempt`, `difficulty_adjusted` or `difficulty_assist_offered` |
| `profile` | String | the `DifficultyProfile.id` in use |
| `play_time` | float, s | the director's clock: unpaused play since it started |

`difficulty_attempt`, one per `record_attempt()`:

| Field | Type | Meaning |
|---|---|---|
| `level` | float 0-1 | the level the attempt was played at |
| `outcome` | float 0-1 | the score above |
| `expected` | float 0-1 | the success the estimate predicted before the attempt |
| `skill`, `uncertainty` | float | the estimate after the attempt |
| `signals` | dictionary | the signals above, as reported |

`difficulty_adjusted`, one per level change and one per `use_profile()`:

| Field | Type | Meaning |
|---|---|---|
| `reason` | String | `too_easy` (raised), `too_hard` (lowered) or `profile` (a new level's profile) |
| `from`, `to` | float 0-1 | level before and after |
| `skill`, `uncertainty` | float | the estimate that drove the change |
| `expected` | float 0-1 | predicted success at the new level |
| `knobs` | dictionary String to float | every knob's value at the new level |

`difficulty_assist_offered`, once per streak of `offer_assist_after` failures:

| Field | Type | Meaning |
|---|---|---|
| `level` | float 0-1 | the level when help was offered |
| `failures` | int | failed attempts in a row |

The game logs the player's answer itself, as `assist_offer_answered` with `accepted` (bool) and
`assist` (String), so the offer and the answer can be paired.

The schema version, session id, wall-clock timestamp and build belong to the telemetry
envelope that wraps these events, not to the events. Adding a field is compatible; renaming or
removing one is a new event version.

## Example lines

As a sink would write them, one JSON object per line (wrapped here for reading; values illustrative):

```json
{"event": "difficulty_attempt", "level": 0.5, "outcome": 0.875, "expected": 0.7, "skill": 0.61,
 "uncertainty": 0.85, "signals": {"cleared": true, "damage_taken_ratio": 0.25, "duration_s": 12.0,
 "enemy_count": 4}, "profile": "forest_1", "play_time": 512.4}
{"event": "difficulty_adjusted", "reason": "too_hard", "from": 0.5, "to": 0.35, "skill": 0.43,
 "uncertainty": 0.44, "expected": 0.69, "knobs": {"enemy_damage": 0.845, "spawn_interval": 4.95,
 "pack_size": 3.0, "health_drop_chance": 0.2625}, "profile": "forest_1", "play_time": 655.0}
```

## Proxies

What the director's data can suggest about a player's experience. These are proxies: confirm
them against playtest observation or questionnaires before acting on them.

| Proxy | Built from | Suggests |
|---|---|---|
| `failure_streak` | `difficulty_attempt` with `cleared` false in a row | frustration risk; the assist offer fires on it |
| `retry_count` | `retries` per `attempt_id` | a spike in that spot |
| `quit_after_failure` | a session ending after an uncleared attempt | the strongest frustration sign in the log |
| `clear_rate_recent` | mean `outcome` over the last 10 attempts | distance from `target_success` |
| `time_at_max` | play time with `level` at the profile's `max_level` | boredom risk, or bounds set too low |
| `time_at_min` | play time with `level` at `min_level` | the game is still too hard at its easiest |
| `changes_per_10_min` | `difficulty_adjusted` count per 600 s of `play_time` | over one or two, the guards are too loose |
| `surprise` | mean absolute `outcome - expected` | high while the estimate is still learning |

## Reading a session

1. Plot `level` and `outcome` against `play_time`; mark `difficulty_adjusted` and offers.
2. Check the level settles, then moves rarely; long climbs or slides mean a bound or a knob is
   off.
3. Compare the recent clear rate with `target_success` per profile.
4. Find each `quit_after_failure` and the attempt before it.
