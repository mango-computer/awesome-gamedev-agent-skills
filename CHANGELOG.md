# Changelog

Notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and releases use [semantic versioning](https://semver.org/).

## [Unreleased]

### Added

- `godot-csharp-dialogue`: a visual-novel dialogue box for Godot 4.8 C# as a reusable
  component, built in layers on the `godot-csharp-state-machines` template. An engine-free core
  reads JSON conversations (lines, choices with conditions, story variables set atomically,
  read-only game variables, commands, branches, waits and awaits), checks them with a validator,
  and types each line in runes with BBCode, `[pause]`, `[speed]` and punctuation pauses. Its
  states (`closed`; `open` with `holding`, `typing`, `shown`, `choosing`) derive from one
  `DialogueState` that applies the input grace and restarts on a second stop of its kind; a
  `DialogueFlow` façade settles each request in a fixed order, so a command stops the cursor and
  the next line reads what the game did, and a game adds states by inheriting it. A
  `DialogueController` node turns events into signals and hands commands to `DialogueListener`
  nodes; a passive `DialogueBoxView` fits the font to the box and takes its look from a
  `DialogueStyle` resource. Lines, expressions and conditions read the game's state machines with
  `$name.Property` (the active state, a state's or the model's getters, read-only, checked when a
  dialogue opens). Every Godot tag counts as Godot 4.8 counts it for the typewriter (images, breaks,
  `[char]`, invisible marks, list ends, drop caps; measured against `GetTotalCharacterCount()`), custom
  `RichTextEffect` tags installed in the view are markup, the style sets the text and name fonts, the
  text outline and the line spacing, and expressions take an inline conditional for plurals
  (`{n == 1 ? 'time' : 'times'}`). Save and load mid-line replay what a view needs. Tests: an xUnit
  suite with an exhaustive explorer of action pairs and invariants, and engine tests that check
  the rune count against `RichTextLabel` and every shipped line in every style.
  `tests/test_csharp_dialogue.py` builds the assets and runs both.
- `godot-csharp-state-machines`: state machines for Godot 4.8 C# projects on an engine-free
  core that manages states it does not know. Each state is injected under an id
  (`Add(id, state, parent)`) and declares its own entries: from which states, on what condition
  or event, with what priority and guards. The first entry that holds decides and keeps its
  state while it holds, so a new state touches no other state's code; states can be added and
  removed while the game runs (an ability a pickup grants, an enemy put to sleep), and removing
  the active one leaves it for its parent's initial state. All of an actor's logic lives outside
  the node: an engine-free model, states over that model, and a `Step(input, senses)` that
  returns the orders for the body, so the node only reads the controls and its measurements,
  applies the orders and calls `MoveAndSlide()`. Typed record-struct events, pushdown with
  suspend and resume, and nested states follow statechart rules (run to completion, exit and
  entry through the common ancestor). A non-generic `StateMachineNode` ticks the machine and
  emits `StateEntered`, `StateExited`, `StateChanged` and `TransitionBlocked`; editor connections
  reach it through `Fire(name)`. The core ships with its own xUnit suite that runs without Godot,
  a transition log, metrics, a Mermaid diagram, a debug label and `fsm_` telemetry events; each
  actor's logic is tested with xUnit through a small simulated body, without fakes.
  `godot-state-machines` links to it for C# projects. An optional stats module sits beside the
  machine: a `StatSheet` of stats and pools by id (speed, gravity, health, stamina...), modifiers
  (flat, percent, multiplier, and `Decorate`, a function that wraps the value) that states own
  from `Enter()` to `Exit()` or that last a few seconds (pickups), optional features injected by
  id (sanity with panic), metrics, and a `StatsTelemetry` bridge (`fsm_modifier`, `fsm_stats`).
  The machine's node is the hub: with the module, a partial part of `StateMachineNode` emits the
  stats signals once per step beside `StateChanged`, and world objects are triggers that
  `Send()` events to it (a pickup is used up only if a state handled it; a root "alive" state
  takes them and a dead actor picks nothing up). A 3D test bench (a player with two
  machines, abilities, weapons and stats; an enemy put to sleep by injecting a state) shaped it: hits
  recorded by physics callbacks are handed to the next step, one-off orders given between steps
  wait until a step hands them out, a family of states is one class under several ids, a state
  that arrives pushed or not leaves the matching way, and a buffered press is consumed only when
  its transition will be tried. A review for production made the core hold together when a state
  or a listener throws: the step finishes (the remaining hooks, the stack, the listeners, the
  queue) and then the first exception is thrown again. It also fixed these cases:
  - Restarting a pushed state keeps its push.
  - Removing a state with pushes above and below it ends every one of those pushes.
  - A listener that retries every refusal is cut after a bounded number of queued requests,
    instead of freezing the game.

  The graph is now declared and checked:
  - Each state lists in `Exits()` where its own `To()` or `Push()` leads. `Start()` checks the ids,
    `Remove()` keeps their targets, and `ToMermaid()` draws them. A strict machine (the default)
    refuses an exit that neither side declares, so "from a only to b" holds.
  - `Describe()` returns the composition as data: entries in evaluation order, exits and guards.
    A composition test per actor asserts that no two entries tie on priority from the same
    states, that every state is reachable, and that no guard names an unknown id.
  - Exits carry an optional cause.
  - `Done` from the initial state is refused instead of silent.
  - Removing a state that a push brought in pops back to what it interrupted.
  - The composer's guards are kept by id.

  The stats sheet's `Flush()` lets listeners change the sheet; their changes are reported on the
  next flush. It does not report a modifier that came and went within one step, and one listener
  that throws does not silence the others. Telemetry summaries count since the previous row, so a
  moved node writes rows that add up.

  The machine's node publishes once per tick, after the body moved. The actor holds its tick with
  `Hold()`, and the transitions and stats come out together after `MoveAndSlide()`: a listener
  sees the body where it ended up, and its `Send()` is an ordinary send.
  - Each C# listener runs on its own, so one that throws is reported and the others still hear.
  - Telemetry rows name their actor and count refusals by reason.

  `machine.Handle<T>("alive", ...)` attaches an event handler to a state from the composition, so a
  new world trigger is one line there and no state's code changes.

  `FsmMonitors` puts a machine's transitions, refusals, loops and stack depth in the debugger's
  Monitors tab. The nodes are `[GlobalClass]`. The docs show how to read mouse-bound presses in
  `_UnhandledInput`, so a click on the HUD neither fires nor attacks.

  Tuning can live in `[GlobalClass]` Resources whose defaults come from the engine-free class, so a
  `.tres` stores only what it changes; engine tests check that every number is exported and
  reaches its field. The HUD's bars are Godot's own (`ProgressBar`, `TextureProgressBar`), and a
  power's bar reads the time left from the sheet instead of counting its own.

  `Lasted(seconds)` ends a state's timer on the step its time is up (summed steps round down, so
  `TimeInState >= 0.2` waited a step more), and the docs cover big steps and an entry that would
  swallow a press for a state that is already active.

  Saves in the middle of an action: `Snapshot()` keeps the clock, every state's time, the pushes
  and the fields of `IPersistentState` states, and `Start(snapshot)` puts a stopped machine back
  there without calling `Enter()`, so nothing is spent twice; `StateMachineNode.Run(machine,
  snapshot)` lets listeners hear the restored states. `StatSheet.Snapshot()` and `Restore()` bring
  back bases, pools and modifiers with their time left (a function decorator through a factory).
  All of it serializes with `System.Text.Json`. `Received` reports every event that reaches a
  machine from outside a step, so a recorder can write down what enters an actor's logic and a
  replay can play a crash again in a unit test.

  The docs give a suspension policy for a state pushed on top (a mount: each state gives back what
  it holds and takes it again on resume), a test that pushes an empty state over every state, and
  freezing an actor with Godot's `ProcessMode` (dropping the hits it reports while frozen).
  Movement modes declared by states and an open list of interaction kinds keep new ways of moving
  and new things to use out of the core.
  For more than one player, each actor reads its own input source, names its machines and
  registers itself, instead of reading the global `Input` and being "the first node of a group".
  A seeded bot played the test bench for hours with an oracle checking the machines against the
  engine on every tick. It found six faults the tests missed and led to two rules: a refused
  `Restart()` keeps a timed state a step past its time, and a replay starts its machines before
  the first step's events. `testing.md` lists the checks that paid off.
  Exploring every pair of actions in every situation on the simulated body (with saving and
  continuing on each branch) found two more, and one changed the core: a refused entry (a guard,
  an undeclared exit) is reported and the next true entry gets its turn, where it used to end the
  step's decision (a dash refused for stamina kept a tired player running). A loaded machine is
  started before a state is removed from it, so its snapshot never names a state that is gone.
