---
name: godot-telemetry
description: >
  Godot 4 gameplay telemetry in GDScript or C#: a Telemetry autoload that writes versioned JSON
  Lines events to user:// (sessions, levels, deaths with cause and position, checkpoints, quits,
  economy, hesitation, errors, frame-time percentiles and hitches) with consent, opt-out, sampling,
  detail levels and flush on quit, plus an analyzer that turns the logs into per-level funnel,
  death, time and hitch findings an agent can act on. Use when adding analytics or event logging,
  asking where players die, get stuck or quit, or feeding play data to an improvement loop. Not for
  profiling one slow scene (`performance-optimization`, `godot-android-performance`), save files
  (`save-systems`) or bots that play the game (`godot-agent-playtest`).
---

# Godot telemetry (4.x)

Record what happens in play as versioned JSON Lines that an agent can read, so a change to the
game is proposed from evidence ("62% of deaths in forest_2 are spikes at x=1400") instead of
guesses. Local-first: each session is one file in `user://`; uploading is a separate, optional
step. Targets **Godot 4.8** in GDScript and C# (.NET 10); the autoload needs 4.5+ for `Logger`.

## When to use

- Adding telemetry, analytics or event logging to a Godot game, or deciding what to track.
- Turning playtests into numbers: completion and time per level, where and why players die,
  retries, quits, hesitation, economy flow, errors, frame-time percentiles and hitches per level.
- Giving an improvement loop (`game-loop`, bot playtests, difficulty tuning) data to act on.

**Not this skill:** finding the cause of one slow scene → `performance-optimization`; phones →
`godot-android-performance`; save games → `save-systems`; bots that play and log their own runs →
`godot-agent-playtest` (its run log follows this event contract); level layout fixes → `level-design`.

## Workflow

