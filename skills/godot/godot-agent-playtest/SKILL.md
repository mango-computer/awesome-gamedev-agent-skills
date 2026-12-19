---
name: godot-agent-playtest
description: >
  Godot 4 bot playtests: scripted-route, random-explorer and navigation goal-seeker bots play
  the game headless with seeds and time limits, log JSONL run events, and a report script judges
  performance (frame-time percentiles, hitches, leaks), functionality (errors, crashes,
  softlocks, unreachable goals) and experience proxies (deaths per spot, quiet stretches). Use for
  automated playtesting, bots or AI agents that play my Godot game, soak or regression runs,
  stuck or softlock detection, or reading playtest logs. Not for unit tests and the gate
  (godot-dev-cycle), browser games (web-game-playtest) or a whole build-and-polish loop
  (game-loop).
---

# Godot agent playtests (4.x)

Let bots play the game headless, many times and reproducibly, and turn their logs into three
verdicts an agent can act on: **performance**, **functionality** and **experience proxies**.
Targets **Godot 4.8**: GDScript, and C# on the .NET editor with .NET 10. The report needs
Python 3.10+.

A bot's result is evidence about that bot. It finds crashes, script errors, softlocks,
unreachable goals, slow frames and leaks well. It cannot measure fun, feel or a player's mood:
the experience lines are proxies to check with people.

## When to use

- Playing a Godot game automatically after a change, overnight, or before a release.
- Finding where players can get stuck, die repeatedly, or never reach the goal.
- Reading a run log or Godot log and deciding what to fix first.

**Not this skill:** unit, scene and integration tests and the gate → `godot-dev-cycle`; a
browser build → `web-game-playtest`; building and polishing a whole game → `game-loop`, which
can call this skill as its Godot playtest step.

## Which bot finds what

| Policy | Finds well | Misses |
|---|---|---|
| `route`: hand-written or recorded inputs | regressions on a known path, exact repro of a logged run | anything off the route; breaks when the level changes |
| `random`: seeded, prefers cells it has seen least | crashes, errors, snags and softlocks in odd places, coverage | the goal in a large level; anything needing a sequence |
| `seek`: follows NavigationServer2D paths to the goal | unreachable goals, nav mesh and collision mismatches, completion time | places the navigation does not lead to |

Run all three: a route as the smoke test, the seeker for reachability, then the explorer with
several seeds. `references/approaches.md` covers RL and LLM agents and the sources.

## Workflow

1. **Inspect.** Read `project.godot`: the movement actions in `[input]`, the main scene, and
   whether the level has a `NavigationRegion2D`. Find how a level is won or lost and where the
   player dies, respawns or reaches a checkpoint.
2. **Expose the probe** (Pattern 1): one node in group `playtest_probe` that returns positions
   and status and forwards game events. Without it the bot still runs (input-only) and finds the
   first node in group `player`, but reports only performance, errors, coverage and stuck spots.
3. **Copy the harness.** Copy `assets/playtest_run.gd` and `assets/playtest_policies.gd` (paths
   relative to this skill) to `res://playtest/`. C#: copy `PlaytestRun.cs`,
   `PlaytestPolicies.cs` and `PlaytestErrorCatcher.cs` instead and `dotnet build`
   (`references/csharp.md`). Save the route of Pattern 3 as `res://playtest/smoke_route.jsonl`.
4. **Play** (Pattern 2): a route, the seeker, then random seeds. Save each run's Godot output
   next to its JSONL log.
5. **Report** (Pattern 4): `python3 scripts/playtest_report.py RUNS_DIR --log godot.log`.
   Fix every `ERROR` first: reproduce it by replaying that run's log as a route (Pattern 3),
   fix, replay. Then the `WARNING` lines. Hand the experience lines to a human playtest with the
   place and time they name.
6. **Check.** Re-run the same seeds and routes, and run the report again. Pass is exit 0 with
   `Functionality: PASS`; a warning you accept stays listed in the handoff.

## Patterns

### 1. Expose an observation API

A small node the bot reads instead of scraping the scene tree. Add it to the main scene, point
`player` at the player and `goal` at the current objective, set `status` when the level is won
or lost, and call `report()` for what a playtest should count.

```gdscript
# playtest_probe.gd: the small observation API a playtest bot reads. Add one to the main scene.
extends Node

signal game_event(event_name: String, data: Dictionary)

@export var player: Node2D
@export var goal: Node2D
var status := "playing"                     # the game sets "won" or "lost"


func _ready() -> void:
	add_to_group("playtest_probe")


func observe() -> Dictionary:
	return {
		"player": player.global_position if is_instance_valid(player) else null,
		"goal": goal.global_position if is_instance_valid(goal) else null,
		"status": status,
	}


## The game calls this for what a playtest should count: level_start, checkpoint, death, level_end.
func report(event_name: String, data := {}) -> void:
	game_event.emit(event_name, data)
```