- `godot-csharp-bug-patterns`: nine bug patterns from a review of a finished Godot 4.8 C# game
  (36 confirmed bugs behind a green test suite). The patterns are values outside their range,
  autosaves in the middle of a beat, events a state drops, delayed work that outlives its context,
  a retry that leaves an encounter locked, one-shot rewards and dead actors, content the interpreter
  skips, engine defaults that are not neutral, and what `_Ready` sees. Each pattern has a rule, plus
  Bad, Fixed and `[GodotTest]` code in which the test fails on Bad and passes on Fixed. A read-only
  checker flags the shapes that grep can find.
- `godot-csharp-headless-testing`: Godot C# tests that run headless and in CI. A bundled
  C# runner exits 1 on a failed check, a thrown exception or a hung await, and xUnit covers
  engine-free logic with `dotnet test`. The runner collects and finalizes the
  Godot objects the tests made from C# before it quits, so a passing run no longer aborts at
  exit.
- `godot-android-performance`: a repeatable process for a Godot game that is slow, freezes
  or closes itself on Android devices. It measures on the device, classifies the failure,
  isolates it one test at a time and verifies the fix. It includes an on-device `PERF` log
  autoload, simpleperf and `dumpsys activity exit-info` recipes, runtime flags for bisecting,
  and a project checker for 3D textures without GPU compression or mipmaps, x86 libraries in the
  APK, FSR with the Mobile renderer, ETC2/ASTC off and the pipeline cache.
