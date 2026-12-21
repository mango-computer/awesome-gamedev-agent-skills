---
name: godot-csharp-bug-patterns
description: >
  Godot 4 C# bug patterns from a real game review. Each pattern has a rule for writing the code
  and a strict, deterministic test that fails on the bug. The patterns: values outside their range,
  autosaves in the middle of a beat, events a state drops, timers and projectiles that outlive their
  context, a retry that leaves an arena locked, rewards granted twice, dialogue lines the runner
  skips, engine defaults (InputEvent.Device 0, CreateTimer processAlways) and what _Ready sees.
  Use when reviewing or auditing a Godot C# game for bugs, hardening Continue, retry or pause, or
  writing regression tests that sweep states, events and value ranges. Not for build or export errors
  (`godot-csharp`), setting up the test runner (`godot-csharp-headless-testing`) or designing a
  state machine (`godot-state-machines`).
---

# Godot C# bug patterns (4.x .NET)

This skill finds and prevents the bugs that survive a green test suite. Each one is code that is
right in the case its author tried and wrong in a case nobody tried. The nine categories come
from a review of a finished Godot 4.8 C# action game: about 12,000 lines, every test and bot
playtest green, and 36 confirmed bugs. Each category has two halves:

- a **rule** for writing and reviewing the code, which takes judgement, and
- a **strict test** that enumerates the cases. It is deterministic: it fails on the bug and names
  the case it broke on.

Targets **Godot 4.8 .NET** with **.NET 10**. Read the `.csproj` (`Godot.NET.Sdk/x.y.z`) and keep an
older project on its own version.

## When to use

- Someone asks you to "find bugs" in, review or audit Godot C# game code, or it is about to ship.
- Continue loads a world that does not match the save.
- Retry leaves the player stuck.
- Something happens while the game is paused, or after the thing that caused it is gone.
- A reward, line or trigger fires twice or never.
- Only the first gamepad works.
- Regression tests must cover many cases, not one happy path.

**Not this skill:**
- Build errors, `[Export]`/`[Signal]` syntax and GDScript interop → `godot-csharp`.
- The test runner, `dotnet test` and CI order → `godot-csharp-headless-testing`.
- Choosing and structuring states → `godot-state-machines`.
- Save formats, slots, versioning and atomic writes → `save-systems`.
- Bots that play the game → `godot-agent-playtest`.

## Workflow

1. **Get a baseline.** Build (`dotnet build`) and run the existing tests, so that later failures
   are yours to explain.
2. **Run the checker** (path relative to this skill):
   `python3 scripts/check_csharp_bug_patterns.py PROJECT_DIR`. Each `WARNING` names a code shape
   from one category. Treat it as a lead, not a verdict. `--json` gives the same report for tools.
3. **Ask the nine audit questions** (table below) of the whole project, not only of the files the
   checker named. Most categories cannot be found by grep. You find them by listing:
   - save points;
   - state machines and every event sent to them;
   - delayed effects;
   - locks and checkpoints;
   - one-shot grants;
   - data interpreters;
   - spawners.
4. **Verify every suspect before you report it.** Trace who writes the value, what caps or clamps
   it, who calls the code and in what order, and whether the case can happen in play. Keep a
   *discarded* list with the reason for each item. Example: an upgrade formula that only goes
   negative past level 6 is not a bug while both the shop and the loader cap levels at 3. Give it
   the category 1 test anyway, so the next change to the cap cannot break it silently.
5. **Test first, then fix.** For each confirmed bug:
   1. Write the category's strict test against the project's real classes and data.
   2. Watch it fail with a `FAIL` line that names the case.
   3. Fix the code.
   4. Watch the test pass.

   `references/catalog.md` has the Bad, Fixed and Test code for every category.
6. **Check.** Build, then run
   `godot --headless --path . --script res://tests/GodotTestRunner.cs` and look for
   `Results: N passed, 0 failed`. Rerun the checker: the files you touched should raise no new
   `WARNING`. Report bugs by severity, each with `file:line`, what fails, a concrete way to
   reproduce it and the fix. Follow with the discarded list and the unconfirmed list.

