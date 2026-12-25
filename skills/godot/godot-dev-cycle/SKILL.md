---
name: godot-dev-cycle
description: >
  Test-first iteration cycle for Godot 4 games in GDScript or C#: one element per iteration
  (scene, script, resource, state, UI screen, system), a failing test first, the smallest change
  that passes, then a gate script that builds, imports, compiles, runs the GDScript and C# tests
  and smoke-runs the main scene. Use when building a Godot game step by step, adding a feature
  without breaking another, setting up tests and CI for a Godot project, or deciding how to test
  a new node. Not for writing test runners (`godot-gdscript-headless-testing`,
  `godot-csharp-headless-testing`), a whole game in one pass (`game-loop`) or a throwaway
  prototype (`prototype-fast`).
---

# Godot development cycle (4.x)

Grow a Godot game one tested element at a time, so it stays playable and every change is
proven before the next one starts. Targets **Godot 4.8**: GDScript, and C# on the .NET editor
with .NET 10. The gate needs Python 3.10+.

## The policy

1. **One element per iteration.** A scene, a script, a resource, a state, a UI screen or a
   system, small enough to state in one sentence: "the door opens when the player has the key".
2. **Red first.** Write the test that states that sentence, run it, and watch it fail for the
   reason you expect. A test that has never failed proves nothing.
3. **Smallest change to green.** Build the element with the skill that owns it
   (`godot-nodes-scenes`, `godot-state-machines`, `godot-ui-control`...), no more than the
   test asks for.
4. **Gate green before moving on.** `scripts/run_gate.py` must exit 0: build, import,
   compile, every GDScript and C# test, and a smoke run of the main scene.
5. **Look at it.** Play the scene; write down what only a person can judge (feel, visuals,
   sound) and whether it was checked.
6. **Commit one iteration.** One commit names the element and the test that proves it.
7. **Refactor only on green**, then run the gate again.
8. **Never start the next element on red.** If the gate stays red, fix it or go back to the
   last green commit.

An iteration is done when its test exists and was seen failing, the gate exits 0, the play
check is done or listed as pending, and the commit is made.

## When to use

- Building a Godot game feature by feature, or adding one feature to an existing game.
- Setting up tests, the gate and CI for a Godot project (iteration 0).
- Deciding which test proves a new node, scene, resource or system.

**Not this skill:** the runners and CI details for one language →
`godot-gdscript-headless-testing`, `godot-csharp-headless-testing`; an autonomous build and
playtest of a whole game → `game-loop`; a throwaway prototype → `prototype-fast`.

## Workflow

**Iteration 0, once per project:**

1. **Install a runner per language.** GDScript: copy `assets/test_runner.gd` (path relative to
   this skill) to `res://tests/test_runner.gd`. C#: copy `GodotTestRunner.cs` from
   `godot-csharp-headless-testing`'s assets folder to `res://tests/` and `dotnet build`. Both find tests by
   themselves, so later iterations only add files.
2. **Add a ready marker.** Print one line from the main scene's `_ready()`, for example
   `print("GAME_READY")` (C#: `GD.Print("GAME_READY")`), so the smoke stage can tell "booted"
   from "crashed quietly".
3. **Prove the gate can fail.** Add one trivial test, run
   `python3 scripts/run_gate.py <project> --marker GAME_READY` and see `Gate: PASS`; break
   the test, see `Gate: FAIL`, restore it.
4. **Wire CI.** Copy `assets/godot-ci.yml` to `.github/workflows/godot.yml`. Copy into `tools/`
   this skill's `scripts/run_gate.py` and the two checkers it runs: `check_godot_project.py`
   from `godot-nodes-scenes` and `check_scripts_compile.gd` from `godot-gdscript` (the gate looks
   next to itself first). Fill in the Godot version and checksum.

**Every iteration after that:**

1. Write the element's sentence and its test (`references/element-recipes.md` lists the
   test for each kind of element). Name the file after the element: `test_door.gd` or
   `DoorTests.cs`.