- `godot-navigation`: pathfinding with `NavigationRegion2D/3D` and `NavigationAgent2D/3D`,
  baking for the body's size, avoidance, obstacles and links, and `AStarGrid2D` on tile grids.
  It covers the 4.5+ asynchronous map sync that leaves early paths empty, and includes a
  headless check that regions are baked and every agent can reach the targets you mark.
- `godot-particles`: `GPUParticles` and `CPUParticles` effects in 2D and 3D: one-shot bursts
  that free themselves, pooled emitters, intensity without restarts, sub-emitters, collision,
  trails, flipbooks and CPU fallbacks. A headless check finds emitters that draw nothing, 3D
  colours the material ignores, broken sub-emitters and features the Compatibility renderer lacks.
- `godot-localization`: `tr()` and `tr_n()` with CSV (plural and context columns) or gettext
  files, a saved language setting, text that follows language changes, pseudolocalization,
  font fallbacks and right-to-left layout. A headless check reports missing translations,
  mismatched placeholders, unknown keys in scripts and scenes, and unregistered CSV files.
- `godot-state-machines`: state machines in Godot 4.8, from `enum` and `match` to reusable
  `StateMachine` and `State` nodes. States return the next state, transitions requested from
  `enter()` wait their turn, and `locked` and `force` cover cutscenes and restarts. A full
  player (idle, run, jump, fall, dash with coyote time), pause pushed on top of play, a nested
  Grounded state and timed steps with `await` are included. A headless check reports machines
  that never start, states that run while inactive and states that flip back and forth.
  `game-ai` still chooses between FSM, behaviour tree and utility AI, and now links here.

- `godot-dev-cycle`: a test-first development cycle for Godot games in GDScript or C#. One
  element per iteration, a test seen failing first, then a gate script (`run_gate.py`) that
  checks paths, builds C#, imports, compiles GDScript, runs the GDScript and C# test runners
  and smoke-runs the main scene with a ready marker. It ships a GDScript runner that finds
  tests by itself and fails a test on any logged script error, test recipes for scenes,
  rules, resources, UI, animation, autoloads and save data in both languages, and a GitHub
  Actions template.