## The nine categories

| # | Audit question | Rule | Strict test |
|---|---|---|---|
| 1 | Which values come from outside (saves, shop, data, players)? | The code that uses a value owns its range: clamp or reject it there. | Sweep the whole domain: each valid value, the edges, `-1`, `max+1`, `int.MinValue`, `int.MaxValue`, malformed text. |
| 2 | What runs between "save" and the end of the beat that triggered it? | Save at quiet points, after the beat. On load, derive world state from canonical state. | At every save point: save, reload into a fresh world, compare it with the live one. |
| 3 | For each machine, what does every state do with every event? | Events that end a run or a scene are handled before per-state rules. Nothing is dropped by accident. | Every (state, event) pair, checked against the rule that applies to it. |
| 4 | Which effects fire later: timers, awaits, projectiles, clocks? | Delayed work pauses and dies with its context, or checks the context again when it fires. | Pause, free or end the encounter at several points of the window: no effect. |
| 5 | What locks the player in, and where do they respawn? | Every lock and one-shot trigger has a reset on respawn, or the checkpoint is inside the lock. | Die 0, 1 and 2 times at each phase, retry: the goal can still be reached. |
| 6 | Which interactions grant something or change the story? | One-shot grants are idempotent, kept in canonical state. Every interaction checks that the actor is alive. | Use each one twice: the second time changes nothing. Use each one with a dead actor: no change. |
| 7 | Which data does an interpreter run (dialogue, waves, scripts)? | The loader rejects field combinations the runner does not support. The runner never drops content. | Run every file from every start node: every authored line is shown and every run ends. |
| 8 | Which engine defaults does the code rely on? | Write the default out where it matters: `Device = -1`, `processAlways: false`, `Vector3?` for "no position". | Exercise the default's other side: pad 1, paused tree, a real position at the origin. |
| 9 | What does `_Ready` read, and who subscribes late? | Set what `_Ready` reads before `AddChild`. A late subscriber pulls the current state in `_Ready`. | Spawn under a parent away from the origin and at the origin: `_Ready` sees the final position. |

### 1. Values outside their range

A formula such as `Base * (1 - Step * level)` is only correct while every writer of `level`
(shop, loader, debug menu, dialogue command) keeps it in range. Those caps live in other files.
Clamp the input inside the formula. Check its precondition (`Step * MaxLevel < 1`) in a test that
lives next to the constants. Parse data with `TryParse` and report the bad value; `Parse` throws
half-way through whatever called it. Clamp values loaded from config files as well: a volume of 3
or an option index of 7 comes from a hand-edited file, not from the UI.

### 2. Saves in the middle of a beat

An autosave triggered by a signal runs synchronously inside the emitter. Whatever the emitter does
after `EmitSignal` is missing from the file: the gate it opens, the dialogue it starts, the
variables that dialogue sets. Two rules:

- **Save after the whole beat.** Defer the save (`CallDeferred`), save at the next quiet point, or
  also save when the dialogue closes.
- **Store causes, not effects.** "Relay online" is canonical. "Gate open" follows from it and
  should be computed on load. A stored copy of derived data goes stale, and that includes
  `[Export]` values that a scene generator baked into a `.tscn`.

The test quits and continues at every save point. A bot that walks to a save station before
quitting hides this bug.

### 3. Events a state drops

A per-state `switch` handles the events its author thought of. Everything else is ignored, which
is right for most pairs and fatal for a few: winning, dying, a scene change, closing a dialogue.
Handle those globally before the per-state rules. Systems that start modal flows (dialogue,
cutscenes) should check the flow state, or queue until it is Playing. The test enumerates the full
matrix with `Enum.GetValues`; most of the work is deciding what every pair should do.

### 4. Delayed work that outlives its context

- `GetTree().CreateTimer(t)` keeps counting while the game is paused (`processAlways` defaults to
  `true`).
- A `Timeout` lambda that does not use `this` still runs after its node is freed.
- Projectiles and shells already in flight land after the boss is dead.
- A per-frame clock keeps running while the player is dead or talking.
- A warning marker freed in `Exit()` leaves the shell it announced still falling.