The game then calls, for example, `probe.report("death", {"cause": "spikes"})` when the player
dies and `probe.report("checkpoint", {"id": "cave"})` at a checkpoint. The bot adds the
player's position to every event, and to `level_start`, `checkpoint`, `death` and `level_end`
the attempt and level times that `godot-telemetry`'s event contract requires, so the log reads
like a player session. Use the names in `references/run-events.md` (those four and
`playtest_near_miss`) so the report can read them. Nothing listens in normal play, so the probe
can ship; remove it from release builds if you prefer.

### 2. Run the bots

```bash
mkdir -p /tmp/runs
godot --headless --path . --fixed-fps 60 --script res://playtest/playtest_run.gd -- --policy route --route res://playtest/smoke_route.jsonl --out /tmp/runs/route-1.jsonl > /tmp/runs/route-1.log 2>&1
godot --headless --path . --fixed-fps 60 --script res://playtest/playtest_run.gd -- --policy seek --time-limit 60 --out /tmp/runs/seek-1.jsonl > /tmp/runs/seek-1.log 2>&1
godot --headless --path . --fixed-fps 60 --script res://playtest/playtest_run.gd -- --policy random --seed 7 --time-limit 120 --out /tmp/runs/random-7.jsonl > /tmp/runs/random-7.log 2>&1
```

`--fixed-fps 60` runs game time as fast as the CPU allows (45 s of play on the sample maze took
0.3 s, 0.6 s with engine start-up) and makes every frame the same length, so runs repeat. Each run ends
with `PLAYTEST_END result=... reason=...`: the result is `godot-telemetry`'s `win`, `lose` or
`abandon`, and the reason says what ended the run: the probe's status `won` or `lost`, or
`time_limit`, `softlock`, `unreachable`, `route_end` or `no_goal`. The run script exits 0 once
the log is complete and 2 when it cannot start (unknown option, missing scene). `playtest_run.gd`'s header lists every
option: `--seed`, `--time-limit`, `--actions` for other movement action names, `--extra` for
actions the random bot may press, `--input event`, `--stuck-seconds` and more.

### 3. A route, and replaying a run

A route is a JSONL file whose `playtest_input` lines say what to hold from which physics
frame. A step holds until the next one; a final empty step ends the route a second later.

```jsonl
{"event": "playtest_input", "frame": 0, "data": {"actions": ["move_down"]}}
{"event": "playtest_input", "frame": 70, "data": {"actions": ["move_right"]}}
{"event": "playtest_input", "frame": 600, "data": {"actions": []}}
```

Every run logs its own inputs in the same shape, so a run log is also a route: replay the
random run that softlocked with `--policy route --route /tmp/runs/random-7.jsonl --seed 7` and
it takes the same path on the same build and machine. Keep the seed: the game's own `randi()`
calls follow it. That is the repro to attach to a bug.

### 4. Reading the report

```bash
cd /tmp/runs && python3 scripts/playtest_report.py route-1.jsonl seek-1.jsonl random-7.jsonl --log random-7.log --expect-seconds 10
```

Real output on a sample maze with spikes on the route and a trap that walls the player in
(`scripts/` is relative to this skill; notes trimmed):

```
Playtest report: 3 run(s) (route-1 abandon (time_limit), seek-1 win, random-7 abandon (softlock)), 31.1 s of game time
Performance:   PASS  1687 frames, p50 0.13 ms, p95 0.45 ms, p99 0.67 ms, max 1.45 ms (budget 16.7 ms)
Functionality: FAIL  1 error(s), 0 warning(s)
Experience:    WARN  proxies from bot play, not measured moods; confirm with people
ERROR random-7.jsonl:115: [functionality] softlock at (245.93, 170.01): no direction got the player out in 4.0 s
  fix: check what closed around the player there; replay this run's log with --policy route to reproduce it
WARNING route-1.jsonl:13: [experience] 9 deaths near (218, 181.92) (spikes) within 5 s: a difficulty spike (proxy: frustration risk if players hit it too; a challenge-seeking player may enjoy it)
  fix: make the danger readable before it kills, or move the checkpoint closer
NOTE [performance] runs went faster than real time (--fixed-fps): frame times are CPU cost per frame
NOTE route-1: [experience] segments between checkpoints: #1 1.8 s, 0 death(s); #2 6.2 s, 9 death(s)
NOTE seek-1.jsonl:21: [experience] completed in 3.4 s against 10 s expected (proxy: too easy, or a shortcut)
Summary: 1 error(s), 1 warning(s), 7 note(s)
```

Each line points at the log line with the evidence. `--json` gives the same as one object with
`verdicts`, `errors`, `warnings` and `notes`, for another agent. Exit codes: 0 no errors, 1
errors (or warnings with `--strict`), 2 missing or unreadable logs. `references/metrics.md`
explains every threshold and how to read each line.

## Gotchas

- **`is_action_just_pressed()` never fires for a one-tick press** → a press made in physics tick
  N reads as pressed in tick N but as *just* pressed only in tick N+1 (measured on 4.8). Keep
  route steps and custom policies holding an action for at least two physics ticks.