- `godot-telemetry`: gameplay telemetry for Godot 4.8 in GDScript and C#. A `Telemetry` autoload
  writes versioned JSON Lines to `user://` with opt-in consent, an opt-out that deletes the logs,
  per-session sampling and flush on quit or mobile suspend. `analyze_telemetry.py` turns the logs
  into per-level funnel, death, quit, frame-time and hitch findings, and
  `references/event-schema.md` is the contract the other skills log against.
- `godot-agent-playtest`: bots play a Godot 4.8 game headless in GDScript or C# (route replay, a
  seeded explorer, a navigation goal seeker) with stuck and softlock detection and a JSONL run
  log; `playtest_report.py` judges performance, functionality and experience proxies.
- `player-experience`: how a game feels to play, measured. Behavioural proxies from an event
  stream (time to first success, chosen retries, quit points, death clusters, hint use, idle,
  pace), a skippable in-game micro-survey and the ethical limits, with GDScript and C# code.
- `adaptive-difficulty`: when and how a game should adapt to the player, with sourced examples
  and the evidence on player perception, plus a skill estimator and a bounded director with
  hysteresis, cooldowns, per-level Resources and logged changes, in GDScript and C#.
- `interactive-drama`: cinematic choice-driven dramas in Godot: a beat graph in JSON, timed
  choices, fail-forward quick-time events, a flowchart record, mid-branch saves, and
  `check_beat_graph.py`, which walks every branch for dead ends and unreachable endings.

### Changed

- `godot-csharp-state-machines` testing: check that every scripted break (mutation) still finds
  its code before running any, and read a combination only the game reaches as a question: a
  timing the explorer never had (the shotgun's wait) made a legal one look like a fault.
- `camera-systems`: behind and first-person views over world-space game logic (the camera keeps
  its own heading and the controls become a move turned by it and a point ahead to face, so the
  logic does not change), hiding the player's head from the first-person camera with a render
  layer, and `screen_relative` on injected mouse motion in tests. From the FSM Lab's cameras.
- `godot-animation`: an upper-body layer (a `Blend2` filtered from the chest bone down, so the
  legs walk while the arms aim), recoil as a `SkeletonModifier3D` that adds to any clip, and a
  clip made from another by replacing a few bones' keys; GDScript run on a synthetic skeleton,
  C# in a test. From the FSM Lab's ranger.
- Character kits, from putting a Quaternius ranger on the FSM Lab's logic: `godot-animation`
  merges clips from separate animation files on one rig, fits a clip to a state's duration and
  documents the importer's loop names (`Idle_Loop` imports as a looping `Idle`, checked on a
  generated glTF); `godot-3d-essentials` moves outfit pieces onto the body's skeleton (glTF skins
  bind by bone name) and cuts a base body down to its head so the skin does not poke through
  the clothes; `godot-csharp-state-machines` swaps the actor's body behind an interface, with the
  rig listening to `StateChanged` and connecting on the actor's `ready`; `godot-csharp` explains
  an intermittent segfault on exit (the .NET finalizer after mesh arrays were copied while
  playing): bake such work in a tool, and do not force a collection, which broke cached C#
  resources.
- `godot-physics` gotchas, measured on Godot 4.8 with Jolt: a frozen `RigidBody3D` let go right
  after it moved keeps the speed of that move (a crate flew through the walls at about 200 m/s),
  teleporting a kinematic body drags or launches what touches it (500 m/s), and a
  `CharacterBody3D` running on a light body takes it as a moving platform (19 m/s).
- `godot-dev-cycle`'s gate runs the C# engine tests in game time (`--fixed-fps 60`). In the FSM
  Lab, 47 engine tests went from 89 s to 3 s.
- `godot-telemetry` keeps the last quarter of `max_session_bytes` for core events, in GDScript and
  C#, so verbose rows can no longer crowd out errors, deaths or the end of a level.
- **Every Godot skill now has a tested C# version** in its `references/csharp.md`, with C#
  twins of the copy-ready templates, and the checkers that read scripts also read `.cs` files.
- `procedural-gen` covers block (voxel) worlds in Godot: chunk data, face-culled meshes that
  Godot draws the right way round, and loading chunks around the player on worker threads,
  in GDScript and C#. Measured on Godot 4.8: culling removed 94 % of the faces, and C# built
  the meshes about 15-20 times faster than typed GDScript. `godot-csharp` now says when that
  is worth a rewrite.