1. **Inspect first.** Read `project.godot` (engine version in `config/features`, autoloads,
   `application/config/version`), look for a `.csproj` (C#) and for analytics plugins in
   `addons/`. Find where levels start and end, where the player dies or respawns, and where the
   game quits (`grep -rn "change_scene\|game_over\|die\|respawn\|quit()" --include=*.gd`).
2. **Write the questions before the events.** Three to five questions the data must answer
   ("Which level loses the most players?", "What kills players in world 2?"). Every event in
   the table below answers one; anything that answers none stays out.
3. **Install the autoload.** Copy `assets/telemetry.gd` (C#: `Telemetry.cs`,
   `TelemetryFrameStats.cs`, `TelemetryErrorLogger.cs`; paths relative to this skill) into the
   project and register it as the autoload `Telemetry`. Set `application/config/version`, and
   put the commit in it at export time (`1.4.0+3f2a9c1`) so every finding names a build.
4. **Settle consent.** The autoload records nothing until `set_consent(true)` (Pattern 2). For
   runs from the editor binary only (development, headless bot playtests), add the feature
   override below; every export, debug or release, still asks:

   ```ini
   [telemetry]
   require_consent.editor=false
   ```

   Other settings use the same `telemetry/<name>` keys: `sample_rate`, `detail`,
   `perf_window_s`, `hitch_ms`, `hesitation_s`, `keep_files`, `max_session_bytes`, `directory`.
5. **Instrument the core loop** with the helpers (Pattern 1): `start_level`, `checkpoint`,
   `death(cause, pos)`, `end_level(result)`, `progress(step)`, `economy(...)`, and
   `track(name, data)` for anything else. Ids are stable `snake_case` strings chosen once.
6. **Test the instrumentation** (Pattern 3): a test drives the level and checks the event
   stream, so a refactor cannot silently stop the data. `godot-dev-cycle`'s runner runs it.
7. **Collect, then analyse.** Play or bot-play sessions, then run
   `python3 scripts/analyze_telemetry.py <telemetry folder>` (Pattern 4). Act on one finding at
   a time, ship it as a new build, and compare the same metric between builds.
8. **Check before you finish.** The new tests pass; one fresh session analysed with the script
   exits 0 (no malformed lines, no game errors); `grep -rn "get_unique_id\|GetUniqueId"
   --include=*.gd --include=*.cs .` finds nothing, and no `track()` call passes text the player
   typed.

## What to track

| Question | Event (helper) | Key fields | Detail |
|---|---|---|---|
| Which levels lose players, how long do they take | `level_start`, `level_end` (`start_level`, `end_level`) | `attempt`, `result`, `level_ms`, `deaths` | core |
| What kills players, where, how far from safety | `death` | `cause`, `pos`, `since_checkpoint_ms`, `checkpoint` | core |
| Are checkpoints well spaced | `checkpoint` | `id`, `level_ms` | core |
| Where do players stop in tutorials and quests | `progress` | `step` | core |
| Do players quit, and right after what | `level_end` with `quit`, `session_end` inside a level | `level`, `reason` | core |
| Is the economy balanced | `economy` | `currency`, `delta`, `balance`, `reason` | standard |
| Where are players lost or thinking | `hesitation` (automatic) | `idle_ms`, `level_ms`, `checkpoint` | standard |
| Does the game run well where it matters | `perf`, `hitch` (automatic) | `ft_p50/p95/p99`, `ft_worst1`, `hist`, `hitches`, `compiles` | standard |
| Is something broken | `error` (automatic), `session_end` | `kind`, `message`, `source`, `errors` | core |

The detail level (`telemetry/detail`: 0 core, 1 standard, 2 verbose) is a ceiling: lower it to
record less. Field meanings and units are in `references/event-schema.md`.

**Do not track:** names, emails, account or gamer tags, chat or any typed text, IP addresses,
precise location, `OS.get_unique_id()` or advertising ids, hardware serials, voice or camera
data. Nor what costs more than it tells: a position every frame (sample it, as `perf` does for
frame times), every input event, raw frame-time arrays, events nobody has a question for.

## Patterns

### 1. Instrument a level

```gdscript
# level.gd: the level reports its start, checkpoints, deaths, pickups and end.
extends Node2D

@export var level_id := "forest_1"
var coins := 0


func _ready() -> void:
    Telemetry.start_level(level_id)


func on_checkpoint_reached(checkpoint_id: String) -> void:
    Telemetry.checkpoint(checkpoint_id)


# cause is an id such as "enemy:slime", "spikes" or "fall": never free text.
func on_player_died(cause: String, where: Vector2) -> void:
    Telemetry.death(cause, where)


func on_coin_picked() -> void:
    coins += 1
    Telemetry.economy("coins", 1, coins, "pickup")


func on_goal_reached() -> void:
    Telemetry.end_level("complete", {"coins": coins})


func on_quit_to_menu() -> void:
    Telemetry.end_level("quit")
```

A death that respawns the player is only a `death`; `end_level` is for leaving the level
(`complete`, `fail`, `quit`, `restart`). Extra keys passed in `data` never overwrite the
helper's own fields.

### 2. Consent and opt-out

```gdscript
# consent_toggle.gd: a CheckButton in the options menu, "Share anonymous play data".
extends CheckButton


func _ready() -> void:
    button_pressed = Telemetry.consent_state() == "granted"
    toggled.connect(Telemetry.set_consent)       # false stops recording and deletes the files
```

On first launch, when `Telemetry.consent_state()` is `"unknown"`, show a short dialog that says
what is recorded, that it stays on the device unless the player sends it, and how to turn it
off; its buttons call `Telemetry.set_consent(true)` or `(false)`. Read
`references/backends-and-privacy.md` before anything leaves the device.

### 3. A test for the instrumentation

```gdscript
# res://tests/test_level_telemetry.gd: run by godot-dev-cycle's test_runner.gd.
extends RefCounted


func level_events(level_id: String) -> Array:
    Telemetry.flush()
    var events := []
    for line in FileAccess.get_file_as_string(Telemetry.file_path).split("\n", false):
        var event: Dictionary = JSON.parse_string(line)
        if event.level == level_id:
            events.append(event)
    return events


func test_a_level_reports_death_pickup_and_completion(t) -> void:
    t.check(Telemetry.is_recording(), "recording (telemetry/require_consent.editor=false)")
    var level: Node2D = load("res://level.gd").new()
    level.level_id = "test_forest"
    t.scratch.add_child(level)
    level.on_checkpoint_reached("bridge")
    level.on_player_died("spikes", Vector2(412.34, -96.0))
    level.on_coin_picked()
    level.on_goal_reached()
    var events := level_events("test_forest")
    var names := events.map(func(event: Dictionary) -> String: return event.event)
    t.equal(["level_start", "checkpoint", "death", "economy", "level_end"], names, "event order")
    t.equal("spikes", events[2].data.cause, "death cause")
    t.equal([412.3, -96.0], events[2].data.pos, "position rounded to 0.1, as an array")
    t.equal("bridge", events[2].data.checkpoint, "death knows its checkpoint")
    t.equal("complete", events[4].data.result, "level result")
    t.equal(1, int(events[4].data.deaths), "deaths in the attempt")
```

`JSON.parse_string` returns every number as a float: compare with `int()` or float literals.

### 4. Reading the analysis

```bash
python3 scripts/analyze_telemetry.py ~/.local/share/godot/app_userdata/MyGame/telemetry
python3 scripts/analyze_telemetry.py logs/ --json --frame-budget-ms 33.3 --cell 2
```

```text
Levels (funnel order):
  forest_1: completed 4/4 (100%), median 1m38.0s, deaths 3 top enemy:slime 67%, quits 0 ...
  forest_2: completed 1/4 (25%), median 2m10.0s, deaths 9 top spikes 78%, quits 3 (3 after death) ...
WARNING forest_2: low_completion: 1 of 4 sessions completed forest_2 (25%)
WARNING forest_2: dominant_death_cause: spikes causes 78% of 9 deaths in forest_2
WARNING forest_2: death_hotspot: 67% of positioned deaths in forest_2 happen in the 64-unit cell at [1344.0, 128.0]
Summary: 0 error(s), 3 warning(s), 0 malformed, 0 invalid, 0 unsupported line(s)
```

Each finding has a code, a level, its evidence and a `fix:` hint; `--json` gives the same as one
object for another agent. Exit 0: no errors; 1: game errors, crashes or bad lines (or warnings
with `--strict`); 2: no logs found. Rates count sessions, not attempts, so retries do not inflate
them. With fewer than `--min-sessions` (3) sessions a level gets no rate findings: collect more.
`--cell` is the hotspot grid in world units (64 suits 2D pixels, 2 suits 3D metres).

## Gotchas

- **Positions arrive as `"(412.3, -96.0)"`** → `JSON.stringify` turns a `Vector2` into a string.
  Pass vectors through `death()` or `track()`, which convert them to arrays.
- **`require_consent.editor=false` (or any `.debug`, `.android` override) has no effect** →
  `ProjectSettings.get_setting()` ignores feature-tag overrides of custom settings. Read them
  with `get_setting_with_override()`, as the autoload does; it warns when a key does not exist,
  so check the key first.
- **No file after a session** → no consent yet, the session was sampled out, or
  `telemetry/enabled` is false. The autoload prints `TELEMETRY session=... file=...` in debug
  builds when it records; check `consent.cfg` in the telemetry folder.
- **Sessions end without `session_end`** → crash, kill, or a stop from the editor (the editor
  kills the game). On Android and iOS the last line is `app_background` when the OS closed a
  suspended app: there is no quit notification on mobile, so the autoload flushes on
  `NOTIFICATION_APPLICATION_PAUSED`.
- **Recording stops when the player cancels quitting** → never end the session on
  `NOTIFICATION_WM_CLOSE_REQUEST`; the game may still say "no". The autoload only flushes there
  and ends the session when it leaves the tree.
- **`get_tree().quit()` bypasses the game's own save-on-close** → `quit()` sends no close request.
  Call `get_tree().root.propagate_notification(NOTIFICATION_WM_CLOSE_REQUEST)` first, then
  `quit()`. Telemetry itself still ends cleanly, on exit from the tree.
- **Logs vanish in a browser build** → `user://` persists through IndexedDB only when the browser
  allows it (not in private windows), and only files that were closed are synced. The autoload
  closes the file after every flush and flushes on focus loss, because a hidden tab stops
  `_process`.
- **Error `source` points at engine C++ files in a release export** → script backtraces are
  empty there unless `debug/settings/gdscript/always_track_call_stacks` is on.
- **The game freezes or recurses inside the logger** → never `print()` or `push_error()` from a
  `Logger` method; it may also run on another thread, so only queue there.
- **Frame-time p95 averaged across windows or sessions** → percentiles do not average. Add the
  `hist` arrays and read the percentile from the sum, as the analyzer does.
- **Frame times look perfect while players see stutter** → `delta` is a smoothed, scaled value.
  The autoload times frames with `Time.get_ticks_usec()` between `_process` calls.
- **Funnels jump around between samples** → sampling single events breaks sequences. Sample
  whole sessions (`telemetry/sample_rate`); the decision comes from the session id.
- **A file grows to megabytes** → an event fires every frame. Aggregate it (count per window)
  or lower its detail; `max_session_bytes` stops the file and `session_end.dropped` says so.
  Standard and verbose events stop at three quarters of it: the last quarter stays for core
  events (errors, deaths, level and session ends).
- **Hesitation is reported in cutscenes and menus** → set `Telemetry.expect_input = false`
  while no input is expected; pause menus are excluded already, and a held key, button or stick
  counts as play.
- **`game_ms` disagrees with a stopwatch** → it follows `Engine.time_scale` and stops while the
  tree is paused, which is play time. Use `real_ms` and `t_ms` for wall time.
- **Timestamps go backwards** → player clocks change. Order by `seq`, measure with `*_ms`
  fields; `ts` only places a session in calendar time.

## References

- Read `references/event-schema.md` when reading or writing these logs from another tool or
  skill: envelope, every event's fields, versioning rules and the prefix for new events.
  `assets/event-schema.json` is the same contract as a JSON Schema.
- Read `references/backends-and-privacy.md` before data leaves the device, or when choosing a
  service: consent and opt-out rules (GDPR, ePrivacy, UK, COPPA, app stores), what never to
  collect, uploading batches, and GameAnalytics, Talo, Sentry, PostHog and others for Godot 4.
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to `project.godot`):
  the patterns in C#, the .NET logging options (Microsoft.Extensions.Logging, Serilog,
  OpenTelemetry, System.Text.Json) and the C# traps.
