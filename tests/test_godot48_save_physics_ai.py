"""Run the Godot examples of save-systems, physics-tuning, game-ai and performance-optimization.

These engine-neutral skills carry GDScript snippets and Godot claims. Each test copies the
published snippet into a throwaway project, runs it headless and checks what the skill text says
it does (CCD results, the rate probe, the .bak fallback, FSM ordering, sight checks, pooling).
user:// is redirected into the temporary folder through XDG_* on Linux, and every project gets a
unique name, so no test reads or writes another app's save folder.
"""
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)
from tests.test_godot_examples import ENGINE, snippet

ROOT = Path(__file__).resolve().parents[1]
SAVE = "skills/disciplines/save-systems/SKILL.md"
PHYSICS = "skills/disciplines/physics-tuning/SKILL.md"
AI = "skills/disciplines/game-ai/references/fsm-perception-steering.md"
PERF = "skills/disciplines/performance-optimization/SKILL.md"
SCRIPT_ERRORS = re.compile(r"(?im)^\s*(?:SCRIPT ERROR:|Parse Error:)")
# var_to_str text of an object carrying its own script, whose setter prints when "x" is set.
OBJECT_PAYLOAD = ('Object(RefCounted,"script":Object(GDScript,"script/source":"extends RefCounted\\n'
                  'var x:\\n\\tset(v):\\n\\t\\tprint(\\"PAYLOAD_SETTER_RAN\\")\\n"),"x":1)')