Tie the work to a node that pauses and dies with its context (a child `Timer`), pass
`processAlways: false`, or check the context when the delay ends. When an encounter ends, cancel
its in-flight hazards (a group such as `enemy_shots`). Gate per-frame progress on the flow state,
not only on distance.

### 5. Retry that leaves an encounter locked

Retry usually moves the player and refills health, and nothing else. Every lock (walls, doors,
barriers), one-shot trigger and running encounter that the death interrupted stays as it was.
Either respawn inside the lock, or have each encounter register a reset on `PlayerRespawned`:
reopen, re-arm, reset the boss, despawn reinforcements. The test must walk back in. A bot that
teleports after Retry hides this bug.

### 6. One-shot rewards and dead actors

An NPC whose conversation grants trust, scrap or an objective must not grant it twice: guard it
with a done flag in the saved state, or give the NPC a different conversation afterwards. A dead
body still has a collider, and knockback can slide it into a trigger. Charge stations, zones and
pickups check `IsAlive` before they act.

### 7. Content the interpreter skips

A data-driven runner (dialogue, waves, cutscenes) silently ignores any combination of fields it
does not expect: a `line` together with `end`, a `line` together with `branch`. A validator that
only checks links and exits passes. Either support every combination the loader accepts, or reject
it at load time. The test runs every file from every start node and asserts that each authored line
is shown: test coverage of content, not of code.

### 8. Engine defaults that are not neutral

| Default | Effect | Write instead |
|---|---|---|
| `InputEvent.Device` is 0 | An action event built in code with device 0 answers the first pad only. | `Device = -1`, "All Devices" in the Input Map editor |
| `CreateTimer(t, processAlways = true)` | Counts while the game is paused. | `processAlways: false`, or a child `Timer` |
| `Vector3.Zero` as "none" | A real position at the origin turns into "no position". | `Vector3?` or a flag |
| `GetSlideCollisionCount() > 0` | Every body in the mask counts, including the player and enemies. | Read `GetSlideCollision(i).GetCollider()` and filter |
| `OS.IsDebugBuild()` not checked | Probes and debug keys ship in the release build. | Guard them with `OS.IsDebugBuild()` |

### 9. What `_Ready` sees

`_Ready` runs inside `AddChild` when the parent is in the tree. A spawner that sets
`GlobalPosition` on the next line has already let `_Ready` read the parent's origin. Set
`Position = parent.ToLocal(at)` before `AddChild`.

`ChangeSceneToPacked` adds the new scene at the end of the frame. A `FlowChanged` emitted right
after it reaches nobody in that scene. Subscribers should call their handler once with the current
state in `_Ready`, or the emitter should wait for `SceneTree.SceneChanged`.

The same applies to values computed in `_Ready` before the node is moved to its checkpoint, and to
a node instanced with a rotation that the code assumes is zero. In the reviewed game the enemies
reset their rotation in `_Ready` and the player did not, so the player's model faced backwards in
the one level that placed it turned around.

## Writing strict tests

- **Enumerate, do not sample.** Use `Enum.GetValues<T>()` for states and events, ranges from
  `min - 1` to `max + 1` plus the extremes, every data file, every save point and several interrupt
  points. Use fixed seeds (`new RandomNumberGenerator { Seed = 1234 }`) and print the seed in the
  label.
- **Assert invariants, not internals.** "A win is never lost", "the second use changes nothing",
  "every line is shown". Only an invariant catches the case nobody listed.
- **One label per case.** Write `t.Check(ok, $"{state} + {e}")` or `t.Equal(expected, actual, label)`,
  so that a `FAIL` line reads as a repro.
- **Prove it can fail.** Run the test once against the broken code, or break the code on purpose,
  and see the `FAIL`. A test that cannot fail does not count. The catalog's own tests are checked
  this way.
- **Keep it fast and isolated.** Use short durations (0.2 s, not 1.6 s), restore
  `Tree.Paused = false` in `finally`, reset statics in the arrange step, and redirect save and
  settings paths (`user://test_*.json`) so the player's files are never touched.