- `assets/telemetry.gd` and the three C# files are the autoload; `scripts/analyze_telemetry.py
  --help` lists every threshold.

## Related skills

- `godot-dev-cycle`: the test runner and gate that run Pattern 3.
- `performance-optimization`, `godot-android-performance`: what to do with a `frame_budget` or
  `hitches` finding.
- `level-design`, `platformer`: what to do with death, hotspot and hesitation findings.
- `game-loop`: the build, play and improve loop these logs feed.
- `godot-agent-playtest`: bots whose run logs follow this event contract, with `playtest_` events.
- `player-experience`: turns these logs into experience metrics (`PxMetrics.from_telemetry`) and
  adds `experience_` events such as hints and survey answers.
- `adaptive-difficulty`: sends its `difficulty_` events through `Telemetry.track`.
- `interactive-drama`: logs choices and endings as `drama_` events.
- `godot-csharp-state-machines`: records state machines as `fsm_transition` and `fsm_summary` events.

## Version notes

Last verified 2026-12-19 on Godot 4.8-stable (standard and .NET editors) with .NET 10. Tests:
`tests/test_godot_telemetry.py` (GDScript), `tests/test_csharp_telemetry.py` (C#) and
`tests/test_analyze_telemetry.py` (analyzer).

- `Logger` and `OS.add_logger()` exist since Godot 4.5; on older versions remove the error tap.
  The `PIPELINE_COMPILATIONS_*` monitors used for `hitch.compiles` exist since 4.4.
- `MEMORY_STATIC` (`perf.mem_mb`) and `OBJECT_ORPHAN_NODE_COUNT` are 0 in release exports.
- C# projects cannot export to the Web in 4.8; C# on Android and iOS is experimental.
- The hitch threshold defaults to 50 ms; Android vitals uses 50 ms frames (20 FPS) to flag slow
  game sessions.

Sources: [Handling quit requests](https://docs.godotengine.org/en/stable/tutorials/inputs/handling_quit_requests.html),
[Logger](https://docs.godotengine.org/en/stable/classes/class_logger.html),
[Performance](https://docs.godotengine.org/en/stable/classes/class_performance.html),
[Exporting for the Web](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_web.html),
[Android slow sessions](https://developer.android.com/topic/performance/issues/slow-session),
[JSON Lines](https://jsonlines.org/).
