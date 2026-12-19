"""godot-dev-cycle: run_gate.py, the GDScript test runner, and the GDScript patterns and recipes."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/godot/godot-dev-cycle"
GATE = SKILL / "scripts/run_gate.py"
RUNNER = SKILL / "assets/test_runner.gd"
ENGINE = os.environ.get("GODOT_BIN") or os.environ.get("GODOT_MONO_BIN") or shutil.which("godot") or shutil.which("godot4")


def gdscript_block(path, heading, index=0):
    section = (SKILL / path).read_text(encoding="utf-8").split(heading, 1)[1]
    return re.findall(r"```gdscript\n(.*?)```", section, re.S)[index]


def gate(project, *args, env=None):
    done = subprocess.run([sys.executable, str(GATE), str(project), *args], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=600, env=env)
    return done.returncode, done.stdout + done.stderr


# A small GDScript game that the patterns and recipes test. Tabs, as the editor writes them.
GAME = {
    "project.godot": """\
        config_version=5
        [application]
        config/name="Gate fixture"
        run/main_scene="res://main.tscn"
        [autoload]
        GameState="*res://autoload/game_state.gd"
        [input]
        jump={"deadzone": 0.2, "events": []}
        [rendering]
        renderer/rendering_method="gl_compatibility"
    """,
    "main.gd": 'extends Node\n\nfunc _ready() -> void:\n\tprint("GAME_READY")\n',
    "main.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://main.gd" id="1"]\n'
                 '[node name="Main" type="Node"]\nscript = ExtResource("1")\n',
    "world/door.gd": ("class_name Door\nextends Node2D\n\nsignal opened\n\nvar is_open := false\n\n"
                      "func use_key(has_key: bool) -> void:\n\tif has_key and not is_open:\n"
                      "\t\tis_open = true\n\t\topened.emit()\n"),
    "world/door.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://world/door.gd" id="1"]\n'
                       '[node name="Door" type="Node2D"]\nscript = ExtResource("1")\n',
    "tests/levels/jumper.gd": ("extends CharacterBody2D\n\nfunc _physics_process(delta: float) -> void:\n"
                               "\tvelocity += get_gravity() * delta\n"
                               "\tif Input.is_action_just_pressed(\"jump\") and is_on_floor():\n"
                               "\t\tvelocity.y = -400.0\n\tmove_and_slide()\n"),
    "tests/levels/crate_gap.tscn": """\
        [gd_scene format=3]
        [ext_resource type="Script" path="res://tests/levels/jumper.gd" id="1"]
        [sub_resource type="RectangleShape2D" id="floor"]
        size = Vector2(400, 20)
        [sub_resource type="RectangleShape2D" id="body"]
        size = Vector2(16, 16)
        [node name="CrateGap" type="Node2D"]
        [node name="Floor" type="StaticBody2D" parent="."]
        [node name="Shape" type="CollisionShape2D" parent="Floor"]
        shape = SubResource("floor")
        [node name="Player" type="CharacterBody2D" parent="."]
        position = Vector2(0, -19)
        script = ExtResource("1")
        [node name="Shape" type="CollisionShape2D" parent="Player"]
        shape = SubResource("body")
    """,
    "enemies/enemy_stats.gd": ("class_name EnemyStats\nextends Resource\n\n@export var max_health := 3\n"
                               "@export var speed := 60.0\n"),
    "enemies/slime_stats.tres": ('[gd_resource type="Resource" script_class="EnemyStats" format=3]\n'
                                 '[ext_resource type="Script" path="res://enemies/enemy_stats.gd" id="1"]\n'
                                 '[resource]\nscript = ExtResource("1")\nmax_health = 3\n'),
    "enemies/king_slime_stats.tres": ('[gd_resource type="Resource" script_class="EnemyStats" format=3]\n'
                                      '[ext_resource type="Script" path="res://enemies/enemy_stats.gd" id="1"]\n'
                                      '[resource]\nscript = ExtResource("1")\nmax_health = 20\n'),
    "enemies/slime.gd": ("class_name Slime\nextends CharacterBody2D\n\nsignal died\n\n@export var stats: EnemyStats\n"
                         "var health := 0\n\nfunc _ready() -> void:\n\thealth = stats.max_health\n\n"
                         "func take_damage(amount: int) -> void:\n\tif health <= 0:\n\t\treturn\n"
                         "\thealth = maxi(health - amount, 0)\n\tif health == 0:\n\t\tdied.emit()\n"),
    "enemies/slime.tscn": """\
        [gd_scene format=3]
        [ext_resource type="Script" path="res://enemies/slime.gd" id="1"]
        [ext_resource type="Resource" path="res://enemies/slime_stats.tres" id="2"]
        [sub_resource type="CircleShape2D" id="shape"]
        [node name="Slime" type="CharacterBody2D"]
        script = ExtResource("1")
        stats = ExtResource("2")
        [node name="CollisionShape2D" type="CollisionShape2D" parent="."]
        shape = SubResource("shape")
        [node name="Hurtbox" type="Area2D" parent="."]
    """,
    "rules/combat.gd": ("class_name Combat\nextends RefCounted\n\nstatic func damage(attack: int, defense: int) -> int:\n"
                        "\treturn maxi(attack - defense, 1)\n"),
    "ui/menu.gd": 'extends Control\n\nfunc _ready() -> void:\n\t$Buttons/Play.grab_focus()\n',
    "ui/main_menu.tscn": """\
        [gd_scene format=3]
        [ext_resource type="Script" path="res://ui/menu.gd" id="1"]
        [node name="MainMenu" type="Control"]
        layout_mode = 3
        anchors_preset = 15
        anchor_right = 1.0
        anchor_bottom = 1.0
        grow_horizontal = 2
        grow_vertical = 2
        script = ExtResource("1")
        [node name="Buttons" type="VBoxContainer" parent="."]
        layout_mode = 1
        anchors_preset = 8
        anchor_left = 0.5
        anchor_top = 0.5
        anchor_right = 0.5
        anchor_bottom = 0.5
        offset_left = -60.0
        offset_top = -40.0
        offset_right = 60.0
        offset_bottom = 40.0
        [node name="Play" type="Button" parent="Buttons"]
        layout_mode = 2
        text = "Play"
        [node name="Quit" type="Button" parent="Buttons"]
        layout_mode = 2
        text = "Quit"
    """,
    "player/player.tscn": """\
        [gd_scene format=3]
        [sub_resource type="Animation" id="idle"]
        resource_name = "idle"
        length = 0.5
        loop_mode = 1
        [sub_resource type="Animation" id="run"]
        resource_name = "run"
        length = 0.5
        loop_mode = 1
        [sub_resource type="Animation" id="attack"]
        resource_name = "attack"
        length = 0.3
        [sub_resource type="AnimationLibrary" id="lib"]
        _data = {
        &"attack": SubResource("attack"),
        &"idle": SubResource("idle"),
        &"run": SubResource("run")
        }
        [node name="Player" type="CharacterBody2D"]
        [node name="AnimationPlayer" type="AnimationPlayer" parent="."]
        libraries = {
        &"": SubResource("lib")
        }
    """,
    "autoload/game_state.gd": ("extends Node\n\nsignal score_changed(value: int)\n\nvar score := 0\n\n"
                               "func add_score(points: int) -> void:\n\tscore += points\n\tscore_changed.emit(score)\n\n"
                               "func reset() -> void:\n\tscore = 0\n"),
    "save/save_game.gd": ("class_name SaveGame\nextends RefCounted\n\n"
                          "static func write(path: String, data: Dictionary) -> void:\n\tvar file := ConfigFile.new()\n"
                          "\tfor key in data:\n\t\tfile.set_value(\"player\", key, data[key])\n\tfile.save(path)\n\n"
                          "static func read(path: String) -> Dictionary:\n\tvar file := ConfigFile.new()\n"
                          "\tfile.load(path)  # a missing file leaves it empty, so the defaults apply\n"
                          "\treturn {\"coins\": file.get_value(\"player\", \"coins\", 0), "
                          "\"level\": file.get_value(\"player\", \"level\", 1)}\n"),
}

TESTS = {
    "tests/test_door.gd": ("SKILL.md", "### 1. A test for one element"),
    "tests/test_player_jump.gd": ("SKILL.md", "### 2. Input and physics in a test"),
    "tests/test_slime.gd": ("references/element-recipes.md", "## Scene"),
    "tests/test_combat.gd": ("references/element-recipes.md", "## Rules with no nodes"),
    "tests/test_enemy_stats.gd": ("references/element-recipes.md", "## Resource"),
    "tests/test_main_menu.gd": ("references/element-recipes.md", "## UI screen"),
    "tests/test_player_animation.gd": ("references/element-recipes.md", "## Animation"),
    "tests/test_game_state.gd": ("references/element-recipes.md", "## Autoload"),
    "tests/test_save_game.gd": ("references/element-recipes.md", "## Save data"),
}
TEST_COUNT = 14


def write_project(directory, files):
    for name, content in files.items():
        path = Path(directory) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content), encoding="utf-8")   # no-op for unindented files


def game_files():
    files = dict(GAME)
    files["tests/test_runner.gd"] = RUNNER.read_text(encoding="utf-8")
    for name, (doc, heading) in TESTS.items():
        files[name] = gdscript_block(doc, heading)
    return files


class RunGateCliTests(unittest.TestCase):
    """No engine needed."""

    def test_help_and_missing_project(self):
        code, out = gate("--help")
        self.assertEqual(code, 0, out)
        self.assertIn("gd-tests", out)
        with tempfile.TemporaryDirectory() as directory:
            code, out = gate(directory)
            self.assertEqual(code, 2, out)
            self.assertIn("no project.godot", out)

    def test_list_reports_each_stage_and_why_it_skips(self):
        with tempfile.TemporaryDirectory() as directory:
            write_project(directory, game_files())
            code, out = gate(directory, "--list")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^build\s+skip: no \.csproj")
        self.assertRegex(out, r"(?m)^gd-tests\s+res://tests/test_runner\.gd")
        self.assertRegex(out, r"(?m)^cs-tests\s+skip: no res://tests/GodotTestRunner\.cs")
        self.assertRegex(out, r"(?m)^smoke\s+res://main\.tscn")

    def test_a_copy_in_tools_finds_the_checkers_copied_next_to_it(self):
        # The CI template copies the gate and both checkers into the game's tools/ folder.
        with tempfile.TemporaryDirectory() as directory:
            write_project(directory, game_files())
            tools = Path(directory) / "tools"
            tools.mkdir()
            shutil.copy(GATE, tools / "run_gate.py")
            done = subprocess.run([sys.executable, str(tools / "run_gate.py"), directory, "--list"],
                                  capture_output=True, encoding="utf-8", timeout=60)
            self.assertRegex(done.stdout, r"(?m)^static\s+skip: no check_godot_project\.py", done.stdout)
            self.assertRegex(done.stdout, r"(?m)^compile\s+skip: no check_scripts_compile\.gd", done.stdout)
            shutil.copy(ROOT / "skills/godot/godot-nodes-scenes/scripts/check_godot_project.py", tools)
            shutil.copy(ROOT / "skills/godot/godot-gdscript/assets/check_scripts_compile.gd", tools)
            done = subprocess.run([sys.executable, str(tools / "run_gate.py"), directory, "--list"],
                                  capture_output=True, encoding="utf-8", timeout=60)
            self.assertRegex(done.stdout, r"(?m)^static\s+\S*tools[\\/]check_godot_project\.py", done.stdout)
            self.assertRegex(done.stdout, r"(?m)^compile\s+\S*tools[\\/]check_scripts_compile\.gd", done.stdout)

    def test_missing_godot_binary_is_exit_2(self):
        with tempfile.TemporaryDirectory() as directory:
            write_project(directory, {"project.godot": "config_version=5\n"})
            env = {k: v for k, v in os.environ.items() if k not in ("GODOT_BIN", "GODOT_MONO_BIN")}
            env["PATH"] = ""
            code, out = gate(directory, "--godot", str(Path(directory) / "no-godot"), env=env)
        self.assertEqual(code, 2, out)
        self.assertIn("no Godot binary", out)


class RunGateDotnetEnvTests(unittest.TestCase):
    """The gate points Godot at the .NET that builds the project."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("run_gate", GATE)
        cls.gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gate)

    @unittest.skipIf(os.name == "nt", "a shell script stands in for dotnet")
    def test_dotnet_root_follows_the_dotnet_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            sdk = Path(directory) / "dotnet10"
            sdk.mkdir()
            fake = sdk / "dotnet"
            fake.write_text("#!/bin/sh\nexit 0\n")
            fake.chmod(0o755)
            env = self.gate.dotnet_env({"PATH": f"{sdk}{os.pathsep}/usr/bin"})
            self.assertEqual(Path(env["DOTNET_ROOT"]), sdk.resolve())
            kept = self.gate.dotnet_env({"PATH": str(sdk), "DOTNET_ROOT": "/opt/dotnet"})
            self.assertEqual(kept["DOTNET_ROOT"], "/opt/dotnet")
            self.assertNotIn("DOTNET_ROOT", self.gate.dotnet_env({"PATH": directory}))

    def test_benign_and_allowed_error_lines_do_not_count(self):
        log = ("ERROR: EditorSettings not instantiated yet when getting setting \"export/android/x\".\n"
               "ERROR: Known plugin warning from addons/thing\n"
               "ERROR: Failed loading resource: res://missing.tres.\n")
        self.assertEqual(self.gate.first_errors(log, ["addons/thing"]), "ERROR: Failed loading resource: res://missing.tres.")
        self.assertIn("addons/thing", self.gate.first_errors(log))

    def test_known_failures_get_a_hint(self):
        self.assertIn("DOTNET_ROOT", self.gate.hint_for("ERROR: .NET: Failed to load compatible .NET runtime"))
        self.assertIn(".NET 10 SDK first", self.gate.hint_for("error NETSDK1045: The current .NET SDK does not support"))
        self.assertEqual("", self.gate.hint_for("ERROR: something else"))


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the gate end to end")
class RunGateGdscriptTests(unittest.TestCase):
    def run_gate_on(self, files, *args):
        with tempfile.TemporaryDirectory() as directory:
            write_project(directory, files)
            return gate(directory, "--godot", ENGINE, *args)

    def test_published_patterns_and_recipes_pass_the_gate(self):
        code, out = self.run_gate_on(game_files(), "--marker", "GAME_READY", "--json")
        report = json.loads(out[out.index("{"):])
        stages = {stage["name"]: stage for stage in report["stages"]}
        self.assertTrue(report["passed"], out)
        for name in ("static", "import", "compile", "gd-tests", "smoke"):
            self.assertEqual(stages[name]["status"], "pass", out)
        self.assertEqual(stages["build"]["status"], "skip")
        self.assertEqual(stages["gd-tests"]["detail"], f"Results: {TEST_COUNT} passed, 0 failed", out)
        self.assertEqual(code, 0, out)

    def test_a_broken_rule_fails_gd_tests_and_stops_the_gate(self):
        files = game_files()
        files["rules/combat.gd"] = files["rules/combat.gd"].replace("maxi(attack - defense, 1)", "maxi(attack - defense, 0)")
        code, out = self.run_gate_on(files)
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"FAIL\s+gd-tests")
        self.assertRegex(out, r"NOT-RUN\s+smoke")

    def test_a_crashing_main_scene_fails_smoke(self):
        files = game_files()
        files["main.gd"] = 'extends Node\n\nfunc _ready() -> void:\n\tvar missing = null\n\tmissing.call("boom")\n'
        code, out = self.run_gate_on(files)
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"FAIL\s+smoke.*SCRIPT ERROR")

    def test_a_missing_marker_and_a_parse_error_fail(self):
        code, out = self.run_gate_on(game_files(), "--marker", "NEVER_PRINTED")
        self.assertEqual(code, 1, out)
        self.assertIn("never appeared", out)
        files = game_files()
        files["world/door.gd"] += "\nfunc broken(:\n"
        code, out = self.run_gate_on(files, "--keep-going")
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"FAIL\s+compile")

    def test_runner_reports_failures_errors_and_timeouts(self):
        files = {
            "project.godot": "config_version=5\n",
            "tests/test_runner.gd": RUNNER.read_text(encoding="utf-8"),
            "tests/test_good.gd": ("extends RefCounted\n\nfunc test_sync(t) -> void:\n\tt.equal(4, 2 + 2, \"adds\")\n\n"
                                   "func test_async(t) -> void:\n\tawait t.physics_frames(2)\n\tt.check(true, \"waits\")\n\n"
                                   "func test_expected_error(t) -> void:\n\tt.expect_error(\"on purpose\")\n"
                                   "\tpush_error(\"failing on purpose\")\n"),
            "tests/sub/test_bad.gd": ("extends RefCounted\n\nfunc test_wrong(t) -> void:\n\tt.equal(3, 1 + 1, \"maths\")\n\n"
                                      "func test_error_after_await(t) -> void:\n\tawait t.process_frames(1)\n"
                                      "\tvar missing = null\n\tmissing.call(\"boom\")\n\n"
                                      "func test_hangs(t) -> void:\n\tawait t.tree.create_timer(60).timeout\n\n"
                                      "func test_int_is_not_float(t) -> void:\n\tt.equal(1, 1.0, \"types\")\n"),
        }
        with tempfile.TemporaryDirectory() as directory:
            write_project(directory, files)
            subprocess.run([ENGINE, "--headless", "--path", directory, "--import"], capture_output=True, timeout=120)

            def runner(*args):
                done = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://tests/test_runner.gd",
                                       "--", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=120)
                return done.returncode, done.stdout + done.stderr

            code, log = runner("--timeout", "1")
            self.assertEqual(code, 1, log)
            self.assertIn("Results: 3 passed, 4 failed", log)
            self.assertIn("FAIL test_bad::test_wrong: maths: expected 3, got 2", log)
            self.assertRegex(log, r"FAIL test_bad::test_error_after_await: error: Invalid call")
            self.assertIn("FAIL test_bad::test_hangs: timed out after 1.0 s", log)
            self.assertIn("FAIL test_bad::test_int_is_not_float: types: expected 1, got 1.0", log)
            code, log = runner("--filter", "test_good")
            self.assertEqual(code, 0, log)
            self.assertIn("Results: 3 passed, 0 failed", log)
            code, log = runner("--filter", "nothing_matches")
            self.assertEqual(code, 1, log)
            self.assertIn("no test_* method or standalone check", log)

    def test_runner_runs_standalone_scenetree_checks(self):
        # The form other Godot skills ship: extends SceneTree, run with --script, judged by its exit code.
        files = {
            "project.godot": "config_version=5\n",
            "tests/test_runner.gd": RUNNER.read_text(encoding="utf-8"),
            "tests/test_unit.gd": "extends RefCounted\n\nfunc test_sync(t) -> void:\n\tt.equal(4, 2 + 2, \"adds\")\n",
            "tests/test_check_ok.gd": "extends SceneTree\n\nfunc _initialize() -> void:\n\tprint(\"all good\")\n\tquit(0)\n",
            "tests/test_check_fails.gd": ("extends SceneTree\n\nfunc _initialize() -> void:\n"
                                          "\tpush_error(\"door stayed shut\")\n\tquit(1)\n"),
            "tests/test_check_silent.gd": ("extends SceneTree\n\nfunc _initialize() -> void:\n\t_boom()\n\tquit(0)\n\n"
                                           "func _boom() -> void:\n\tvar missing = null\n\tmissing.call(\"boom\")\n"),
            "tests/test_check_hangs.gd": "extends SceneTree\n\nfunc _initialize() -> void:\n\tpass\n",
        }
        with tempfile.TemporaryDirectory() as directory:
            write_project(directory, files)
            subprocess.run([ENGINE, "--headless", "--path", directory, "--import"], capture_output=True, timeout=120)

            def runner(*args):
                done = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://tests/test_runner.gd",
                                       "--", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=180)
                return done.returncode, done.stdout + done.stderr

            code, log = runner("--timeout", "1")
            self.assertEqual(code, 1, log)
            self.assertIn("Results: 2 passed, 3 failed", log)
            self.assertIn("PASS test_check_ok (standalone)", log)
            self.assertIn("PASS test_unit::test_sync", log)
            self.assertRegex(log, r"FAIL test_check_fails \(standalone\): exit code 1; ERROR: door stayed shut")
            self.assertRegex(log, r"FAIL test_check_silent \(standalone\): SCRIPT ERROR: .*Invalid call")
            self.assertIn("FAIL test_check_hangs (standalone): timed out after 21.0 s", log)
            self.assertNotRegex(log, r"(?m)^ERROR:", "the runner itself logged an error")
            code, log = runner("--filter", "check_ok")
            self.assertEqual(code, 0, log)
            self.assertIn("Results: 1 passed, 0 failed", log)


if __name__ == "__main__":
    unittest.main()
