---
name: adaptive-difficulty
description: >
  Adaptive difficulty for single-player games, engine-neutral with Godot 4 GDScript and C#:
  decides whether and how to adapt (assist options, hidden assists, mercy offers, a skill
  estimator, a pacing director) and builds a bounded difficulty director with hysteresis,
  per-level Resources, logged changes and simulated-player tests. Use for dynamic difficulty
  adjustment (DDA), rubber-banding, assist mode, "too hard" or "too easy", players quitting at
  one spot, mercy rules or tuning challenge to the player. Not for enemy decision-making
  (`game-ai`), authored pacing and teaching (`level-design`), coyote time and jump forgiveness
  (`platformer`) or PvP matchmaking.
---

# Adaptive difficulty

Keep each player where they clear often enough to keep going and fail often enough that a
clear means something, without the help becoming the story. The principles are engine-neutral;
the code targets **Godot 4.8** in GDScript, with C# in `references/csharp.md`.

## When to use

- Deciding whether a single-player game should adapt at all, and how (tables below).
- Building or fixing a difficulty director: the skill estimate, bounds, hysteresis, logging.
- Players quit at one spot, experts get bored, the difficulty swings back and forth, or players
  game the system by losing on purpose.
- Adding assist options, or an offer of help after repeated failure.

**Not this skill:** enemy decisions and perception → `game-ai`; authored tension curves,
teaching beats and checkpoint layout → `level-design`; coyote time and jump buffering →
`platformer`; aim-assist input curves → `input-systems`; hit feedback → `game-feel`; post-win
difficulty ladders → `roguelike`; ordering puzzles by measured difficulty → `puzzle`.

## Decide first

