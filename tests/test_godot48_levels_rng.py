"""Godot 4.8 checks for the Godot parts of level-design, procedural-gen, tower-defense and card-game.

Each test runs the GDScript a skill publishes (a code block, or the inline call its text names)
headless in a throwaway project and checks the behaviour the text describes. Inline calls are
read from the Markdown, so rewording a call without re-checking it fails here.
"""
import json
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)
from tests.test_godot_examples import ENGINE, snippet

ROOT = Path(__file__).resolve().parents[1]
LEVEL = "skills/disciplines/level-design/SKILL.md"
PROCGEN = "skills/disciplines/procedural-gen/SKILL.md"
NOISE = "skills/disciplines/procedural-gen/references/noise.md"
TD_REF = "skills/genres/tower-defense/references/balancing.md"
CARDS = "skills/genres/card-game/SKILL.md"
CARDS_REF = "skills/genres/card-game/references/effect-resolution.md"

PROJECT = """config_version=5
[application]
config/name="Godot 4.8 checks"
[rendering]
renderer/rendering_method="gl_compatibility"
[input]
move_left={"deadzone": 0.2, "events": []}
move_right={"deadzone": 0.2, "events": []}
jump={"deadzone": 0.2, "events": []}
"""
# _run starts on the first process frame: a deferred call lands inside a physics step whenever
# startup takes longer than one tick (a busy CI runner).
RUNNER = """extends SceneTree

func _initialize():
    process_frame.connect(_run, CONNECT_ONE_SHOT)

func report(result) -> void:
    print("RESULT " + JSON.stringify(result))
    quit(0)

{extra}
func _run():
{body}"""
ERROR_RE = re.compile(r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:).*$")


def says(path, pattern):
    """The groups of pattern in the doc, with its line wraps folded into single spaces."""
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    match = re.search(pattern, text)
    if not match:
        raise AssertionError(f"{path} no longer says {pattern!r}")
    return match.groups()