def run_project(files, script, *args, cli=(), settings="", import_first=False, timeout=60):
    """Run res://<script> headless in a new project.

    Returns (exit code, stdout + stderr, files left in user:// or None when user:// is not
    inside the temporary folder, which happens off Linux).
    """
    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory) / "project"
        project.mkdir()
        name = "gdskills-test-" + uuid.uuid4().hex[:10]
        (project / "project.godot").write_text(
            f'config_version=5\n[application]\nconfig/name="{name}"\n'
            "[debug]\nfile_logging/enable_file_logging=false\n"
            "file_logging/enable_file_logging.pc=false\n" + settings,
            encoding="utf-8",
        )
        for rel, source in files.items():
            target = project / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8")
        env = dict(os.environ)
        for var in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            env[var] = str(Path(directory) / "xdg" / var.lower())
        try:
            if import_first:
                subprocess.run([ENGINE, "--headless", "--path", str(project), "--import"],
                               capture_output=True, text=True, timeout=timeout, env=env)
            # --quit-after stops a run whose script died before quit() instead of hanging.
            command = [ENGINE, "--headless", "--quit-after", "5000", *cli, "--path", str(project),
                       "--script", "res://" + script]
            if args:
                command += ["--", *args]
            result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as error:
            raise AssertionError(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
        user_dir = Path(directory) / "xdg" / "xdg_data_home" / "godot" / "app_userdata" / name
        left = sorted(p.name for p in user_dir.iterdir()) if user_dir.is_dir() else None
    return result.returncode, result.stdout + result.stderr, left


def lines(log, tag):
    """Values printed as 'TAG value' lines, in order."""
    return re.findall(rf"(?m)^{tag} (.*)$", log)


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the GDScript examples")
class SaveSystemsTests(unittest.TestCase):
    def saver(self):
        return snippet(SAVE, "### 2. Atomic, crash-safe write")

    def test_round_trip_script_passes_against_the_published_saver(self):
        files = {"save.gd": self.saver(),
                 "tools/save_roundtrip_test.gd": snippet(SAVE, "### 5. Round-trip and corruption test")}
        code, log, left = run_project(files, "tools/save_roundtrip_test.gd")
        self.assertEqual(code, 0, log)
        self.assertIn("SAVE_ROUNDTRIP ok", log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        # The text says the truncated primary makes Godot print `Parse JSON failed`, and nothing else.
        errors = re.findall(r"(?m)^ERROR: .*$", log)
        self.assertTrue(errors and all("Parse JSON failed" in e for e in errors), log)
        if sys.platform.startswith("linux"):
            self.assertEqual(left, [], "user:// must be the temporary one and the test must clean up")

    def test_atomic_save_keeps_bak_replaces_it_and_loader_falls_back(self):
        runner = textwrap.dedent("""\
            extends SceneTree
            func _initialize() -> void:
                var saver = load("res://save.gd").new()
                var path := "user://slot.json"
                for n in [1, 2, 3]:
                    print("SAVE ", error_string(saver.save_atomic(path, {"version": n, "n": n})))
                print("PRIMARY ", FileAccess.get_file_as_string(path))
                print("BAK ", FileAccess.get_file_as_string(path + ".bak"))
                print("TMP_LEFT ", FileAccess.file_exists(path + ".tmp"))
                var loaded: Dictionary = saver.load_save(path)
                print("LOADED ", loaded.get("n"), " ", type_string(typeof(loaded.get("version"))))
                DirAccess.remove_absolute(path)          # a crash between the two renames
                print("ONLY_BAK ", saver.load_save(path).get("n"))
                for p in [path, path + ".bak"]:          # parseable, but no version field
                    var f := FileAccess.open(p, FileAccess.WRITE)
                    f.store_string("[1, 2]")
                    f.close()
                print("NO_VERSION ", saver.load_save(path).is_empty())
                print("MISSING ", saver.load_save("user://none.json").is_empty())
                print("BAD_DIR ", saver.save_atomic("user://no/such/dir/x.json", {"version": 1}) != OK)
                var probe := FileAccess.open("user://probe.txt", FileAccess.WRITE)
                print("STORE_STRING ", type_string(typeof(probe.store_string("x"))))
                probe.close()
                for p in [path, path + ".bak", "user://probe.txt"]:
                    DirAccess.remove_absolute(p)
                quit(0)
        """)
        code, log, left = run_project({"save.gd": self.saver(), "runner.gd": runner}, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "SAVE"), ["OK", "OK", "OK"], log)
        self.assertIn('"n":3', lines(log, "PRIMARY")[0])
        self.assertIn('"n":2', lines(log, "BAK")[0], "the third save must replace the old .bak")
        self.assertEqual(lines(log, "TMP_LEFT"), ["false"])
        self.assertEqual(lines(log, "LOADED"), ["3.0 int"], "version must come back as int; other numbers stay float")
        self.assertEqual(lines(log, "ONLY_BAK"), ["2.0"])
        self.assertEqual(lines(log, "NO_VERSION"), ["true"])
        self.assertEqual(lines(log, "MISSING"), ["true"])
        self.assertEqual(lines(log, "BAD_DIR"), ["true"])
        self.assertEqual(lines(log, "STORE_STRING"), ["bool"])
        if sys.platform.startswith("linux"):
            self.assertEqual(left, [])

    def test_state_as_plain_data_survives_json_and_json_number_gotchas_hold(self):
        state = "extends RefCounted\nconst SAVE_VERSION := 3\nvar player\nvar world\n\n" + snippet(
            SAVE, "### 1. State as plain data")
        files = {
            "state.gd": state,
            "inventory.gd": "extends RefCounted\nvar items := []\n"
                            "func to_array() -> Array:\n    return items.duplicate(true)\n"
                            "func from_array(a: Array) -> void:\n    items = a.duplicate(true)\n",
            "player.gd": "extends Node2D\nvar hp\nvar inventory = load(\"res://inventory.gd\").new()\n",
            # A "save" that embeds a script: the Gotcha says loading it runs that script's code.
            "payload.txt": OBJECT_PAYLOAD,
            "payload.cfg": "[save]\nstate=" + OBJECT_PAYLOAD + "\n",
        }
        runner = textwrap.dedent("""\
            extends SceneTree
            func make(hp, pos: Vector2, items: Array, flags: Dictionary, world_seed: int):
                var s = load("res://state.gd").new()
                s.player = load("res://player.gd").new()
                s.player.hp = hp
                s.player.position = pos
                s.player.inventory.items = items
                s.world = {"flags": flags, "seed": world_seed}
                return s
            func _initialize() -> void:
                var a = make(7, Vector2(1.5, -2.0), [["potion", 3]], {"met_guard": true}, 12345)
                var parsed = JSON.parse_string(JSON.stringify(a.capture_state()))
                print("RAW ", type_string(typeof(parsed["version"])), " ", type_string(typeof(parsed["player"]["hp"])))
                var b = make(0, Vector2.ZERO, [], {}, 0)
                b.apply_state(parsed)
                print("HP ", b.player.hp, " ", type_string(typeof(b.player.hp)))
                print("POS ", b.player.position)
                print("FLAGS ", b.world.flags)
                print("SEED ", b.world.seed)
                print("WHOLE_EQ ", parsed == a.capture_state())
                print("HAS_FLOAT_KEY ", {3: "migrate"}.has(parsed["version"]))
                var big := 9007199254740993
                print("PLAIN_BIG ", int(JSON.parse_string(JSON.stringify({"id": big}))["id"]) == big)
                var native = JSON.to_native(JSON.parse_string(JSON.stringify(JSON.from_native(
                        {"state": a.capture_state(), "id": big}))))
                print("NATIVE_EQ ", native == {"state": a.capture_state(), "id": big})
                var json := JSON.new()
                print("JSON_ERR ", error_string(json.parse('{"version": 3, "pla')), " line=",
                        json.get_error_line(), " msg=", json.get_error_message())
                var decoded = str_to_var(FileAccess.get_file_as_string("res://payload.txt"))
                var config := ConfigFile.new()
                print("CONFIG ", error_string(config.load("res://payload.cfg")))
                print("OBJECTS ", decoded is RefCounted, " ", config.get_value("save", "state") is RefCounted)
                a.player.free()
                b.player.free()
                quit(0)
        """)
        files["runner.gd"] = runner
        code, log, _ = run_project(files, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "RAW"), ["float float"], "Godot JSON loads every number as float")
        self.assertEqual(lines(log, "HP"), ["7 int"])
        self.assertEqual(lines(log, "POS"), ["(1.5, -2.0)"])
        self.assertEqual(lines(log, "FLAGS"), ['{ "met_guard": true }'])
        self.assertEqual(lines(log, "SEED"), ["12345"], "apply_state must restore the seed it saved")
        self.assertEqual(lines(log, "WHOLE_EQ"), ["false"])
        self.assertEqual(lines(log, "HAS_FLOAT_KEY"), ["false"])
        self.assertEqual(lines(log, "PLAIN_BIG"), ["false"], "integers above 2^53 lose digits in JSON")
        self.assertEqual(lines(log, "NATIVE_EQ"), ["true"], "from_native/to_native keep ints and big ids")
        self.assertEqual(lines(log, "JSON_ERR"), ["Parse error line=0 msg=Unterminated string"])
        self.assertEqual(lines(log, "CONFIG"), ["OK"])
        self.assertEqual(lines(log, "OBJECTS"), ["true true"])
        self.assertEqual(log.count("PAYLOAD_SETTER_RAN"), 2, "str_to_var and ConfigFile ran the embedded code")

    def test_autosave_is_throttled_and_uses_its_own_file(self):
        autosave = ('extends "res://save.gd"\n\n' + snippet(SAVE, "### 4. Slots and throttled autosave")
                    + "\nvar captures := 0\n\nfunc capture_state() -> Dictionary:\n"
                      "    captures += 1\n    return {\"version\": 3, \"n\": captures}\n")
        runner = textwrap.dedent("""\
            extends SceneTree
            func _initialize() -> void:
                var s = load("res://autosave.gd").new()
                var seen := []
                for dt in [0.016, 30.0, 29.0, 1.5, 59.0, 2.0]:
                    s.autosave_if_due(dt)
                    seen.append(s.captures)
                print("CAPTURES ", seen)
                print("FILE_N ", s.load_save(s.AUTOSAVE_PATH).get("n"))
                print("SLOT_0 ", FileAccess.file_exists(s.SLOT_PATH % 0), " ", s.SLOT_PATH % 0)
                for p in [s.AUTOSAVE_PATH, s.AUTOSAVE_PATH + ".bak"]:
                    DirAccess.remove_absolute(p)
                quit(0)
        """)
        code, log, left = run_project({"save.gd": self.saver(), "autosave.gd": autosave, "runner.gd": runner},
                                      "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "CAPTURES"), ["[1, 1, 1, 2, 2, 3]"], "at most one autosave per 60 s")
        self.assertEqual(lines(log, "FILE_N"), ["3.0"])
        self.assertEqual(lines(log, "SLOT_0"), ["false user://save_0.json"])
        if sys.platform.startswith("linux"):
            self.assertEqual(left, [])


def tunnel_script(speed=None, mode=None):
    source = snippet(PHYSICS, "### 5. Tunnel test")
    if speed is not None:
        source = source.replace("const SPEED := 3000.0", f"const SPEED := {speed}.0")
        assert f"SPEED := {speed}.0" in source
    if mode is not None:
        source = source.replace("const MODE := RigidBody2D.CCD_MODE_CAST_RAY", f"const MODE := RigidBody2D.{mode}")
        assert f"MODE := RigidBody2D.{mode}" in source
    return source


def tunnel_script_3d(ccd):
    """The 3D variant the text describes: RigidBody3D, continuous_cd bool, Box and Sphere shapes."""
    source = tunnel_script()
    for old, new in [("StaticBody2D", "StaticBody3D"), ("CollisionShape2D", "CollisionShape3D"),
                     ("RectangleShape2D", "BoxShape3D"), ("Vector2(WALL, 400)", "Vector3(WALL, 400, 400)"),
                     ("Vector2(500, 0)", "Vector3(500, 0, 0)"), ("RigidBody2D.new()", "RigidBody3D.new()"),
                     ("CircleShape2D", "SphereShape3D"), ("Vector2(23, 0)", "Vector3(23, 0, 0)"),
                     ("Vector2(SPEED, 0)", "Vector3(SPEED, 0, 0)"), ("mode=%d", "mode=%s"),
                     ("const MODE := RigidBody2D.CCD_MODE_CAST_RAY", f"const MODE := {ccd}")]:
        assert old in source, old
        source = source.replace(old, new)
    return source


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the GDScript examples")
class PhysicsTuningTests(unittest.TestCase):
    def tunnel(self, source, settings=""):
        code, log, _ = run_project({"tools/tunnel_test.gd": source}, "tools/tunnel_test.gd", settings=settings)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertRegex(log, r"TUNNEL mode=\S+ x=")
        return code, log

    def test_tunnel_test_passes_with_ray_ccd_and_catches_shape_ccd_and_no_ccd(self):
        code, log = self.tunnel(tunnel_script())
        self.assertEqual(code, 0, log)
        self.assertRegex(log, r"TUNNEL mode=1 x=\S+ ok")
        # The Gotcha: at 600-6000 px/s CCD_MODE_CAST_SHAPE ends exactly where CCD off does, past
        # the wall at six of seven speeds, while CCD_MODE_CAST_RAY stops the circle every time.
        speeds = (600, 1000, 1500, 2000, 3000, 4500, 6000)
        runs = [(mode, speed) for speed in speeds
                for mode in ("CCD_MODE_DISABLED", "CCD_MODE_CAST_SHAPE", "CCD_MODE_CAST_RAY")]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = dict(zip(runs, pool.map(lambda run: self.tunnel(tunnel_script(run[1], run[0])), runs)))
        end = {}
        for (mode, speed), (code, log) in results.items():
            found = re.search(r"TUNNEL mode=\d x=(\S+) (ok|FAIL: crossed)", log)
            self.assertEqual(code, 0 if found.group(2) == "ok" else 1, log)
            end[mode, speed] = (found.group(1), found.group(2))
        for speed in speeds:
            with self.subTest(speed=speed):
                self.assertEqual(end["CCD_MODE_CAST_SHAPE", speed], end["CCD_MODE_DISABLED", speed])
                self.assertEqual(end["CCD_MODE_CAST_RAY", speed][1], "ok")
        crossed = [speed for speed in speeds if end["CCD_MODE_CAST_SHAPE", speed][1] != "ok"]
        self.assertEqual(crossed, [600, 1500, 2000, 3000, 4500, 6000], end)

    def test_tunnel_test_3d_variant_passes_on_godot_physics_and_jolt(self):
        for engine in ("GodotPhysics3D", "Jolt Physics"):
            with self.subTest(engine=engine):
                code, log = self.tunnel(tunnel_script_3d("true"), f'[physics]\n3d/physics_engine="{engine}"\n')
                self.assertEqual(code, 0, log)
        code, log = self.tunnel(tunnel_script_3d("false"), '[physics]\n3d/physics_engine="GodotPhysics3D"\n')
        self.assertEqual(code, 1, "without CCD the 3D body must cross the wall: " + log)

    def test_rate_probe_matches_in_the_physics_step_and_drifts_in_process(self):
        probe = snippet(PHYSICS, "### 6. Frame-rate independence probe")
        scene = ('[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://player.gd" id="1"]\n'
                 '[node name="Main" type="Node2D"]\n[node name="Player" type="Node2D" parent="."]\n'
                 'script = ExtResource("1")\n')
        positions = {}
        for callback in ("_process", "_physics_process"):
            player = (f"extends Node2D\nvar velocity := Vector2.ZERO\nfunc {callback}(dt: float) -> void:\n"
                      "    velocity.y += 980.0 * dt\n    position += velocity * dt\n")
            for fps in ("30", "144"):
                code, log, _ = run_project(
                    {"tools/rate_probe.gd": probe, "main.tscn": scene, "player.gd": player},
                    "tools/rate_probe.gd", "res://main.tscn", "Player", cli=("--fixed-fps", fps))
                self.assertEqual(code, 0, log)
                self.assertNotRegex(log, SCRIPT_ERRORS)
                found = re.search(r"RATE position=\((\S+), (\S+)\)", log)
                self.assertTrue(found, log)
                positions[callback, fps] = float(found.group(2))
        self.assertEqual(positions["_physics_process", "30"], positions["_physics_process", "144"], positions)
        drift = positions["_process", "30"] - positions["_process", "144"]
        self.assertEqual(round(drift), 23, positions)   # "about 23 px apart after 2 s"

    def test_fixed_step_ccd_cap_body_tuning_and_layer_fragments(self):
        mover = "extends CharacterBody2D\nvar gravity := Vector2(0, 980)\n\n" + snippet(
            PHYSICS, "### 1. Fixed step for simulation")
        fragments = ("extends RefCounted\n\nfunc tunnelling(body, body2d, velocity: Vector2) -> Vector2:\n"
                     + textwrap.indent(snippet(PHYSICS, "### 2. Tunnelling: CCD"), "    ")
                     + "    return velocity\n\nfunc tune(body) -> void:\n"
                     + textwrap.indent(snippet(PHYSICS, "### 3. Body tuning"), "    ")
                     + "\nfunc layers(player, pickup) -> void:\n"
                     + textwrap.indent(snippet(PHYSICS, "### 4. Collision layer matrix"), "    "))
        runner = textwrap.dedent("""\
            extends SceneTree
            func _initialize() -> void:
                process_frame.connect(_run, CONNECT_ONE_SHOT)
            func _run() -> void:
                var mover = load("res://mover.gd").new()
                root.add_child(mover)
                for i in 60:
                    await physics_frame
                var steps := roundi(mover.velocity.y / (980.0 / 60.0))   # each step adds g * (1/60)
                var expected_y := 980.0 / 3600.0 * steps * (steps + 1) / 2.0   # semi-implicit Euler
                print("MOVER ", steps >= 58 and steps <= 60, " ", absf(mover.velocity.y - steps * 980.0 / 60.0) < 0.001,
                        " ", absf(mover.position.y - expected_y) < 0.01)
                var f = load("res://fragments.gd").new()
                var b3 := RigidBody3D.new()
                var b2 := RigidBody2D.new()
                print("CAP ", f.tunnelling(b3, b2, Vector2(300, 400)), " ", f.tunnelling(b3, b2, Vector2(3, 4)))
                print("CCD ", b3.continuous_cd, " ", b2.continuous_cd == RigidBody2D.CCD_MODE_CAST_RAY)
                for body in [RigidBody2D.new(), RigidBody3D.new()]:
                    f.tune(body)
                    var m: PhysicsMaterial = body.physics_material_override
                    print("TUNE ", [body.mass, body.linear_damp, body.gravity_scale, snappedf(m.bounce, 0.001),
                            snappedf(m.friction, 0.001)])
                    body.free()
                var player := CharacterBody2D.new()
                var pickup := Area2D.new()
                f.layers(player, pickup)
                print("LAYERS ", [player.collision_layer, player.collision_mask, pickup.collision_layer,
                        pickup.collision_mask, player.get_collision_mask_value(3)])
                for n in [b3, b2, player, pickup]:
                    n.free()
                quit(0)
        """)
        code, log, _ = run_project({"mover.gd": mover, "fragments.gd": fragments, "runner.gd": runner}, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "MOVER"), ["true true true"], "motion must use the fixed 1/60 s step")
        self.assertEqual(lines(log, "CAP"), ["(24.0, 32.0) (3.0, 4.0)"])
        self.assertEqual(lines(log, "CCD"), ["true true"])
        self.assertEqual(lines(log, "TUNE"), ["[2.0, 0.5, 1.5, 0.2, 0.8]"] * 2)
        self.assertEqual(lines(log, "LAYERS"), ["[2, 5, 8, 2, true]"])


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the GDScript examples")
class GameAiTests(unittest.TestCase):
    def fsm_files(self):
        def stub(name):
            return (f"class_name {name}State extends AIState\n"
                    f"func enter(machine: StateMachine) -> void:\n"
                    f"    machine.agent.events.append(\"enter {name}\")\n"
                    f"func exit(machine: StateMachine) -> void:\n"
                    f"    machine.agent.events.append(\"exit {name}\")\n")
        return {
            "state_machine.gd": snippet(AI, "## 1. State machine", index=0),
            "ai_state.gd": snippet(AI, "## 1. State machine", index=1),
            "chase_state.gd": snippet(AI, "## 1. State machine", index=2),
            "patrol_state.gd": stub("Patrol"),
            "search_state.gd": stub("Search"),
            "dead_state.gd": stub("Dead"),
            # A state that changes state from inside enter(): the case the queue exists for.
            "bounce_state.gd": stub("Bounce").replace(
                '"enter Bounce")\n', '"enter Bounce")\n    machine.request(PatrolState.new())\n', 1),
            "agent.gd": "extends RefCounted\nvar health := 10\nvar blackboard := {}\n"
                        "var global_position := Vector2.ZERO\nvar events: Array[String] = []\n",
        }

    def run_fsm(self, body):
        runner = ("extends SceneTree\nfunc _initialize() -> void:\n    var Agent = load(\"res://agent.gd\")\n"
                  + textwrap.indent(textwrap.dedent(body), "    ") + "    quit(0)\n")
        code, log, _ = run_project({**self.fsm_files(), "runner.gd": runner}, "runner.gd", import_first=True)
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        return log

    def test_state_machine_enters_first_state_queues_transitions_and_owns_shared_exits(self):
        log = self.run_fsm("""\
            var agent = Agent.new()
            var m := StateMachine.new(agent, BounceState.new())
            print("START ", agent.events, " ", m.current is PatrolState)
            m.tick(0.25)
            print("TIME ", m.time_in_state())
            agent.health = 0
            m.tick(0.1)
            m.tick(0.1)
            m.tick(0.1)
            print("DEAD ", agent.events, " ", m.current is DeadState, " ", snappedf(m.time_in_state(), 0.001))
        """)
        self.assertEqual(lines(log, "START"), ['["enter Bounce", "exit Bounce", "enter Patrol"] true'], log)
        self.assertEqual(lines(log, "TIME"), ["0.25"])
        self.assertEqual(lines(log, "DEAD"), [
            '["enter Bounce", "exit Bounce", "enter Patrol", "exit Patrol", "enter Dead"] true 0.2'], log)

    def test_chase_state_waits_min_time_and_uses_separate_exit_distances(self):
        log = self.run_fsm("""\
            var cases := [[true, Vector2(20, 0)], [true, Vector2(12, 0)], [false, Vector2(0.5, 0)], [false, Vector2(5, 0)]]
            for case in cases:
                var agent = Agent.new()
                agent.blackboard = {"can_see": case[0], "last_known_pos": case[1]}
                var m := StateMachine.new(agent, ChaseState.new())
                m.tick(0.3)
                var early: bool = m.current is ChaseState
                for i in 10:
                    m.tick(0.1)
                var now := "Chase" if m.current is ChaseState else (
                        "Patrol" if m.current is PatrolState else ("Search" if m.current is SearchState else "?"))
                print("CHASE ", early, " -> ", now)
        """)
        self.assertEqual(lines(log, "CHASE"), [
            "true -> Patrol",   # past GIVE_UP_DISTANCE (14), but only after MIN_TIME
            "true -> Chase",    # 12 is between the enter (10) and exit (14) thresholds
            "true -> Search",   # lost sight and reached the last known position
            "true -> Chase",    # lost sight, still walking to the last known position
        ], log)

    def test_sensor_sees_over_low_cover_but_not_through_walls_behind_or_out_of_range(self):
        runner = textwrap.dedent("""\
            extends SceneTree
            var sensor
            func _initialize() -> void:
                process_frame.connect(_run, CONNECT_ONE_SHOT)
            func box(size: Vector3, pos: Vector3) -> StaticBody3D:
                var body := StaticBody3D.new()
                var shape := CollisionShape3D.new()
                shape.shape = BoxShape3D.new()
                shape.shape.size = size
                body.add_child(shape)
                body.position = pos
                root.add_child(body)
                return body
            func look() -> bool:
                sensor.blackboard.erase("can_see")
                for i in 20:
                    await physics_frame
                return sensor.blackboard.get("can_see")
            func _run() -> void:
                var agent := CharacterBody3D.new()
                var capsule := CollisionShape3D.new()
                capsule.shape = CapsuleShape3D.new()
                capsule.position.y = 1.0
                agent.add_child(capsule)
                root.add_child(agent)
                var eye := Node3D.new()
                eye.position = Vector3(0, 1.6, 0)
                agent.add_child(eye)
                var target := StaticBody3D.new()
                var body_shape := CollisionShape3D.new()
                body_shape.shape = BoxShape3D.new()
                body_shape.shape.size = Vector3(1, 2, 1)
                body_shape.position.y = 1.0
                target.add_child(body_shape)
                target.position = Vector3(0, 0, -10)
                root.add_child(target)
                sensor = load("res://sensor_3d.gd").new()
                sensor.eye = eye
                sensor.target = target
                sensor.blackboard = {}
                agent.add_child(sensor)
                print("CLEAR ", await look(), " ", sensor.blackboard.get("last_known_pos"))
                var wall := box(Vector3(4, 4, 0.2), Vector3(0, 2, -5))
                print("WALL ", await look())
                wall.free()
                var low := box(Vector3(4, 1.2, 0.2), Vector3(0, 0.6, -9))   # hides the chest, not the head
                print("LOW_COVER ", await look())
                low.free()
                target.position = Vector3(10 * sin(deg_to_rad(50)), 0, -10 * cos(deg_to_rad(50)))
                print("CONE_50 ", await look())
                target.position = Vector3(10 * sin(deg_to_rad(60)), 0, -10 * cos(deg_to_rad(60)))
                print("CONE_60 ", await look())
                target.position = Vector3(0, 0, 10)
                print("BEHIND ", await look(), " ", sensor.blackboard.get("last_known_pos").is_equal_approx(
                        Vector3(10 * sin(deg_to_rad(50)), 0, -10 * cos(deg_to_rad(50)))))
                target.position = Vector3(0, 0, -25)
                print("FAR ", await look())
                sensor.hear(Vector3(0, 0, -50), 12.0)
                print("HEAR_FAR ", sensor.blackboard.has("heard_at"))
                sensor.hear(Vector3(0, 0, -8), 12.0)
                print("HEAR_NEAR ", sensor.blackboard.get("heard_at"))
                quit(0)
        """)
        files = {"sensor_3d.gd": snippet(AI, "## 2. Sight and hearing sensor"), "runner.gd": runner}
        code, log, _ = run_project(files, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        expected = {"CLEAR": "true (0.0, 0.0, -10.0)", "WALL": "false", "LOW_COVER": "true", "CONE_50": "true",
                    "CONE_60": "false", "BEHIND": "false true", "FAR": "false", "HEAR_FAR": "false",
                    "HEAR_NEAR": "(0.0, 0.0, -8.0)"}
        for tag, value in expected.items():
            self.assertEqual(lines(log, tag), [value], f"{tag}\n{log}")

    def test_astargrid_and_navigation_agent_claims_in_the_gotchas(self):
        text = re.sub(r"\s+", " ", (ROOT / "skills/disciplines/game-ai/SKILL.md").read_text(encoding="utf-8"))
        default = re.search(r"`AStarGrid2D` defaults to `(DIAGONAL_MODE_\w+)`, which cuts corners", text)
        safe = re.search(r"corners; set `(DIAGONAL_MODE_\w+)`", text)
        self.assertTrue(default and safe, "the AStarGrid2D Gotcha changed; update this test")
        self.assertIn("`NavigationAgent2D/3D` `velocity` and `velocity_computed` when avoidance is on", text)
        runner = textwrap.dedent("""\
            extends SceneTree
            func path_for(mode: int) -> Array:
                var g := AStarGrid2D.new()
                g.region = Rect2i(0, 0, 3, 3)
                g.diagonal_mode = mode
                g.update()
                g.set_point_solid(Vector2i(1, 0))
                return g.get_id_path(Vector2i(0, 0), Vector2i(2, 0))
            func _initialize() -> void:
                var c := ClassDB.class_get_integer_constant
                print("DEFAULT ", AStarGrid2D.new().diagonal_mode == c.call("AStarGrid2D", "%s"))
                print("CUTS ", path_for(c.call("AStarGrid2D", "%s")), " ", path_for(c.call("AStarGrid2D", "%s")))
                var g := AStarGrid2D.new()
                g.region = Rect2i(0, 0, 5, 3)
                g.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_NEVER
                g.update()
                var kept := []
                for change in ["none", "region", "cell_size", "offset"]:
                    g.set_point_solid(Vector2i(2, 0))
                    g.set_point_weight_scale(Vector2i(2, 1), 100.0)
                    match change:
                        "region": g.region = Rect2i(0, 0, 5, 3).grow_individual(0, 0, 0, 1)
                        "cell_size": g.cell_size = Vector2(2, 2)
                        "offset": g.offset = Vector2(3, 3)
                    g.update()
                    kept.append([change, g.is_point_solid(Vector2i(2, 0)), g.get_point_weight_scale(Vector2i(2, 1))])
                print("UPDATE ", kept)
                for x in range(1, 4):
                    g.set_point_weight_scale(Vector2i(x, 1), 100.0)
                var detour := g.get_id_path(Vector2i(0, 1), Vector2i(4, 1)).size()
                g.jumping_enabled = true
                print("JUMP ", detour, " ", g.get_id_path(Vector2i(0, 1), Vector2i(4, 1)))
                for cls in ["NavigationAgent2D", "NavigationAgent3D"]:
                    var props := ClassDB.class_get_property_list(cls).map(func(p): return p.name)
                    var agent: Node = ClassDB.instantiate(cls)
                    print("AGENT ", cls, " ", "avoidance_enabled" in props, " ", "velocity" in props, " ",
                            ClassDB.class_has_signal(cls, "velocity_computed"), " ", agent.avoidance_enabled)
                    agent.free()
                quit(0)
        """) % (default.group(1), default.group(1), safe.group(1))
        code, log, _ = run_project({"runner.gd": runner}, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "DEFAULT"), ["true"], "the default diagonal mode named in the text")
        self.assertEqual(lines(log, "CUTS"), ["[(0, 0), (1, 1), (2, 0)] [(0, 0), (0, 1), (1, 1), (2, 1), (2, 0)]"],
                         "the default cuts past the solid corner; the recommended mode walks around it")
        self.assertEqual(lines(log, "UPDATE"), ['[["none", true, 100.0], ["region", false, 1.0], '
                                                '["cell_size", false, 1.0], ["offset", false, 1.0]]'])
        self.assertEqual(lines(log, "JUMP"), ["7 [(0, 1), (4, 1)]"], "jumping ignores the weight scales")
        self.assertEqual(lines(log, "AGENT"), ["NavigationAgent2D true true true false",
                                               "NavigationAgent3D true true true false"])

    def test_priority_steering_spends_the_budget_in_order_and_arrive_settles(self):
        steering = snippet(AI, "## 3. Priority-truncated steering") + textwrap.dedent("""
            func run_cases() -> void:
                var pos := Vector2.ZERO
                var vel := Vector2.ZERO
                var avoid := Vector2(10, 0)
                var seek := Vector2(-10, 0)
                print("OPPOSED ", steer(pos, vel, [avoid, seek], 10.0))
                print("PARTIAL ", steer(pos, vel, [Vector2(3, 4), Vector2(0, 10)], 8.0))
                print("UNDER ", steer(pos, vel, [Vector2(1, 0), Vector2(0, 1)], 8.0))
                var target := Vector2(100, 50)
                var dt := 1.0 / 60.0
                var top_speed := 0.0
                for i in 600:                       # 10 s at 60 Hz
                    vel += steer(pos, vel, [arrive(pos, vel, target, 120.0, 30.0)], 400.0) * dt
                    pos += vel * dt
                    top_speed = maxf(top_speed, vel.length())
                print("ARRIVE ", pos.distance_to(target) < 0.5, " ", top_speed <= 120.0, " ", vel.length() < 2.0)
                print("AT_TARGET ", arrive(target, Vector2(3, 4), target, 120.0, 30.0))
        """)
        runner = ("extends SceneTree\nfunc _initialize() -> void:\n"
                  "    load(\"res://steering.gd\").new().run_cases()\n    quit(0)\n")
        code, log, _ = run_project({"steering.gd": steering, "runner.gd": runner}, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "OPPOSED"), ["(10.0, 0.0)"], "a weighted sum would cancel to zero")
        self.assertEqual(lines(log, "PARTIAL"), ["(3.0, 7.0)"])
        self.assertEqual(lines(log, "UNDER"), ["(1.0, 1.0)"])
        self.assertEqual(lines(log, "ARRIVE"), ["true true true"], "arrive must settle under max_speed")
        self.assertEqual(lines(log, "AT_TARGET"), ["(-3.0, -4.0)"])
        # The note under the snippet: through an untyped variable the literal is an untyped Array.
        caller = textwrap.dedent("""\
            extends SceneTree
            var s
            func _initialize() -> void:
                s = load("res://steering.gd").new()
                var wants: Array[Vector2] = [Vector2(10, 0), Vector2(-10, 0)]
                print("TYPED_VAR ", s.steer(Vector2.ZERO, Vector2.ZERO, wants, 10.0))
                call_deferred("_untyped")
                call_deferred("_done")
            func _untyped() -> void:
                print("UNTYPED ", s.steer(Vector2.ZERO, Vector2.ZERO, [Vector2(10, 0)], 10.0))
            func _done() -> void:
                quit(0)
        """)
        code, log, _ = run_project({"steering.gd": steering, "runner.gd": caller}, "runner.gd")
        self.assertEqual(lines(log, "TYPED_VAR"), ["(10.0, 0.0)"], log)
        self.assertEqual(lines(log, "UNTYPED"), [], log)
        self.assertIn("Invalid type in function 'steer'", log)


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the GDScript examples")
class PerformanceTests(unittest.TestCase):
    def test_pool_reuses_released_nodes_and_disables_them_while_idle(self):
        pool = "extends Node\nvar bullet_scene: PackedScene\n\n" + snippet(PERF, "### 4. Object pooling")
        runner = textwrap.dedent("""\
            extends SceneTree
            func _initialize() -> void:
                var scene := PackedScene.new()
                var proto := Node2D.new()
                scene.pack(proto)
                proto.free()
                var pool = load("res://pool.gd").new()
                pool.bullet_scene = scene
                var a = pool.acquire()
                print("NEW ", a.is_processing(), " ", a.visible)
                pool.release(a)
                print("IDLE ", a.is_processing(), " ", a.visible, " ", pool._pool.size())
                var again = pool.acquire()
                print("REUSED ", again == a, " ", again.is_processing(), " ", again.visible, " ", pool._pool.size())
                var fresh = pool.acquire()
                print("FRESH ", fresh != a)
                for n in [a, fresh, pool]:
                    n.free()
                quit(0)
        """)
        code, log, _ = run_project({"pool.gd": pool, "runner.gd": runner}, "runner.gd")
        self.assertEqual(code, 0, log)
        self.assertNotRegex(log, SCRIPT_ERRORS)
        self.assertEqual(lines(log, "NEW"), ["true true"])
        self.assertEqual(lines(log, "IDLE"), ["false false 1"])
        self.assertEqual(lines(log, "REUSED"), ["true true true 0"])
        self.assertEqual(lines(log, "FRESH"), ["true"])

    def test_time_process_monitor_is_the_worst_frame_of_each_second(self):
        text = re.sub(r"\s+", " ", (ROOT / PERF).read_text(encoding="utf-8"))
        self.assertIn("Performance.get_monitor(TIME_PROCESS) is the worst frame of the last second in "
                      "SECONDS, refreshed once a second", text)
        runner = textwrap.dedent("""\
            extends SceneTree
            var frame := 0
            var start := 0
            var values := []
            func _initialize() -> void:
                start = Time.get_ticks_msec()
            func _process(_dt: float) -> bool:
                frame += 1
                if frame == 30:
                    OS.delay_msec(40)                   # one slow frame
                var v := Performance.get_monitor(Performance.TIME_PROCESS)
                if values.is_empty() or values[-1] != v:
                    values.append(v)
                if Time.get_ticks_msec() - start < 3500:
                    return false
                print("TIME_PROCESS ", values.size() - 1, " ", values.max() >= 0.035, " ", values.max() < 1.0,
                        " ", frame > 50)
                return true
        """)
        code, log, _ = run_project({"runner.gd": runner}, "runner.gd")
        self.assertEqual(code, 0, log)
        found = re.search(r"TIME_PROCESS (\d+) (\w+) (\w+) (\w+)", log)
        self.assertTrue(found, log)
        changes, saw_slow_frame, in_seconds, many_frames = found.groups()
        self.assertLessEqual(int(changes), 5, "the value must hold for a second, not change per frame")
        self.assertEqual((saw_slow_frame, in_seconds, many_frames), ("true", "true", "true"), log)


if __name__ == "__main__":
    unittest.main()