| The game | Do this |
|---|---|
| Challenge is the product (precision platformer, action boss rush, score attack) | No hidden adaptation. Explicit, granular assist options (Celeste's Assist Mode) and fixed modes |
| Story or exploration first, wide audience | Modes changeable at any time, plus a bounded director between attempts and an offer of help |
| Co-op horde or survival tension | A pacing director that changes spawn frequency and rests, not enemy strength |
| Puzzle or short-session casual | Hints and a skip or guide offered after repeated failure; order levels by measured difficulty |
| Competitive multiplayer | No hidden per-player handicaps; match players by rating instead |
| Leaderboards or speedruns | Freeze adaptation, or record that a run used it |

Every game gets the hidden forgiveness that makes inputs feel fair (coyote time, input
buffering, invincibility after a hit) and selectable modes. Adapt automatically only where a
wide skill range meets failure that costs the experience more than it teaches.

## Approaches

| Approach | What it changes | Watch for | Shipped or studied example |
|---|---|---|---|
| Player-chosen modes, changeable mid-game | presets plus separate settings for player, enemies, resources | names that shame the player | The Last of Us Part II: five presets plus Custom, with Player, Enemies, Allies, Stealth and Resources tuned separately |
| Assist options | game speed, invincibility, stamina, skips | framing as cheating | Celeste's Assist Mode; Super Mario Odyssey's Assist Mode, switchable at any time |
| Hidden forgiveness | input windows, invincibility after hits, how many enemies attack at once, streak breakers | visible odds expose it | Celeste's coyote time and jump buffering; XCOM's "bad streak breaker" on Easy and Normal |
| Offer of help after failures | a guide, a skip, an extra checkpoint | offering too early, or nagging | New Super Mario Bros. Wii: the Super Guide appears after eight lost turns in a level |
| Performance-based director | spawns, drops, enemy stats, timing windows between attempts | swinging, exploiting, feeling patronised | Hamlet on Half-Life (research); Crash Bandicoot's extra mask, slower boulder and extra checkpoints; Max Payne's default mode; SiN Episodes |
| Pacing director | how often threats arrive and how long rests last; strength stays fixed | it is not a skill estimate | Left 4 Dead's director: build up, sustain the peak 3-5 s, fade, relax 30-45 s |
| Visible rank | difficulty rises with performance and the player sees it | players losing lives on purpose to lower it | God Hand's gauge; Zanac's automatic level control; Battle Garegga's rank |
| Catch-up items | trailing players get stronger items | the leader feels punished | Mario Kart's items by position |
| Engagement-optimised models | content chosen to minimise players quitting | optimises retention, not fairness, and can be pointed at spending | EA's progression-graph DDA (up to 9 % more engagement reported) |

Sources, the evidence on how players perceive each approach, the rating maths (Elo, Glicko,
TrueSkill) and which popular claims have no primary source are in
`references/approaches-and-evidence.md`.

## The director pattern

```text
attempt ends -> score 0..1 -> skill estimate -> wanted level for target_success
  -> guards: bounds, deadband, rebound deadband, step limits, play time and attempts since the last change
  -> level -> knobs read at the next safe point -> every change logged
```

- **One attempt, one observation.** An encounter, a room, a lap or a checkpoint segment. A
  clear scores 1, a failure 0, a costly clear in between (`damage_weight`).
- **The estimate is Elo-like.** Expected success is logistic in (skill − level); a surprise
  moves the estimate more than an expected result, and the step shrinks as evidence builds up.
  The director then asks for the level where expected success equals `target_success`. The
  model's `scale` only sets how fast this happens: a simulated player whose real curve is twice
  as wide still settles at the target clear rate.
- **Guards make it calm.** Changes below `deadband` are ignored. Raising the level right after
  lowering it needs the larger `rebound_deadband`, so relief is cheap and tightening is
  reluctant. Steps are limited (down 0.15, up 0.1), and a change waits for 30 s of unpaused play
  and 2 attempts. Without these guards the simulated players see a change after every one of
  160 attempts; with them, at most 10 changes in the whole run.
- **The estimate stays where the bounds can answer it.** An expert pinned at `max_level` would
  otherwise bank surplus skill and need a long losing streak before the level could fall
  (measured after 60 straight clears: 15 failures before relief without the clamp, 8 with the
  clamp alone, 3 with the clamp and cheap easing).
- **Change between attempts, read at spawn.** Knob values are read when an encounter begins
  or something spawns, never every frame, so a fight never changes under the player.
- **One estimate per player, one profile per level.** The director is an autoload; each level
  hands it its own `DifficultyProfile`, and the estimate carries over.

A **pacing director** in the Left 4 Dead style is a different loop: an intensity value per
player rises with damage taken and nearby kills and decays when nothing is engaging them; a
state machine (`godot-state-machines`) cycles build up, sustain peak, peak fade and relax, and
the spawner reads the state. Its own slides say it adjusts pacing, not difficulty.

## Workflow

1. **Find the attempt.** Read the game loop: what one try is, what fails it, where the player
   restarts. If there is no repeatable unit, adapt by pacing, not by skill.
2. **Decide** with the tables above. Write down what never adapts: story beats, bosses that
   are the point, leaderboard runs.
3. **Pick two to four knobs** the designer has played at both ends. Prefer knobs the player does
   not watch (spawn interval, pack size, drops, checkpoint spacing, hint timing) over stats of
   an enemy already on screen, as Hamlet split its actions into off-stage and in-play.
4. **Copy the templates** from `assets/` (paths relative to this skill) to `res://difficulty/`
   and register `difficulty_director.gd` as an autoload named `Difficulty`. Write one profile
   per level (Pattern 1).
5. **Report attempts** (Pattern 2) with the signal names in `references/signals-and-events.md`.
   Send each `event_logged` dictionary into `godot-telemetry` with one `Telemetry.track()`
   call: its `event` (prefix `difficulty_` kept) as the name, a copy of the other keys as the
   data. Events log the director's `level` as `difficulty`, because telemetry's `level` is the
   level id; the sink and every field are in the same reference. Connect `assist_suggested` to
   a prompt that offers help and lets the player say no.
6. **Simulate** (Pattern 3) and run the tests (see "Check it").
7. **Playtest with the log.** Per player: the difficulty trace, the clear rate, time at the
   bounds, changes per ten minutes. Ask afterwards whether anything felt unfair or handed to
   them; do not announce the adaptation first (see the placebo result in the reference).
8. **Ship the switch.** The options menu sets `adaptive = false` and `level`, and says the
   game adapts while it is on.
## Patterns

### 1. A level's profile as a Resource

One `.tres` per level or mode. Each knob is a multiplier or a count the game already uses, with
its value at the easy end and the hard end; `min_level` and `max_level` keep the director inside
what the designer has playtested.

```ini
[gd_resource type="Resource" script_class="DifficultyProfile" format=3]

[ext_resource type="Script" path="res://difficulty/difficulty_profile.gd" id="1"]
[ext_resource type="Script" path="res://difficulty/difficulty_knob.gd" id="2"]

[sub_resource type="Resource" id="damage"]
script = ExtResource("2")
id = &"enemy_damage"
easy = 0.6
hard = 1.3

[sub_resource type="Resource" id="spawn"]
script = ExtResource("2")
id = &"spawn_interval"
easy = 6.0
hard = 3.0

[sub_resource type="Resource" id="pack"]
script = ExtResource("2")
id = &"pack_size"
easy = 2.0
hard = 5.0
step = 1.0

[sub_resource type="Resource" id="drops"]
script = ExtResource("2")
id = &"health_drop_chance"
easy = 0.35
hard = 0.1

[resource]
script = ExtResource("1")
id = &"forest_1"
knobs = Array[ExtResource("2")]([SubResource("damage"), SubResource("spawn"), SubResource("pack"), SubResource("drops")])
min_level = 0.05
max_level = 0.9
```

### 2. One encounter is one attempt

The level hands its profile to the autoload; the encounter reads its knobs once, when it begins,
and reports once, when it ends.

```gdscript
# res://levels/forest_1.gd: the level's root script.
extends Node2D

func _ready() -> void:
    Difficulty.use_profile(preload("res://difficulty/forest_1.tres"))
```

```gdscript
# res://levels/encounter.gd: one fight is one attempt. Difficulty is the autoload running
# difficulty_director.gd.
class_name Encounter
extends Node

@export var player_max_health := 100.0

var enemy_count := 0
var enemy_damage := 1.0
var health_drop_chance := 0.0
var _damage_taken := 0.0
var _started_at := 0.0

func begin() -> void:
    # Read the knobs here, at a safe point: a change in the middle of a fight is visible.
    enemy_count = int(Difficulty.value(&"pack_size", 3.0))
    enemy_damage = Difficulty.value(&"enemy_damage", 1.0)
    health_drop_chance = Difficulty.value(&"health_drop_chance", 0.2)
    _damage_taken = 0.0
    _started_at = Difficulty.play_time

func on_player_hurt(amount: float) -> void:
    _damage_taken += amount

func end(cleared: bool) -> void:
    Difficulty.record_attempt(cleared, _damage_taken / player_max_health, {
        "duration_ms": roundi((Difficulty.play_time - _started_at) * 1000.0),
        "enemy_count": enemy_count,
    })
```

### 3. Prove it with simulated players

Stand-in players with a fixed true skill play the real profile. The director passes when each
one ends near the level where they clear `target_success` of attempts, never leaves its bounds,
and stops changing once it has settled.

```gdscript
# res://tests/test_difficulty_director.gd: run by godot-dev-cycle's test_runner.gd.
extends RefCounted

const PROFILE := "res://difficulty/forest_1.tres"
const ATTEMPT_SECONDS := 15.0
const PLAYER_SCALE := 0.1        # how sharply the stand-in's chance falls as the level rises

## Plays `attempts` attempts as a player whose chance at a level is logistic in their skill.
func play(t, true_skill: float, attempts: int, seed_value: int) -> DifficultyDirector:
    var director := DifficultyDirector.new()
    t.scratch.add_child(director)
    director.set_process(false)                  # the test owns the clock
    director.start(load(PROFILE))
    var rng := RandomNumberGenerator.new()
    rng.seed = seed_value
    for i in attempts:
        director.advance(ATTEMPT_SECONDS)
        var chance := 1.0 / (1.0 + exp((director.level - true_skill) / PLAYER_SCALE))
        director.record_attempt(rng.randf() < chance)
    return director

func of_type(director: DifficultyDirector, type: String) -> Array:
    return director.events.filter(func(e: Dictionary) -> bool: return e["event"] == type)

func test_weak_average_and_strong_players_settle_near_the_target(t) -> void:
    var profile: DifficultyProfile = load(PROFILE)
    var target := profile.target_success
    for true_skill in [0.25, 0.5, 0.8]:
        # The level at which this stand-in clears `target` of attempts.
        var fair := clampf(true_skill - PLAYER_SCALE * log(target / (1.0 - target)),
                profile.min_level, profile.max_level)
        var late_clears := 0
        for seed_value in [1, 2, 3]:
            var director := play(t, true_skill, 160, seed_value)
            t.check(absf(director.level - fair) < 0.12,
                    "skill %.2f seed %d: ends at %.2f, fair is %.2f" % [true_skill, seed_value, director.level, fair])
            for e in of_type(director, "difficulty_attempt").slice(80):
                late_clears += 1 if e["signals"]["cleared"] else 0
        var rate := late_clears / 240.0
        t.check(absf(rate - target) < 0.1, "skill %.2f clears %.2f of late attempts" % [true_skill, rate])

func test_never_leaves_its_bounds(t) -> void:
    var profile: DifficultyProfile = load(PROFILE)
    for true_skill in [-1.0, 0.5, 2.0]:              # hopeless, average, far too good
        var director := play(t, true_skill, 120, 4)
        for e in director.events:
            var difficulty: float = e.get("to", e.get("difficulty"))
            t.check(difficulty >= profile.min_level and difficulty <= profile.max_level,
                    "skill %.2f: difficulty %.3f out of bounds" % [true_skill, difficulty])
            for id in e.get("knobs", {}):
                var knob: DifficultyKnob = profile.knobs.filter(func(k: DifficultyKnob) -> bool: return k.id == id)[0]
                var value: float = e["knobs"][id]
                t.check(value >= minf(knob.easy, knob.hard) and value <= maxf(knob.easy, knob.hard),
                        "%s = %.3f outside its range" % [id, value])
    var top := play(t, 2.0, 120, 4)
    t.check(top.level >= profile.max_level - profile.deadband, "an expert reaches the top")
    var bottom := play(t, -1.0, 120, 4)
    t.check(bottom.level <= profile.min_level + profile.deadband, "a struggling player reaches the bottom")

func test_changes_stop_once_settled(t) -> void:
    for true_skill in [0.25, 0.5, 0.8]:
        for seed_value in [1, 2, 3]:
            var changes := of_type(play(t, true_skill, 160, seed_value), "difficulty_adjusted")
            var late := changes.filter(func(e: Dictionary) -> bool: return e["play_ms"] > 80 * ATTEMPT_SECONDS * 1000)
            var reversals := 0
            for i in range(1, changes.size()):
                if signf(changes[i]["to"] - changes[i]["from"]) != signf(changes[i - 1]["to"] - changes[i - 1]["from"]):
                    reversals += 1
            t.check(late.size() <= 5 and reversals <= 6,
                    "skill %.2f seed %d: %d late changes, %d reversals" % [true_skill, seed_value, late.size(), reversals])
```

## Tuning

- **`target_success` 0.7 is a starting point, not a finding.** Raise it for a relaxed game,
  lower it for a tense one, and check it against playtest clear rates. The often-quoted 85 %
  rule (Wilson et al. 2019) is the error rate that maximises learning speed under narrow
  assumptions; it says nothing about enjoyment.
- **Score what fails the attempt first.** `cleared` and `damage_taken_ratio` drive the score.
  Time, accuracy and near misses are noisy; log them and validate them against quits before
  they drive anything.
- **Bounds come from playtests.** Each profile's `min_level` and `max_level` are levels the
  designer has played. Overlap consecutive levels' bounds so a profile change is not a jump.
- **Steps and cooldowns from the log.** Several small changes back and forth: raise
  `deadband` or the cooldown. Players notice changes: lower the step limits. Stuck at a bound
  for most of a session: the bounds or the knobs are wrong, not the director.
- **Returning players.** Save `estimator.skill` and `estimator.uncertainty`; after a long break
  call `estimator.forget(0.5)` so the estimate moves quickly again.
- **Replay before you ship a change.** The event log holds every attempt; run it through the
  new profile in a test to see what would have changed.

## Perception and ethics

- **Players misreport adaptation.** Told that a game adapts, players reported more immersion
  when nothing adapted (Denisova and Cairns). Judge the director by behaviour in the log, not
  by asking whether it adapted.
- **Choice versus automation.** Players say they prefer choosing, yet automatic adjustment did
  not hurt the measured experience (Smeddinck et al.). Ship both: modes the player sets, and a
  director they can switch off.
- **Offer, never impose.** Help appears as an offer the player can decline, with neutral names.
  Xbox guideline 108 warns against names that put the player down; Celeste changed its Assist
  Mode text from reducing difficulty to fitting "your specific needs".
- **Keep success earned.** Adapt support (drops, checkpoints, windows, hints) before the core
  challenge. Crash Bandicoot's team put it as helping weaker players without changing the game
  for better ones.
- **Watch overconfidence.** DDA can leave players overconfident (Constant and Levieux); warn
  before a fixed-difficulty section that follows an adaptive one.
- **No reward for losing.** If a lower level pays the same and failing lowers it, players
  sandbag, as shoot-'em-up players lose lives to lower rank. Do not scale rewards down with
  the level, or make lowering it a visible, free choice.
- **Never tune for spending.** Engagement-optimised systems can be pointed at retention or
  spending (EOMM's authors say so; Activision holds a patent on matchmaking that drives
  purchases). Difficulty must not be relieved by purchases or raised to sell relief.
- **Telemetry needs consent** where the law requires it; the director's log is gameplay data
  about a person.

## Check it

Run from the project root (copy `test_runner.gd` from `godot-dev-cycle`'s assets first):

```bash
godot --headless --path . --script res://tests/test_runner.gd -- --filter difficulty
```

A pass prints `PASS` for the three Pattern 3 tests and `Results: 3 passed, 0 failed`. For C#,
`dotnet build`, then run `GodotTestRunner.cs` with `--filter DifficultyDirectorTests`. After a
playtest, count `difficulty_adjusted` events per session: more than about one per five minutes
of play, or a run of alternating `too_easy` and `too_hard`, means the guards are too loose.
What a person must still judge: whether changes were noticed and whether clears felt earned.

## Gotchas

- **The autoload fails with `Class "DifficultyDirector" hides an autoload singleton`** → the
  autoload has the same name as the script's `class_name`. Name the autoload `Difficulty`.
- **The level swings up and down** → `deadband`, `rebound_deadband` or the cooldowns are zero,
  or the score is noisy (time or accuracy driving it). Restore the guards and run Pattern 3.
- **A strong player who starts failing gets no relief for minutes** → the estimate banked skill
  above `max_level`, or easing waits for the rebound gap. The templates clamp the estimate
  (`clamp_to`) and let easing use the plain `deadband`; keep both.
- **Enemies visibly weaken in the middle of a fight** → the knob is read every frame. Read it
  in `begin()` or when spawning.
- **Changes come during pause menus or never come** → a wall clock instead of play time. The
  director counts `_process` time, which stops with the tree; keep its `process_mode` pausable.
- **Players lose on purpose** → losing lowers the level and the rewards stay the same, or a
  lower level pays more. Decouple rewards from the level.
- **The director never moves for a weak player** → `min_level` is above the level where they
  clear the target. Lower the bound, and rely on the offer of help below it.
- **A count knob is one short** → `int()` truncates a fractional value. Give count knobs a
  `step` of 1 and whole-number ends.
- **The telemetry sink rejects events** → it was handed `StringName` values. The templates log
  plain Strings; keep custom signals to strings, numbers and bools.
- **The director's own events lose their names** → the sink erased `event` from the dictionary
  it received, which is the one stored in `events`. Erase it from a `duplicate()`, as the sink
  in `references/signals-and-events.md` does.
- **A returning player is hammered** → the saved estimate is from before a long break. Call
  `estimator.forget()` when loading after one.
- **Simulated players pass but real ones complain** → the stand-in is stationary and logistic;
  people learn, tire and tilt. The simulation proves stability; only playtests prove feel.

## References

- Read `references/approaches-and-evidence.md` when choosing an approach, explaining it to a
  designer, or checking a claim: each approach with its source, the perception studies, the
  rating maths, and the claims that are anecdote or unsourced.
- Read `references/signals-and-events.md` when naming what an attempt reports, scoring it,
  or wiring the director's events into the `godot-telemetry` stream or player-experience
  proxies: every event field, the sink, and how each maps onto the telemetry envelope.
- Read `references/csharp.md` when the project uses C# (a `.csproj` next to
  `project.godot`): every pattern above in C#, the C# templates, and the C# traps.
- `assets/skill_estimator.gd`, `assets/difficulty_knob.gd`, `assets/difficulty_profile.gd` and
  `assets/difficulty_director.gd` are the templates for step 4; `assets/SkillEstimator.cs`,
  `assets/DifficultyKnob.cs`, `assets/DifficultyProfile.cs` and `assets/DifficultyDirector.cs`
  are the C# ones.

## Related skills

- `level-design`: the authored tension curve and teaching beats the director must not flatten.
- `game-ai`: how enemies decide; the director only sets their numbers and how many there are.
- `platformer`, `input-systems`: forgiveness windows and aim assist.
- `godot-state-machines`: the build-up, peak, fade and relax cycle of a pacing director.
- `godot-resources`: more on custom Resources like `DifficultyProfile`.
- `save-systems`: persisting the skill estimate between sessions.
- `game-ui-ux`: the options screen and the help offer.
- `godot-dev-cycle`: the test runner and gate that run Pattern 3.

## Version notes

Last verified 2026-12-19.

- Godot 4.8-stable: the templates, Patterns 1-3 and the telemetry sink run headless in
  `tests/test_adaptive_difficulty.py` (14 tests; the sink writes through `godot-telemetry`'s
  real autoload); the C# templates and every block in `references/csharp.md` run in
  `tests/test_csharp_adaptive_difficulty.py` (.NET 10).
- On 4.8 a typed array of script resources is saved with the typed-array syntax in Pattern 1
  (checked with `ResourceSaver`), and an autoload named like a `class_name` fails to parse
  with "hides an autoload singleton".
- The shipped examples and studies above were checked on 2026-12-19 against the sources listed
  in `references/approaches-and-evidence.md`.