def godot(files, script, args=(), timeout=60):
    """Run res://script headless in a throwaway project; return (exit code, output)."""
    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory)
        (project / "project.godot").write_text(PROJECT, encoding="utf-8")
        for name, source in files.items():
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8")
        try:
            result = subprocess.run(
                [ENGINE, "--headless", *args, "--path", directory, "--log-file",
                 str(project / "godot.log"), "--script", script],
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            raise AssertionError(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
    return result.returncode, result.stdout + result.stderr


def run_checks(body, extra="", files=None, allowed_errors=()):
    """Run body as _run() of a SceneTree script; it ends with report(dict). Returns that dict."""
    runner = RUNNER.format(extra=textwrap.dedent(extra),
                           body=textwrap.indent(textwrap.dedent(body).strip() + "\n", "    "))
    code, output = godot({**(files or {}), "runner.gd": runner}, "res://runner.gd")
    errors = [line for line in ERROR_RE.findall(output)
              if not any(allowed in line for allowed in allowed_errors)]
    if code != 0 or errors or "RESULT " not in output:
        raise AssertionError(f"exit {code}, errors {errors}:\n{output}")
    return json.loads(output.split("RESULT ", 1)[1].splitlines()[0]), output


def discrete_jump(v0, gravity, hz=60):
    """Ticks in the air and apex of a fixed-step jump that lands back at its takeoff height."""
    height, velocity, ticks, apex = 0.0, v0, 0, 0.0
    while True:
        height += velocity / hz
        ticks += 1
        apex = max(apex, height)
        if height <= 0:
            return ticks, apex
        velocity -= gravity / hz


PLAYER = """extends {body}

const RUN_SPEED := {run}
const JUMP_VELOCITY := {jump}
const GRAVITY := {gravity}

func _physics_process(delta: float) -> void:
    if not is_on_floor():
        velocity.y {fall} GRAVITY * delta
    if Input.{poll}("jump") and is_on_floor():
        velocity.y = {up}JUMP_VELOCITY
    velocity.x = Input.get_axis("move_left", "move_right") * RUN_SPEED
    move_and_slide()
"""
PLAYER_SCENE = """[gd_scene load_steps=3 format=3]

[ext_resource type="Script" path="res://player.gd" id="1"]

[sub_resource type="{shape}" id="2"]

[node name="Player" type="{body}"]
script = ExtResource("1")

[node name="Shape" type="{collision}" parent="."]
shape = SubResource("2")
"""
JUMP_LINE = re.compile(r"JUMP apex=(-?[\d.]+) distance=(-?[\d.]+) airtime=([\d.]+)s")


def measure_jump(tool, player, scene, args=()):
    """Run the published measurement on a player scene; return (exit code, output, numbers)."""
    code, output = godot({"tools/measure_jump.gd": tool, "player.gd": player, "player.tscn": scene},
                         "res://tools/measure_jump.gd", args)
    match = JUMP_LINE.search(output)
    return code, output, tuple(map(float, match.groups())) if match else None


def player_2d(poll="is_action_just_pressed", jump="420.0"):
    return PLAYER.format(body="CharacterBody2D", run="240.0", jump=jump, gravity="980.0",
                         fall="+=", up="-", poll=poll)


SCENE_2D = PLAYER_SCENE.format(shape="RectangleShape2D", body="CharacterBody2D",
                               collision="CollisionShape2D")


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the Godot 4.8 checks")
class LevelDesignTests(unittest.TestCase):
    def test_jump_measurement_counts_from_takeoff_for_both_input_styles(self):
        tool = snippet(LEVEL, "### 1. Measure the real jump")
        apex_text, reach_text, airtime_text = says(
            LEVEL, r"measured ([\d.]+) px apex, ([\d.]+) px reach and ([\d.]+) s airtime")
        ideal_h, ideal_d = says(LEVEL, r"gives (\d+) px and (\d+) px on paper")
        self.assertEqual(round(420 ** 2 / (2 * 980)), int(ideal_h))          # h = v² / 2g
        self.assertEqual(round(240 * 2 * 420 / 980), int(ideal_d))           # d = run * 2v / g
        ticks, apex = discrete_jump(420, 980)
        for poll in ("is_action_just_pressed", "is_action_pressed"):
            with self.subTest(poll=poll):
                code, output, numbers = measure_jump(tool, player_2d(poll), SCENE_2D)
                self.assertEqual(code, 0, output)
                self.assertFalse(ERROR_RE.search(output), output)
                self.assertIsNotNone(numbers, output)
                measured_apex, distance, airtime = numbers
                # Takeoff to landing only: the tick before a just_pressed jump is not counted.
                self.assertAlmostEqual(airtime, ticks / 60, places=3)
                self.assertAlmostEqual(distance, ticks * 240 / 60, places=1)
                self.assertAlmostEqual(measured_apex, apex, delta=0.1)
                self.assertEqual((f"{measured_apex:.1f}", f"{distance:.0f}", f"{airtime:.3f}"),
                                 (apex_text, reach_text, airtime_text))

    def test_jump_measurement_fails_when_the_player_never_leaves_the_ground(self):
        tool = snippet(LEVEL, "### 1. Measure the real jump")
        code, output, _ = measure_jump(tool, player_2d(jump="0.0"), SCENE_2D, ("--fixed-fps", "60"))
        self.assertEqual(code, 1, output)

    def test_jump_measurement_3d_swap_from_the_text(self):
        tool = snippet(LEVEL, "### 1. Measure the real jump")
        classes = says(LEVEL, r"For 3D, swap in `(\w+)`, `(\w+)` and `(\w+)`, spawn the player at a "
                              r"`Vector3` above the floor, and flip the apex sign to `([^`]+)`")
        swaps = [("StaticBody2D", classes[0]), ("WorldBoundaryShape2D", classes[1]),
                 ("CharacterBody2D", classes[2]), ("CollisionShape2D", "CollisionShape3D"),
                 ("Vector2(0, -64)", "Vector3(0, 2, 0)"), ("start.y - player.position.y", classes[3])]
        for old, new in swaps:
            self.assertIn(old, tool)
            tool = tool.replace(old, new)
        player = PLAYER.format(body="CharacterBody3D", run="4.0", jump="7.0", gravity="9.8",
                               fall="-=", up="", poll="is_action_just_pressed")
        scene = PLAYER_SCENE.format(shape="CapsuleShape3D", body="CharacterBody3D",
                                    collision="CollisionShape3D")
        code, output, numbers = measure_jump(tool, player, scene, ("--fixed-fps", "60"))
        self.assertEqual(code, 0, output)
        self.assertFalse(ERROR_RE.search(output), output)
        ticks, apex = discrete_jump(7.0, 9.8)
        self.assertAlmostEqual(numbers[0], apex, delta=0.05)     # printed with one decimal
        self.assertAlmostEqual(numbers[1], ticks * 4.0 / 60, delta=0.05)
        self.assertAlmostEqual(numbers[2], ticks / 60, places=3)

    def test_pacing_check_flags_long_high_runs_a_missing_rest_and_no_teach_opening(self):
        source = "extends RefCounted\n" + snippet(LEVEL, "### 2. Pacing as data")
        teach = '{"room": "entry", "type": "teach", "intensity": 0.1}'
        result, _ = run_checks(f"""
            var level = load("res://level.gd").new()
            var high := func(room): return {{"room": room, "type": "combat", "intensity": 0.7}}
            var cases := {{}}
            cases["published"] = level.pacing_problems(level.BEATS)
            cases["two_high"] = level.pacing_problems([{teach}, high.call("a"), high.call("b")])
            cases["three_high"] = level.pacing_problems([{teach}, high.call("a"), high.call("b"), high.call("c")])
            cases["climax_after_combat"] = level.pacing_problems([{teach}, high.call("a"),
                {{"room": "boss", "type": "climax", "intensity": 1.0}}])
            cases["climax_first"] = level.pacing_problems([{{"room": "boss", "type": "climax", "intensity": 1.0}}])
            cases["empty"] = level.pacing_problems([])
            report(cases)
        """, files={"level.gd": source})
        self.assertEqual(result, {
            "published": [],
            "two_high": [],
            "three_high": ["c: 3 high-intensity beats in a row"],
            "climax_after_combat": ["boss: no rest beat right before the climax"],
            "climax_first": ["boss: no rest beat right before the climax",
                             "boss: the level does not open with a teach beat"],
            "empty": [],
        })

    def test_return_check_catches_a_one_way_drop_into_a_dead_end(self):
        source = "extends RefCounted\n" + snippet(LEVEL, "### 3. Gating")
        result, _ = run_checks("""
            var level = load("res://level.gd").new()
            var rooms := {
                "hall": {"exits": [{"to": "save"}, {"to": "pit"}]},   # the pit is a one-way drop
                "save": {"exits": [{"to": "hall"}]},
                "pit": {"exits": []},
            }
            var found := {"drop": level.goal_reachable(rooms, "hall", "pit"),
                          "dead_end": level.goal_reachable(rooms, "pit", "save")}
            rooms["pit"]["exits"] = [{"to": "hall", "needs": "wall_jump"}]
            found["needs_missing_ability"] = level.goal_reachable(rooms, "pit", "save")
            rooms["pit"]["grants"] = "wall_jump"
            found["ability_in_the_pit"] = level.goal_reachable(rooms, "pit", "save")
            report(found)
        """, files={"level.gd": source})
        self.assertEqual(result, {"drop": True, "dead_end": False,
                                  "needs_missing_ability": False, "ability_in_the_pit": True})

    def test_csg_blockout_collides_and_bakes_one_frame_after_a_change(self):
        node, flag = says(LEVEL, r"Godot `(CSGBox3D)` and friends with `(\w+)` on")
        mesh_call, shape_call = says(LEVEL, r"bake it with `(\w+)\(\)` and `(\w+)\(\)` before shipping")
        result, _ = run_checks(f"""
            var ray := func() -> Dictionary:
                var query := PhysicsRayQueryParameters3D.create(Vector3(0, 10, 0), Vector3(0, -10, 0))
                return root.world_3d.direct_space_state.intersect_ray(query)
            var box = ClassDB.instantiate("{node}")
            box.size = Vector3(4, 1, 4)
            var found := {{"default": ClassDB.class_get_property_default_value("{node}", "{flag}")}}
            root.add_child(box)
            var early = box.call("{mesh_call}")
            found["early_mesh"] = early == null or early.get_surface_count() == 0
            for i in 2:
                await physics_frame
            found["hit_with_flag_off"] = not ray.call().is_empty()
            box.set("{flag}", true)
            await process_frame
            for i in 2:
                await physics_frame
            found["hit_y"] = snappedf(ray.call().get("position", Vector3.INF).y, 0.001)
            var mesh = box.call("{mesh_call}")
            var shape = box.call("{shape_call}")
            var size: Vector3 = mesh.get_aabb().size.snappedf(0.001)
            found["mesh"] = [mesh.get_class(), mesh.get_surface_count(), size.x, size.y]
            found["shape"] = [shape.get_class(), shape.get_faces().size()]
            report(found)
        """)
        self.assertEqual(result, {"default": False, "early_mesh": True, "hit_with_flag_off": False,
                                  "hit_y": 0.5, "mesh": ["ArrayMesh", 1, 4.0, 1.0],
                                  "shape": ["ConcavePolygonShape3D", 36]})


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the Godot 4.8 checks")
class ProceduralGenTests(unittest.TestCase):
    def test_seeded_generator_repeats_and_a_saved_state_resumes_after_the_seed(self):
        (code,) = says(PROCGEN, r"Godot 4\.8 `(var rng := RandomNumberGenerator\.new\(\); rng\.seed = s)`")
        says(PROCGEN, r"save `rng\.state` to resume mid-sequence, and restore it after setting `seed`, "
                      r"which resets it")
        make = "func make(s: int) -> RandomNumberGenerator:\n    " + code.replace("; ", "\n    ") + \
               "\n    return rng\n"
        result, _ = run_checks("""
            var draw := func(rng: RandomNumberGenerator, n: int) -> Array:
                var values := []
                for i in n:
                    values.append(rng.randi())
                return values
            var first: Array = draw.call(make(42), 8)
            var played := make(42)
            draw.call(played, 3)
            var saved := played.state
            var rest: Array = draw.call(played, 5)
            var resumed := make(42)
            resumed.state = saved
            var reseeded := RandomNumberGenerator.new()
            reseeded.state = saved
            reseeded.seed = 42
            report({"same_seed": first == draw.call(make(42), 8),
                    "other_seed": first == draw.call(make(43), 8),
                    "resumed": rest == draw.call(resumed, 5),
                    "seed_after_state": draw.call(reseeded, 5) == first.slice(0, 5)})
        """, extra=make)
        self.assertEqual(result, {"same_seed": True, "other_seed": False, "resumed": True,
                                  "seed_after_state": True})

    def test_rand_weighted_returns_an_index_by_weight_or_minus_one(self):
        (call,) = says(PROCGEN, r"Godot `(rng\.rand_weighted\(PackedFloat32Array\(weights\)\))` \(returns "
                                r"an index, or -1 when the array is empty, all zero or, since 4\.8, holds a "
                                r"negative weight\)")
        result, output = run_checks("""
            var rng := RandomNumberGenerator.new()
            rng.seed = 5
            var counts := [0, 0, 0, 0]
            for i in 45000:
                counts[pick(rng, [0.5, 1, 1, 2])] += 1
            var zero_picked := 0
            for i in 2000:
                zero_picked += int(pick(rng, [0, 1]) == 0)
            report({"counts": counts, "zero_picked": zero_picked, "all_zero": pick(rng, [0, 0]),
                    "empty": pick(rng, []), "negative": pick(rng, [1, -1])})
        """, extra=f"func pick(rng: RandomNumberGenerator, weights: Array) -> int:\n    return {call}\n",
            allowed_errors=("Weights array is empty.", "contains the negative value"))
        for count, share in zip(result["counts"], (1 / 9, 2 / 9, 2 / 9, 4 / 9)):
            self.assertAlmostEqual(count / 45000, share, delta=0.01)
        self.assertEqual((result["zero_picked"], result["all_zero"], result["empty"], result["negative"]),
                         (0, -1, -1, -1))
        self.assertIn("Weights array is empty.", output)
        self.assertIn("Weight array contains the negative value", output)

    def test_gdscript_port_of_splitmix64_needs_the_described_care(self):
        python = snippet(PROCGEN, "### 2. A PRNG whose sequence you own", language="python")
        constants = re.findall(r"0x[0-9A-F]{16}", python.split("class SplitMix64", 1)[1].split("def below")[0])
        pinned = [int(value, 16) for value in re.findall(r"0x[0-9A-F]{16}", python.split("assert", 1)[1])]
        literal, negative = says(PROCGEN, r"\(`(0x[0-9A-F]{16})` is `(-0x[0-9A-F]+)`\)")
        self.assertEqual((int(literal, 16) - int(negative, 16)) % 2 ** 64, 0)
        self.assertEqual(len(constants), 3)
        self.assertEqual(len(pinned), 3)

        def signed(value):
            return value - 2 ** 64 if value >= 2 ** 63 else value

        def as_gdscript(value):          # the advice: constants above the int64 maximum as negatives
            value = signed(value)
            return f"-0x{-value:X}" if value < 0 else f"0x{value:X}"

        golden, m1, m2 = map(as_gdscript, (int(value, 16) for value in constants))
        port = f"""
const GOLDEN := {golden}
const M1 := {m1}
const M2 := {m2}
const CLAMPED := {literal}
var sm_state := 0

func shr(x: int, n: int) -> int:            # >> copies the sign bit: mask it off
    return (x >> n) & ((1 << (64 - n)) - 1)

func unsigned_less(a: int, b: int) -> bool:
    return (a ^ (1 << 63)) < (b ^ (1 << 63))

func next_u64() -> int:
    sm_state += GOLDEN
    var z := sm_state
    z = (z ^ shr(z, 30)) * M1
    z = (z ^ shr(z, 27)) * M2
    return z ^ shr(z, 31)
"""
        result, output = run_checks("""
            var outputs := []
            for i in 3:
                outputs.append("%d" % next_u64())
            var minus_eight := -8
            report({"outputs": outputs, "clamped": "%d" % CLAMPED, "sign_copied": minus_eight >> 1,
                    "unsigned": [unsigned_less(1, -1), unsigned_less(-1, 1), 1 < -1]})
        """, extra=port, allowed_errors=("Cannot represent",))
        self.assertEqual(result["outputs"], [str(signed(value)) for value in pinned])
        self.assertEqual(result["clamped"], str(2 ** 63 - 1))
        self.assertIn(f"Cannot represent {literal} as a 64-bit signed integer", output)
        self.assertEqual(result["sign_copied"], -4)
        self.assertEqual(result["unsigned"], [True, False, False])

    def test_fastnoiselite_frequency_range_and_perlin_lattice_zeros(self):
        (frequency,) = says(PROCGEN, r"FastNoiseLite applies its `frequency` \(default ([\d.]+)\)")
        low, high = says(NOISE, r"`get_noise_2d\(\)` returns about `(-?\d)\.\.(-?\d)`")
        result, _ = run_checks("""
            var noise := FastNoiseLite.new()
            var found := {"frequency": noise.frequency, "ranges": []}
            for kind in [FastNoiseLite.TYPE_SIMPLEX_SMOOTH, FastNoiseLite.TYPE_SIMPLEX, FastNoiseLite.TYPE_PERLIN]:
                noise.noise_type = kind
                var lo := INF
                var hi := -INF
                for y in 120:
                    for x in 120:
                        var value := noise.get_noise_2d(x * 3.7, y * 3.7)
                        lo = minf(lo, value)
                        hi = maxf(hi, value)
                found["ranges"].append([lo, hi])
            var lattice := func(n: FastNoiseLite) -> Dictionary:
                var seen := {}
                for y in 20:
                    for x in 20:
                        seen[snappedf(n.get_noise_2d(x, y), 0.000001)] = true
                return seen
            found["default_frequency_values"] = lattice.call(noise).size()
            noise.frequency = 1.0
            found["frequency_one_values"] = lattice.call(noise).keys()
            report(found)
        """)
        self.assertAlmostEqual(result["frequency"], float(frequency), places=6)
        for lo, hi in result["ranges"]:
            self.assertGreaterEqual(lo, int(low))
            self.assertLessEqual(hi, int(high))
            self.assertGreater(hi - lo, 0.8)        # a real spread, not a constant
        self.assertGreater(result["default_frequency_values"], 100)
        self.assertEqual(result["frequency_one_values"], [0.0])


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the Godot 4.8 checks")
class TowerDefenseTests(unittest.TestCase):
    def test_path_follow_leaks_on_time_only_with_loop_false(self):
        step, loop_off, leak = says(TD_REF, r"add `([^`]+)` to `PathFollow2D\.progress` \(set `([^`]+)`\) "
                                            r"and treat `([^`]+)` as a leak")
        result, _ = run_checks(f"""
            var path := Path2D.new()
            path.curve = Curve2D.new()
            for point in [Vector2(0, 0), Vector2(300, 0), Vector2(300, 200), Vector2(0, 200), Vector2(0, 400)]:
                path.curve.add_point(point)              # sharp 90 degree corners
            root.add_child(path)
            var found := {{"length": path.curve.get_baked_length(),
                          "default_loop": ClassDB.class_get_property_default_value("PathFollow2D", "loop")}}
            for mode in ["published", "default"]:
                var enemy := PathFollow2D.new()
                if mode == "published":
                    enemy.{loop_off}
                path.add_child(enemy)
                var speed := 2400.0                      # 10x a 240 px/s walker
                var delta := 1.0 / 60.0
                var ticks := 0
                while ticks < 300 and not (enemy.{leak}):
                    enemy.progress += {step}
                    ticks += 1
                found[mode] = {{"ticks": ticks, "leaked": enemy.{leak}, "end": [enemy.position.x, enemy.position.y]}}
                enemy.free()
            report(found)
        """)
        self.assertTrue(result["default_loop"])
        self.assertAlmostEqual(result["length"], 1000.0, delta=0.01)
        published = result["published"]
        self.assertTrue(published["leaked"])
        self.assertLessEqual(abs(published["ticks"] - result["length"] / (2400.0 / 60)), 1)
        self.assertEqual(published["end"], [0.0, 400.0])
        self.assertEqual(result["default"]["ticks"], 300)       # wraps to the start, never leaks
        self.assertFalse(result["default"]["leaked"])

    def test_astar_grid_solid_points_apply_without_update_and_a_rebuild_clears_them(self):
        says(TD_REF, r"`AStarGrid2D\.set_point_solid\(\)` takes effect without another `update\(\)` call\. "
                     r"An `update\(\)` after changing `region`, `cell_size`, `offset` or `cell_shape` "
                     r"clears every solid point")
        result, _ = run_checks("""
            var grid := AStarGrid2D.new()
            grid.region = Rect2i(0, 0, 5, 3)
            grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_NEVER
            grid.update()
            var route := func() -> Array:
                return Array(grid.get_id_path(Vector2i(0, 1), Vector2i(4, 1))).map(func(c): return [c.x, c.y])
            var found := {"open": route.call()}
            grid.set_point_solid(Vector2i(2, 0))
            grid.set_point_solid(Vector2i(2, 1))
            found["dirty"] = grid.is_dirty()
            found["detour"] = route.call()
            grid.set_point_solid(Vector2i(2, 2))
            found["blocked"] = route.call()
            grid.update()                                # nothing changed: a no-op
            found["plain_update"] = [grid.is_point_solid(Vector2i(2, 1)), route.call().size()]
            grid.region = Rect2i(0, 0, 5, 4)
            grid.update()
            found["resized_update"] = [grid.is_point_solid(Vector2i(2, 1)), route.call().size()]
            report(found)
        """)
        self.assertEqual(len(result["open"]), 5)
        self.assertFalse(result["dirty"])
        self.assertEqual(result["detour"], [[0, 1], [1, 1], [1, 2], [2, 2], [3, 2], [3, 1], [4, 1]])
        self.assertEqual(result["blocked"], [])
        self.assertEqual(result["plain_update"], [True, 0])
        self.assertEqual(result["resized_update"], [False, 5])


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the Godot 4.8 checks")
class CardGameTests(unittest.TestCase):
    def test_fisher_yates_with_the_table_call_is_uniform_and_replays(self):
        (call,) = says(CARDS_REF, r"\| Godot 4\.8 \| `RandomNumberGenerator` \(`seed`, `state`\) \| `([^`]+)` \|")
        (limit,) = says(CARDS, r"a chi-square statistic above about ([\d.]+) at 23 degrees of freedom")
        shuffle = f"""
func shuffle(cards: Array, rng: RandomNumberGenerator) -> void:
    for i in range(cards.size() - 1, 0, -1):
        var j: int = {call}
        var swap = cards[i]
        cards[i] = cards[j]
        cards[j] = swap
"""
        result, _ = run_checks("""
            var rng := RandomNumberGenerator.new()
            rng.seed = 2026
            var counts := {}
            for n in 24000:
                var deck := [0, 1, 2, 3]
                shuffle(deck, rng)
                counts[str(deck)] = counts.get(str(deck), 0) + 1
            var ends := {}
            for n in 4000:
                ends[rng.randi_range(0, 3)] = true
            var run := func(s: int) -> Array:
                var replay := RandomNumberGenerator.new()
                replay.seed = s
                var orders := []
                for n in 20:
                    var deck := range(10)
                    shuffle(deck, replay)
                    orders.append(deck)
                return orders
            var keys := ends.keys()
            keys.sort()
            report({"counts": counts.values(), "ends": keys,
                    "replay": run.call(9) == run.call(9), "other_seed": run.call(9) == run.call(10)})
        """, extra=shuffle)
        self.assertEqual(len(result["counts"]), 24, result["counts"])
        chi_square = sum((count - 1000) ** 2 / 1000 for count in result["counts"])
        self.assertLess(chi_square, float(limit))
        self.assertEqual(result["ends"], [0, 1, 2, 3])
        self.assertTrue(result["replay"])
        self.assertFalse(result["other_seed"])

    def test_array_shuffle_uses_the_global_seed_not_an_instance(self):
        says(CARDS_REF, r"`Array\.shuffle\(\)` uses the \*\*global\*\* seed \(`seed\(\)`\), not your instance")
        result, _ = run_checks("""
            var rng := RandomNumberGenerator.new()
            rng.seed = 42
            seed(42)
            var first := range(20)
            first.shuffle()
            seed(42)
            var again := range(20)
            again.shuffle()
            seed(42)
            rng.seed = 7
            var instance_reseeded := range(20)
            instance_reseeded.shuffle()
            seed(43)
            rng.seed = 42
            var global_reseeded := range(20)
            global_reseeded.shuffle()
            seed(42)
            var untouched := randi()
            seed(42)
            range(20).shuffle()
            report({"repeat": first == again, "instance_ignored": instance_reseeded == first,
                    "global_changes": global_reseeded != first, "consumes_global": randi() != untouched})
        """)
        self.assertEqual(result, {"repeat": True, "instance_ignored": True, "global_changes": True,
                                  "consumes_global": True})


if __name__ == "__main__":
    unittest.main()