- **Godot examples now come in GDScript and C#.** `docs/CSHARP-EXAMPLES.md` sets the rules,
  `tests/csharp_harness.py` builds and runs the C# versions on the Godot 4.8 .NET editor, and
  a new CI job runs them. `godot-state-machines` is the first skill with a full C# reference
  and C# templates. CONTRIBUTING now asks for both languages, a test for every example that
  was seen failing once, and one green change at a time.
- `godot-signals-groups` now helps pick the right signal: a table of the kinds of signals
  (built-in, lifecycle, custom, event bus, `Resource.changed`, awaited, editor connections,
  notifications) and a reference with the common built-in signals of 4.8 by node family. Each
  entry says what it is for and what keeps it silent (looping clips, `stop()`, picking in a
  `SubViewport`, custom resources). It adds a value that announces its changes and a
  direct call / signal / group / event bus decision table.
- Godot skills gained patterns and traps for polish and structure. `godot-nodes-scenes` adds
  a pause menu that keeps working, a loading screen that fades and loads in the background,
  and one-job autoloads. `godot-2d-movement` covers `reset_physics_interpolation()` after a
  teleport, moving platforms on physics ticks and a swappable input "brain". `godot-ui-control`
  covers pixel-art filtering and integer scaling, and `godot-gdscript` covers Inspector
  tooltips and units, typing as a project rule, and `@tool` previews.
  `godot-audio` adds `AudioStreamRandomizer`, `godot-resources` keeps settings in the resource
  and state on the node, `godot-animation` times hitboxes in the clip, and `game-feel` adds
  invincibility frames.
- **Skills start on their own more often.** The README and install guide give one line to add
  to your project's `AGENTS.md` (or `CLAUDE.md` / `GEMINI.md`) so the agent opens the router
  first, plus a prompt that installs the library and adds the line for you.
- The router lists every skill by name again, for apps that hide or cut skill descriptions,
  and tells the user which skill it is using.
- Unity 6.7 LTS is the baseline for new Unity projects; 6.3 LTS stays supported for existing
  ones. The Godot skills were re-checked on Godot 4.8.
- Game Loop reports passes used at hand-over and its journal guide is shorter.
  `prototype-fast`, `game-feel` and `performance-optimization` get their concrete checks back.
- Clearer README and site text, a 3.0 share image for the site, and documented Codex plugin
  installs.
- **The new Godot skills log to one event contract.** `godot-agent-playtest`,
  `player-experience`, `adaptive-difficulty` and `interactive-drama` follow
  `godot-telemetry`'s schema: core events keep their meaning, and each skill's own events carry
  its prefix (`playtest_`, `experience_`, `difficulty_`, `drama_`). Durations are integer
  milliseconds. `player-experience` reads telemetry logs directly, and the difficulty director
  sends its changes through `Telemetry.track`.
- `godot-dev-cycle`'s runner also runs the standalone `extends SceneTree` checks other Godot
  skills ship, each in its own engine process. Its gate reads the C# test log for engine
  errors, and finds its two checkers when copied into a game's `tools/` folder.
  `godot-gdscript-headless-testing` explains runners; `godot-dev-cycle` owns the project's
  runner and gate.
- `godot-telemetry` no longer reports a held key, button or stick as hesitation.
- **Every Godot fact in the engine-neutral skills is now verified on Godot 4.8.** Snippets,
  defaults and behaviour in input, platformer, game-feel, level design, procedural generation,
  tower defense, card games, audio, visual novels, dialogue, cameras, FPS, game UI, asset
  pipelines, saves, physics tuning, game AI and performance were re-run headless on 4.8 or
  checked against the 4.8 class reference and source, with new `tests/test_godot48_*.py`
  modules. Fixes found on the way: level-design's jump measurement counted from the key press
  instead of takeoff; the camera look-ahead snapped instead of easing; game-feel's white flash
  used `modulate`, which cannot brighten; two audio snippets did not compile; a save snippet
  did not restore its seed; `AStarGrid2D.update()` only clears solids after a region change; Movie
  Maker crashes under `--headless` on 4.8; `get_display_safe_area` now covers macOS.