- **The bot's input does nothing in a game that reads `_input()` or `_unhandled_input()`** →
  `Input.action_press()` does not call them. Run with `--input event`, which sends
  `InputEventAction`s through `Input.parse_input_event()`; its state changes on the next event
  flush, not at once.
- **Same seed, different run** → something in the game is not seeded or not stepped: a
  `randomize()` call, a time-based value, a thread, `Engine.time_scale`. The harness seeds the
  global RNG and turns off asynchronous navigation map updates, because with them the first path
  arrived on frame 8, 11, 13 or 20 of identical runs (frame 3 every time without). Physics is
  not deterministic across machines or builds, so compare runs on one build and machine.
- **Frame times of a few hundredths of a millisecond** → with `--fixed-fps` and `--headless`
  the number is the CPU cost of a frame with no rendering. Measure rendering and GPU cost in a
  windowed run or on the device. `Performance.TIME_PROCESS` reads 0.0 during the first real
  second and then holds the slowest frame of the previous second, refreshed once a second
  (measured on 4.8: 40 ms while the average frame took 2.6 ms), so the harness times each frame
  itself.
- **Speeding runs up with `Engine.time_scale` changes the results** → it stretches every physics
  tick. Use `--fixed-fps`, which only stops waiting for the clock.
- **The seeker snags on corners** → the navigation mesh's `agent_radius` is smaller than the
  player's shape. A 20 px box with radius 11 caught a wall corner; radius 14 did not. Bake with
  at least half the shape's diagonal.
- **The seeker reports `unreachable` on a reachable goal** → the level builds its navigation
  after the first second, or the goal sits more than half a `--cell` off the mesh. Bake in
  `_ready()` and put the probe's `goal` on walkable ground.
- **The game's events from `_ready()` never reach the log** → the bot connects to the probe
  after the scene has entered the tree. Report them deferred:
  `probe.report.call_deferred("level_start", {})`.
- **A trapped player is not reported** → it can still move a little inside its cell. The
  harness counts "stuck" as staying within `--stuck-radius` (16 px) for 3 s while moving, and
  "unstuck" only after getting a whole `--cell` away; with a 4 px radius the random bot jiggled
  inside the sample trap for over a minute unreported. Keep the radius near half the corridor width.
- **Every run softlocks within seconds** → the scene starts on a title screen or a pause menu. Pass
  `--scene` with the gameplay scene, or start with a route that presses through the menu with
  `--input event`.
- **`mem_static` and `orphans` are always 0** → those monitors exist only in debug builds. Run
  the bots with the editor binary or a debug export.
- **The log ends without `run_end`** → the game crashed, hung or was killed. Pass the Godot
  output with `--log`; the report finds `handle_crash` and the error lines before it.
- **A typo in an engine option is ignored** → Godot skips unknown options before `--`. The
  harness exits 2 on an unknown option after `--`.

## References

- Read `references/approaches.md` when choosing between routes, random and curiosity
  explorers, RL and LLM agents, or explaining what bot results can and cannot show (with sources).
- Read `references/metrics.md` when reading a report line or tuning a threshold: frame-time
  percentiles, hitches, leaks, softlocks, and each experience proxy with its ambiguity.
- Read `references/run-events.md` when writing a tool that reads the logs, adding a game event,
  or merging with `godot-telemetry`: the line format, every event, and how the log follows the
  telemetry event contract (core names keep their fields, bot-only events start with `playtest_`).
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to `project.godot`):
  the probe and the harness in C#, and the C# traps.
- `scripts/playtest_report.py --help` lists every option; `assets/` holds the harness to copy.

## Related skills

- `godot-dev-cycle`: the gate and tests each change must pass; run the bots after the gate.
- `godot-navigation`: baking the navigation mesh the seeker follows.
- `godot-telemetry`: the same kind of events recorded from real players; its event contract
  defines the names and fields of this log.
- `game-loop`: autonomous build-and-playtest rounds; use this skill for its Godot playtests.
- `web-game-playtest`: the browser counterpart.

## Version notes

Last verified 2026-12-19 on the Godot 4.8-stable .NET editor with .NET 10, for GDScript and C#:
every policy, failure and the report run in `tests/test_godot_agent_playtest.py`, the C#
harness in `tests/test_csharp_agent_playtest.py`, the report alone in
`tests/test_playtest_report.py`.

- The harness needs Godot 4.5 or newer: it logs errors through `OS.add_logger()` and `Logger`.
- Navigation map updates are asynchronous by default in 4.8
  (`navigation/world/map_use_async_iterations` is true); the harness turns them off per map.
- Physics in Godot is not deterministic by design (physics introduction docs); replays are
  exact on one build and machine only.

Sources: [Command line tutorial](https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html),
[Input](https://docs.godotengine.org/en/stable/classes/class_input.html),
[Performance](https://docs.godotengine.org/en/stable/classes/class_performance.html),
[Physics introduction](https://docs.godotengine.org/en/stable/tutorials/physics/physics_introduction.html).