- **Keep engine-free rules engine-free.** Pure classes (formulas, flow tables, campaign state) can
  run under xUnit in milliseconds. Nodes, timers, input and `_Ready` need the headless runner.

## Gotchas

- **Continue loads a world with a locked road** → an autosave ran inside the signal that triggered
  the beat. Save after the beat, and derive gates from progress when loading (§2).
- **Retry after a boss death: walls closed, boss inside** → the arena's lock has no reset and the
  checkpoint is outside. Reset on `PlayerRespawned` (§5).
- **The ending dialogue appears over the pause menu, and the win is ignored** → `CreateTimer` with
  the default `processAlways`, plus a flow state with no case for "won" (§3, §4).
- **Some lines are never shown, yet every dialogue test passes** → the runner checks `end` before
  showing the line, and the validator only counts exits (§7).
- **Only the first gamepad works** → `InputEventJoypadButton` built without `Device = -1` (§8).
- **A sound plays as UI instead of in the world** → `_Ready` read `GlobalPosition` before the
  spawner set it, and the audio code treats `Vector3.Zero` as "no position" (§8, §9).
- **Talking to an NPC again resets the objective and farms a stat** → the one-shot grant is not
  guarded by a saved flag (§6).
- **The game-over screen shows full health, or a zone fires after death** → the corpse slid into a
  trigger that does not check `IsAlive` (§6).
- **Clicking to close a dialogue also fires the gun** → gameplay input reads `IsActionPressed` on
  the same frame the modal closed. Require a fresh press, or ignore input for a short grace window
  after closing.
- **The cursor is visible after Continue until the first pause** → a late subscriber missed the
  state that was emitted before its scene existed (§9).
- **The checker flags `CreateTimer` in a UI or tool script** → a timer meant to run while paused is
  fine. Pass `processAlways: true` explicitly to record the choice. Files of classes that extend
  `SceneTree` are skipped.

## References

- Read `references/catalog.md` when you write a category's test or fix. It has, for all nine
  categories, the bug as found, Bad code, Fixed code and a `[GodotTest]` test that fails on Bad and
  passes on Fixed.
- Run `scripts/check_csharp_bug_patterns.py --help` before step 2. It is read-only, uses only the
  standard library, and exits 1 only with `--strict` when there are warnings.

## Related skills

- `godot-csharp-headless-testing`: the `GodotTestRunner.cs` that runs these tests, and xUnit for the
  engine-free ones.
- `godot-state-machines`: designing the machines that category 3 tests.
- `save-systems`: file format, slots, versioning and atomic writes. Category 2 covers *when* to save.
- `godot-signals-groups`: connecting and disconnecting signals, and event buses.
- `godot-agent-playtest`: bots that play the whole game. They miss these bugs when they teleport or
  save at convenient moments.
- `godot-csharp`: C# build, export and interop errors.

## Version notes

Last verified 2026-12-21 on Godot 4.8-stable .NET with .NET 10.

- Every catalog test fails on the Bad code and passes on the Fixed code in
  `tests/test_csharp_bug_patterns.py`. The checker runs end to end in
  `tests/test_check_csharp_bug_patterns.py`.
- `SceneTree.CreateTimer(timeSec, processAlways = true, processInPhysics = false, ignoreTimeScale =
  false)`: these are the defaults in 4.8.
- An action event with `Device = 0` does not match a joypad event from device 1 (catalog §8 checks
  this on 4.8). The Input Map editor stores -1.
- `ChangeSceneToFile`/`ChangeSceneToPacked` remove the current scene at once and add the new one at
  the end of the frame. Await `SceneTree.SceneChanged` to reach it.

Sources: [SceneTree](https://docs.godotengine.org/en/stable/classes/class_scenetree.html),
[InputEvent](https://docs.godotengine.org/en/stable/classes/class_inputevent.html),
[Pausing games](https://docs.godotengine.org/en/stable/tutorials/scripting/pausing_games.html),
[C# signals](https://docs.godotengine.org/en/stable/tutorials/scripting/c_sharp/c_sharp_signals.html).