- CI runs the GDScript tests of the new skills and the 4.8 modules on the Godot 4.8 job.

## [3.0.1] - 2026-12-14 — One project download

### Changed

- The [quick start](README.md#quick-start) installs the full library and router for
  the current project. A single [project download](docs/INSTALLATION.md#new-project-no-terminal)
  includes the same skills for apps that read project folders.

## [3.0.0] - 2026-12-14 — Game Loop

**Make a game from a prompt.** Tell your coding agent what you want to play.
[Game Loop](README.md#game-loop) can choose an engine, build the game, try the controls
and use each playtest to decide what to improve next.

### Added

- **[Game Loop](skills/workflows/game-loop/SKILL.md)** builds a playable game from a
  short idea and improves it through playtests. Five effort settings range from Quick
  Play to Ultra. Longer runs can resume with an optional local journal that tracks the
  best build, remaining budget, rejected experiments and file fingerprints. Optional
  snapshots recover the baseline or any kept version of a single-file game without
  overwriting changes.
- **[Game Visuals](skills/disciplines/game-visuals/SKILL.md)** translates plain-language
  art direction into lighting, material and effect choices for the target device.
- **[Web Game Playtest](skills/web-engines/web-game-playtest/SKILL.md)** replays keys,
  clicks, timed holds, taps, continuous drags and reloads on a local site or offline
  HTML file. Save plans, screenshots, optional video, errors and a report for Game Loop.
- **Starter downloads:** project folders for Codex and Claude Code, individual skill
  ZIPs and a portable plugin (replaced by one project download in 3.0.1). The
  `game-starter` Claude Code plugin bundles the three new skills: Game Loop, Game
  Visuals and Web Game Playtest.
- **Search and routing.** The catalog now has 82 skills plus the router. Search
  understands everyday questions and descriptions of a look. The site's `llms.txt`
  links to the skill guides for AI tools. We [checked routing](evals/GAME-LOOP.md) across 410 requests.

### Changed

- The router distinguishes whole games, prototypes, questions, single fixes and
  playtests. Specialist guides use available tests and preserve creative choices.
- Game feel examples preserve camera offsets, sprite scale and the speed in effect
  before an impact. The Godot UI examples handle empty screen measurements during
  rotation and a missing focus target when a dialog closes.
- [Version support](docs/VERSION-SUPPORT.md) reviewed 2026-12-14. New projects target
  Godot 4.8 with .NET 10 for C#, Unreal Engine 5.9, Unity 6.3 LTS 6000.3.30f1, Phaser
  4.3.0, Ebitengine v2.10.7 and Defold 1.14.2. Roblox tools include Luau 0.750,
  luau-lsp 1.71.0, selene 0.33.0 and Lune 0.11.2. Existing projects keep their versions.
- The November review covered PixiJS 8.23.0, Ren'Py 8.6.2, Yarn Spinner 3.3,
  Cinemachine 3.1.8, PhantomCamera v0.12 and python-tcod 21.2.5.
- **Install docs:** current Claude.ai plans and admin settings, Devin Desktop's Devin Local agent
  (`/skill-name`, `.devin/skills/`), how the `skills` CLI shares one copy from `.agents/skills/`,
  and the Codex skill-listing budget. The site's install pages name each agent's skills directory.
- **Evals:** compare a description change over three runs per side without copying a failing
  prompt's words, and give new skills a with/without outcome check.

### Fixed

- Phaser HUD initialization and repeat jump input, Godot audio bus and disconnected
  animation checks, Roblox tag cleanup, and runtime errors hidden by successful Defold exits.
- PixiJS drags now track one pointer in a scaled world. The three.js recovery example waits
  for a restored WebGL context and checks that rendering resumes.
- Site checks now measure decoded metadata and report missing canonical links cleanly.
- **Godot:** the check runner no longer flags valid `@abstract` scripts on 4.8; corrected
  `@onready` timing, `CharacterBody` floating mode, lightmap and camera-attribute settings,
  multiplayer authority and RPC checksums, `LIGHT_COLOR`, export filters and exported `.tres`
  secrets.
- **Unity and Unreal:** `unity build --output`, the `navmesh bake_surfaces` stub, what
  `settings.physics set` can change, missing `using` lines, IL2CPP stripping levels, iOS On-Demand
  Resources deprecation; Unreal 5.8 doc links pinned so they no longer open the 5.9 docs.
- **Web and other engines:** Phaser 4 removed APIs and mask limits, Arcade debug defaults and the
  collision-category limit, PixiJS `interactive` and cached-texture cleanup, three.js
  gltf-transform instancing and pruned marker nodes (`--join false --prune false` keeps them),
  three.js WebGPU limits, Ebitengine volume above 1, checker deprecations and stable-Go CI,
  Defold build variant, log check, `require` paths and comma-separated `include_dirs`, Bevy's
  Rust 1.97.1 minimum, LÖVE's 128-level push stack, legacy pygame on Python 3.14+.
- **Roblox:** `PreRender` instead of `RenderStepped` for new code, deprecated selection-group
  methods and which PhysicsService methods are deprecated, screen actions on the Input Action
  System (ContextActionService binding is planned for deprecation), the
  `PlayerScriptsUseInputActionSystem` setting, `PlayerCharacterDestroyBehavior` `Default`
  behaving as `Enabled` since 2026-11-11, TestService, Performance Simulator, automated
  data-erasure (RTBF) templates, Studio MCP data scopes.
- **Disciplines, genres and workflows:** Steam review times, itch.io disclosure scope, trust notes
  for third-party pages, Pillow helpers that run with `uv run` or a venv, the fbm noise range, the
  safe-area fallback and the platformer jump fix.
- **Router and contributing guide:** section references point at the right steps.

## [2.0.0] - 2026-11-11

### v2 quality release

- **Every skill rewritten to Anthropic's skill-authoring guidance:** a description that says what
  the skill is for and which neighbour handles the rest, one `## Gotchas` section, a final check the
  agent runs itself, editor clicks with a file, code or CLI alternative, contents lists on long
  references, and dated `## Version notes`.
- **Clear ownership for requests two skills both claimed** (behavior trees, coyote time, Unity 2D
  physics, procedural generation vs roguelike vs card games, RPG vs survival inventory, Roblox
  replication), followed by the router and every description.
- **Shorter descriptions:** the full pack lists 29,866 characters, so it fits agents' skill
  listing budgets.
- **Router:** reads the project's pinned engine version first, warns when the project is newer
  than our baseline, and hands live-editor work to official vendor tools (Unity, Roblox, Epic,
  OpenAI game-studio) when they are already installed.
- **Engine baselines refreshed and verified 2026-11-11:** Godot 4.7.2, Unity 6.3 LTS, UE 5.8,
  Phaser 4.2.1, PixiJS 8.22.0, three.js r187, Bevy 0.20.1, Defold 1.14.1, Ebitengine 2.10.6,
  LÖVE 11.5, pygame-ce 2.5.8.
- **New check tools:** five headless GDScript check runners in the Godot skills, a jump tuner for
  `platformer`, a wave-curve checker for `tower-defense`.
- **Measured:** trigger evals and outcome A/B tests, with results in `evals/RESULTS.md`.
- New skills: `unity-build-size` ([#41](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/41))
  and `game-docs` ([#35](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/35)),
  both upgraded and A/B tested before merging. 79 skills in total.
- Validator fix for link-like code inside fences ([#48](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/48)).

### Added

- Trigger evals: `evals/triggers.json` (366 prompts), `evals/README.md` and `evals/RESULTS.md`; `scripts/run-trigger-evals.py`
  checks it offline and scores skill descriptions with any judge command (`claude -p`,
  `codex exec -`). CI runs the offline check.
- Validator warnings for the new writing rules: no `Not for` clause in the description, no
  `## Gotchas` heading, a long reference without a contents list, a reference that links to
  another reference. `--strict` makes them errors.
- `CHANGELOG.md`.
- `ai-behavior-trees-utility-ai`: engine-neutral behavior trees and utility AI
  ([#12](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/12)).
- Five Roblox skills for UI, networking, characters, physics and Studio workflows
  ([#10](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/10)).
- `godot-gdscript-headless-testing`: GDScript tests that run headless and in CI
  ([#16](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/16)).
- Project check scripts for Godot, Unity and Steam builds that catch broken references
  before the project is opened ([#21](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/21)).
- Ebitengine: the `ebitengine-game` skill and an Ebitengine bundle
  ([#22](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/22)), with
  follow-up fixes ([#24](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/24)).
- `defold-core` and Defold routing ([#25](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/25)).
- `roblox-simulator-economy` ([#32](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/32)).
- `create-game-assets` with asset reports and preview sheets, a version support page and
  agent UI metadata ([#9](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/9),
  bringing in [#8](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/8)).
- A documentation site generated from skill frontmatter, built in CI
  ([#7](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/7)).
- Install docs for the Oh My Pi agent ([#13](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/13)).
- Router guidance for custom and proprietary engines, wall slide and wall jump in
  `platformer`, and new Phaser and three.js gotchas
  ([#34](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/34)).
- A sponsors section in the README ([#50](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/50),
  [#51](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/51)).

### Changed

- Every skill now uses only `name` and `description` in its frontmatter, and engine baselines
  moved to current releases ([#9](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/9)).
- Content refresh against official engine docs and vendor skills
  ([#17](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/17)).
- `bevy-ecs` updated to Bevy 0.20 ([#18](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/18)).
- All skills, the router and the docs checked again against the latest stable engines on
  2026-10-24 ([#26](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/26)).
- Outdated skill content updated for Godot 4.7, Unity and Unreal 5.8
  ([#47](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/47)).
- The README states the skill count the same way everywhere
  ([#14](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/14)).
- Contributor docs (`docs/SKILL-FORMAT.md`, `CONTRIBUTING.md`, the skill template) describe the
  new writing rules: `Not for` clause, `## Gotchas`, a runnable final check, when to read each
  reference, contents lists, dated `## Version notes`, and trigger evals for new skills.

### Fixed

- `tower-defense` now implements the targeting modes it advertised, plus version gotchas for
  Godot scene changes, Unity Domain Reload and tilemap refreshes
  ([#4](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/4)).
- The validator enforces the frontmatter portability rules it documents
  ([#6](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/6)).
- Runtime examples that kept stale state or broke when combined; the site generator no longer
  deletes output it does not own ([#39](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/39)).
- Issues 27 to 31: Phaser keys stuck down, three.js timer and pixel-ratio problems, and a false
  GPU readback warning in the Ebitengine checker
  ([#34](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/34)).
- The validator no longer treats link-like code inside fences as a link
  ([#48](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/pull/48)).

## [1.1.0] - 2026-06-26

66 skills and the router.

### Added

- Four cross-engine disciplines: `game-feel`, `game-ui-ux`, `camera-systems` and
  `performance-optimization`.
- One-command install as a Claude Code plugin, with skills grouped by category in
  `.claude-plugin/marketplace.json`, and the `npx skills` installer.
- A project banner in the README.

### Changed

- Agent compatibility docs cover more agents, including Antigravity.

## [1.0.0] - 2026-06-25

First stable release: 62 skills and a master router.

### Added

- Engine skills for Godot (15), Unity (8), Unreal (6), the web (6: Phaser, PixiJS, three.js)
  and other engines (5: Bevy, pygame, LÖVE, Roblox).
- Nine disciplines, nine genres and four workflows (game jam, fast prototypes, Steam and itch.io
  publishing).
- `router/SKILL.md`, which detects the engine and task and loads only the skills needed.
- The authoring standard, the skill template and `scripts/validate-skills.py`.

[Unreleased]: https://github.com/gamedev-skills/awesome-gamedev-agent-skills/compare/v3.0.1...HEAD
[3.0.1]: https://github.com/gamedev-skills/awesome-gamedev-agent-skills/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/gamedev-skills/awesome-gamedev-agent-skills/compare/v2.0.0...v3.0.0
[2.0.0]: https://github.com/gamedev-skills/awesome-gamedev-agent-skills/compare/v1.1.0...v2.0.0
[1.1.0]: https://github.com/gamedev-skills/awesome-gamedev-agent-skills/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/gamedev-skills/awesome-gamedev-agent-skills/releases/tag/v1.0.0