2. Run only that test and see it fail:
   `godot --headless --path . --script res://tests/test_runner.gd -- --filter door`
   (C#: `dotnet build`, then `--fixed-fps 60 --script res://tests/GodotTestRunner.cs -- --filter Door`;
   the C# runner waits in game time, so it need not wait for the clock).
3. Make it pass with the owning skill's patterns.
4. Run the gate: `python3 scripts/run_gate.py <project> --marker GAME_READY`. Fix the first
   `FAIL` line and run it again until `Gate: PASS`. `--list` shows what each stage would run;
   `--json` gives the result to another tool.
5. Play the scene, note what was checked, commit.

## Test layers

| Layer | Proves | GDScript | C# | Runs in |
|---|---|---|---|---|
| Logic | rules and maths with no nodes | a `test_*.gd` on plain objects | xUnit, `dotnet test` (gate stage `unit`) | ms |
| Node and scene | one scene's behaviour, signals, states | `test_runner.gd`, nodes under `t.scratch` | `GodotTestRunner.cs`, `[GodotTest]` | < 1 s |
| Integration | input, physics and several scenes together | `Input.action_press()` + `t.physics_frames()` | same calls in C# | seconds |
| Smoke | the game boots with no errors | gate stage `smoke` with `--marker` | same | seconds |
| Play check | feel, look, sound | a person, noted in the commit | same | minutes |

Most tests belong in the first two layers. Integration tests are worth their time for movement,
collisions and anything that took a bug to get right.

## Patterns

### 1. A test for one element

```gdscript
# res://tests/test_door.gd: found and run by res://tests/test_runner.gd.
extends RefCounted

func test_opens_only_with_the_key(t) -> void:
    var door: Door = load("res://world/door.tscn").instantiate()
    t.scratch.add_child(door)                    # freed after the test
    door.use_key(false)
    t.check(not door.is_open, "stays shut without the key")
    door.use_key(true)
    t.check(door.is_open, "opens with the key")

func test_opening_emits_once(t) -> void:
    var door: Door = load("res://world/door.tscn").instantiate()
    t.scratch.add_child(door)
    var count := [0]
    door.opened.connect(func() -> void: count[0] += 1)
    door.use_key(true)
    door.use_key(true)
    t.equal(1, count[0], "opened emitted once")
```

The context `t` has the same members as the C# runner's `TestContext`: `check()`, `equal()`,
`await process_frames()`, `await physics_frames()`, `await seconds()`, `load()`, `tree` and
`scratch`. An engine or script error logged during a test fails it unless
`t.expect_error("text")` announced it; a test that never finishes fails after `--timeout`
seconds (default 10).

The standalone checks other Godot skills ship (`godot-physics`' `test_physics.gd`,
`godot-2d-movement`'s `test_character_controller.gd`...) are `test_*.gd` files that extend
`SceneTree` and quit with an exit code. Drop them into `res://tests/` as they are: the runner
starts each in its own engine process and counts it as one test, which passes on exit code 0
with no error lines in its output.

### 2. Input and physics in a test

```gdscript
# res://tests/test_player_jump.gd
extends RefCounted

func test_jump_clears_a_crate(t) -> void:
    var level: Node = load("res://tests/levels/crate_gap.tscn").instantiate()
    t.scratch.add_child(level)
    var player: CharacterBody2D = level.get_node("Player")
    await t.physics_frames(10)                   # land first
    var start_y := player.global_position.y
    Input.action_press("jump")
    await t.physics_frames(2)                    # a press is read on the next physics tick
    Input.action_release("jump")
    var highest := start_y
    for i in 40:
        await t.physics_frames(1)
        highest = minf(highest, player.global_position.y)
    t.check(start_y - highest > 48.0, "jump rises above the 48 px crate")
```

Keep test levels in `res://tests/levels/`, built for one question each, so a test does not
break when the real level changes.

### 3. Reading the gate

```bash
python3 scripts/run_gate.py ~/games/my_game --marker GAME_READY
```

```
PASS    static      0.1s
PASS    build       2.3s
PASS    import      2.4s
PASS    compile     0.3s
PASS    gd-tests    0.4s  Results: 12 passed, 0 failed
PASS    cs-tests    0.5s  Results: 5 passed, 0 failed
SKIP    unit              no xUnit project
PASS    smoke       0.3s
Gate: PASS (7 passed, 0 failed, 1 skipped, 0 not run)
```

Stages run in that order and stop at the first `FAIL` (`--keep-going` runs them all). A stage
with nothing to check is `SKIP`, never a silent pass. `static` and `compile` use the
`godot-nodes-scenes` and `godot-gdscript` tools when those skills sit next to this one, as they
do in the Godot bundle. Exit codes: 0 pass, 1 a stage failed, 2 no `project.godot`, no Godot
binary, or C# without `dotnet` or a .NET editor.

## Gotchas

- **The new test passes before the feature exists** → it checks a default value or nothing at
  all. Make it fail first; if it cannot fail, it is not testing the sentence.
- **The gate passes, the game shows nothing** → the smoke stage only proves there were no
  errors. Pass `--marker` with a line the main scene prints, and test the scene itself.
- **A C# change has no effect in a test run** → Godot ran the previous assembly. The gate builds
  first; when running a runner by hand, `dotnet build` before it.
- **An input test passes or fails at random** → the press was released before a physics tick
  ran. `is_action_just_pressed()` still sees that tap on the next tick, but
  `is_action_pressed()` (a held jump, a charge) never does. Hold it for two physics frames, as
  in Pattern 2.
- **One test breaks the next** → it left nodes in the tree or changed a global (an autoload,
  `Engine.time_scale`, `get_tree().paused`). Put nodes under `t.scratch` and restore globals at
  the end of the test.
- **A test that expects an error fails** → the runner treats every logged error as a failure.
  Call `t.expect_error("part of the message")` before the line that logs it.
- **A C# test passes on its own but fails under the gate's `cs-tests`, around a wait** → the
  gate runs C# tests with `--fixed-fps 60`, so game time runs ahead of the wall clock. Wait in
  frames or game-time timers (`t.PhysicsFrames()`, `CreateTimer()`), never on
  `Time.GetTicksMsec()`.
- **A C# test passes in the runner but `cs-tests` fails on an `ERROR:` line** → the C# runner
  does not watch the engine log, so the gate scans its output, as the C# CI step does. Fix the
  error, or pass `--allow-error "part of the line"` when the test triggers it on purpose.
- **The `import` stage fails on `EditorSettings not instantiated yet when getting setting
  "export/android/..."`** → a harmless line the headless import prints for projects with an
  Android export preset; the gate ignores it. For another harmless line in your project, pass
  `--allow-error "part of the line"` rather than dropping the stage.
- **`Identifier "X" not declared` on a fresh clone or in CI** → the `class_name` cache is
  built by importing. The gate imports before compiling and testing.
- **`.NET: Failed to load compatible .NET runtime` although `dotnet build` works** → the .NET 10
  SDK lives in a user folder (`~/dotnet10`) and Godot looks for its runtime through
  `DOTNET_ROOT` or the system install, not `PATH`. Export `DOTNET_ROOT` to that folder (the gate
  sets it from the `dotnet` on `PATH` when it is unset).
- **`NETSDK1045: The current .NET SDK does not support targeting .NET 10.0`** → an older system
  `dotnet` comes first on `PATH`. Put the .NET 10 SDK first; Godot 4.8 projects target `net10.0`.
- **The `.NET` editor hangs or errors on a GDScript-only project in CI** → the mono build needs
  the .NET runtime even for GDScript. Install .NET in the job or use the standard editor.
- **Iterations keep getting bigger** → a test needs three new scenes to pass. Split the element
  and commit the smaller one first.

## References

- Read `references/element-recipes.md` when choosing the test for a kind of element: scene,
  script class, resource, signal, state machine, UI screen, physics body, animation, audio,
  autoload, save data. It holds the GDScript tests.
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to `project.godot`):
  every pattern and recipe here as a `[GodotTest]`, and the C# traps of the cycle.
- `assets/test_runner.gd` is the GDScript runner for iteration 0; `assets/godot-ci.yml` is the
  GitHub Actions job; `scripts/run_gate.py --help` lists every stage and option.

## Related skills

- `godot-gdscript-headless-testing` and `godot-csharp-headless-testing`: why Godot exits 0 on
  errors, how a runner counts failures, `await` traps and the CI step for one language. This
  skill owns the project's runners and gate; those two explain what the runners do.
- `godot-nodes-scenes`, `godot-signals-groups`, `godot-state-machines`, `godot-ui-control`,
  `godot-physics`: the patterns each iteration builds with.
- `game-loop`: autonomous build-and-playtest rounds; in a Godot project each round can end with
  this gate.

## Version notes

Last verified: 2026-12-19 on Godot 4.8-stable (standard and .NET editors) with .NET 10: the gate,
the runner and every pattern and recipe run in `tests/test_run_gate.py` and
`tests/test_csharp_dev_cycle.py`.

- The runner catches script errors with `OS.add_logger()` and a `Logger` subclass, which exist
  since Godot 4.5. On 4.4 and older, remove `ErrorCatcher` and rely on the timeout.
- `Array.find_custom()` (used by `t.expect_error()`) exists since 4.4.
- Standalone checks run through `OS.execute_with_pipe()` with `blocking = false`, which exists
  since 4.4, and `OS.get_process_exit_code()`.
- `--scene`, `--fixed-fps`, `--quit-after` and `--import` are in the 4.8 command line.

Sources: [Command line tutorial](https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html),
[Logger class](https://docs.godotengine.org/en/stable/classes/class_logger.html),
[OS.add_logger](https://docs.godotengine.org/en/stable/classes/class_os.html).
