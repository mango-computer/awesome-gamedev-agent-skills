# Element recipes: the test that proves each kind of element

Depth companion to `godot-dev-cycle`. Every test runs under `assets/test_runner.gd` (copied to
`res://tests/test_runner.gd`); the C# versions are in `references/csharp.md`. The examples
assume a small game with a `Slime` enemy scene, `EnemyStats` resources, a `Combat` rules class,
a main menu, a player with an `AnimationPlayer`, a `GameState` autoload and a `SaveGame` class.
Swap in your own paths.

Contents: which test for which element · scene · rules with no nodes · resource · UI screen ·
animation · autoload · save data

## Which test for which element

| Element | Proves it | Recipe or pattern |
|---|---|---|
| Scene (enemy, pickup, door) | instances with the nodes and starting state its code relies on | Scene, below |
| Rules with no nodes (damage, loot, scoring) | the numbers, including edge cases | Rules, below; xUnit in C# |
| Resource (`.tres` data) | loads as its class; runtime code does not write to it | Resource, below |
| Signal | emitted once, with the right arguments | SKILL.md Pattern 1 |
| State machine | the transition path for a scripted input | `godot-state-machines` Pattern 4 |
| Physics body, movement | lands, jumps, collides as expected | SKILL.md Pattern 2 |
| UI screen | fits on screen at the sizes it gets; a control has focus | UI screen, below |
| Animation | the clips the code plays exist and end | Animation, below |
| Audio | every bus name in code and scenes exists | `godot-audio`'s `check_audio_buses.gd` (a missing bus silently falls back to Master at runtime, so a runtime test cannot see it) |
| Autoload | registered, starts clean, resets | Autoload, below |
| Save data | round trip, and a missing file is not a crash | Save data, below |
| Files moved or renamed | no broken `res://` paths or uids | gate stage `static` |

## Scene

```gdscript
# res://tests/test_slime.gd
extends RefCounted

func test_slime_scene_is_complete(t) -> void:
    var slime: Slime = load("res://enemies/slime.tscn").instantiate()
    t.scratch.add_child(slime)                       # runs _ready()
    t.check(slime.get_node_or_null("Hurtbox") is Area2D, "has a Hurtbox area")
    t.check(slime.get_node_or_null("CollisionShape2D") is CollisionShape2D, "has a body shape")
    t.equal(slime.stats.max_health, slime.health, "starts at full health")

func test_slime_dies_once(t) -> void:
    var slime: Slime = load("res://enemies/slime.tscn").instantiate()
    t.scratch.add_child(slime)
    var deaths := [0]
    slime.died.connect(func() -> void: deaths[0] += 1)
    slime.take_damage(slime.health + 5)
    slime.take_damage(1)                              # hits after death change nothing
    t.equal(1, deaths[0], "died emitted once")
```

## Rules with no nodes

Keep rules in a class with no node calls (`class_name Combat`, static functions), so the tests
need no scene and run in milliseconds.

```gdscript
# res://tests/test_combat.gd
extends RefCounted

func test_damage_subtracts_defense(t) -> void:
    t.equal(7, Combat.damage(10, 3), "attack minus defense")

func test_damage_never_drops_below_one(t) -> void:
    t.equal(1, Combat.damage(2, 9), "a hit always does something")
    t.equal(1, Combat.damage(0, 0), "even a zero attack")
```

## Resource

```gdscript
# res://tests/test_enemy_stats.gd
extends RefCounted

func test_stats_load_as_their_class(t) -> void:
    for path in ["res://enemies/slime_stats.tres", "res://enemies/king_slime_stats.tres"]:
        var stats := load(path) as EnemyStats
        t.check(stats != null, "%s loads as EnemyStats" % path)
        t.check(stats != null and stats.max_health > 0, "%s has health" % path)

func test_damage_does_not_touch_shared_stats(t) -> void:
    var slime: Slime = load("res://enemies/slime.tscn").instantiate()
    t.scratch.add_child(slime)
    var before: int = slime.stats.max_health
    slime.take_damage(1)
    t.equal(before, slime.stats.max_health, "the shared .tres keeps its value")
```

## UI screen

```gdscript
# res://tests/test_main_menu.gd
extends RefCounted

func test_menu_fits_and_has_focus(t) -> void:
    for size in [Vector2i(1152, 648), Vector2i(1536, 648)]:   # the sizes the UI really gets
        var viewport := SubViewport.new()
        viewport.size = size
        t.scratch.add_child(viewport)
        var menu: Control = load("res://ui/main_menu.tscn").instantiate()
        viewport.add_child(menu)
        await t.process_frames(2)                    # containers sort a frame later
        var screen := Rect2(Vector2.ZERO, Vector2(size))
        for node in menu.find_children("*", "Control", true, false):
            var control := node as Control
            if control.is_visible_in_tree():
                t.check(screen.encloses(control.get_global_rect()), "%s on screen at %s" % [control.name, size])
        t.check(viewport.gui_get_focus_owner() != null, "a control has focus at %s" % size)
```

## Animation

```gdscript
# res://tests/test_player_animation.gd
extends RefCounted

func test_attack_clip_exists_and_ends(t) -> void:
    var player: Node = load("res://player/player.tscn").instantiate()
    t.scratch.add_child(player)
    var anim: AnimationPlayer = player.get_node("AnimationPlayer")
    for clip in ["idle", "run", "attack"]:
        t.check(anim.has_animation(clip), "has the %s clip" % clip)
    var ended := [false]
    anim.animation_finished.connect(func(_name: StringName) -> void: ended[0] = true)
    anim.play("attack")
    await t.seconds(anim.get_animation("attack").length + 0.2)
    t.check(ended[0], "attack ends, so code awaiting it carries on")
```

## Autoload

Autoloads are in the tree when the runner starts. Test the real one, and put back anything a
test changes, because the next test shares it.

```gdscript
# res://tests/test_game_state.gd
extends RefCounted

func test_score_adds_and_announces(t) -> void:
    var state: Node = t.tree.root.get_node_or_null("GameState")
    t.check(state != null, "GameState is registered as an autoload")
    if state == null:
        return
    var seen := []
    var record := func(value: int) -> void: seen.append(value)
    state.score_changed.connect(record)
    state.add_score(10)
    state.add_score(5)
    t.equal([10, 15], seen, "score_changed reports the running total")
    state.score_changed.disconnect(record)
    state.reset()                                    # leave it clean for the next test
```

## Save data

```gdscript
# res://tests/test_save_game.gd
extends RefCounted

const PATH := "user://test_save.cfg"

func test_round_trip(t) -> void:
    SaveGame.write(PATH, {"coins": 37, "level": 2})
    t.equal({"coins": 37, "level": 2}, SaveGame.read(PATH), "what was saved comes back")
    DirAccess.remove_absolute(ProjectSettings.globalize_path(PATH))

func test_missing_file_gives_defaults(t) -> void:
    t.equal({"coins": 0, "level": 1}, SaveGame.read("user://no_such_save.cfg"), "defaults, no crash")
```

Write test saves to their own file name in `user://` and delete them, so a test run never
touches a player's real save.
