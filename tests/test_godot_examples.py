"""Run published GDScript examples in Godot."""
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
ENGINE = os.environ.get("GODOT_BIN") or shutil.which("godot") or shutil.which("godot4")
if not ENGINE and Path("/Applications/Godot.app/Contents/MacOS/Godot").is_file():
    ENGINE = "/Applications/Godot.app/Contents/MacOS/Godot"


def setUpModule():
    """An editor missing its .NET host can hang on a dialog even with --headless."""
    if os.environ.get("GODOT_MONO_BIN"):
        if not shutil.which("dotnet"):
            raise RuntimeError("GODOT_MONO_BIN tests require the .NET 10 SDK on PATH")
        sdks = subprocess.check_output(["dotnet", "--list-sdks"], text=True, timeout=15)
        if not re.search(r"(?m)^10\.", sdks):
            raise RuntimeError(f"Godot 4.8 C# examples need the .NET 10 SDK. Found: {sdks}")
    elif ENGINE and not (shutil.which("dotnet") or os.environ.get("DOTNET_ROOT")):
        version = subprocess.check_output([ENGINE, "--version"], text=True, timeout=15)
        if ".mono." in version:
            raise RuntimeError("Point GODOT_BIN at a standard Godot editor or install the matching .NET runtime")


def snippet(path, heading, language="gdscript", index=0):
    """The index-th code block after heading (0 = the first one)."""
    section = (ROOT / path).read_text(encoding="utf-8").split(heading, 1)[1]
    blocks = re.findall(r"```" + language + r"\n(.*?)```", section, re.S)
    if len(blocks) <= index:
        raise AssertionError(f"Missing {language} example {index} after {heading} in {path}")
    return blocks[index]


class GodotDiagnosticError(AssertionError):
    """A completed, successful process still emitted engine/script errors."""


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run GDScript examples")
class GodotExamplesTests(unittest.TestCase):
    def run_godot(self, files, body, timeout=20, complete=True, import_first=False, project_settings=""):
        """Use an isolated project; Godot can exit zero after a script/runtime error.

        import_first builds the global class cache, so published `class_name` scripts can
        name each other as types exactly as written.
        """
        runner = "extends SceneTree\n\nfunc _initialize():\n    call_deferred(\"_run\")\n\nfunc _run():\n"
        runner += textwrap.indent(textwrap.dedent(body).strip() + "\n", "    ")
        if complete:
            runner += '    print("GODOT_EXAMPLES_COMPLETE")\n    quit(0)\n'
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/name="Example tests"\n'
                '[rendering]\nrenderer/rendering_method="gl_compatibility"\n' + project_settings,
                encoding="utf-8",
            )
            for name, source in {**files, "runner.gd": runner}.items():
                target = project / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source, encoding="utf-8")
            try:
                if import_first:
                    subprocess.run([ENGINE, "--headless", "--path", directory, "--import"],
                                   capture_output=True, text=True, timeout=timeout)
                result = subprocess.run(
                    [ENGINE, "--headless", "--path", directory, "--log-file",
                     str(project / "godot.log"), "--script", "runner.gd"],
                    capture_output=True, text=True, timeout=timeout,
                )
            except subprocess.TimeoutExpired as error:
                self.fail(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("GODOT_EXAMPLES_COMPLETE", result.stdout, output)
        if re.search(r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:)", output):
            raise GodotDiagnosticError(output)

    def run_compile_check(self, files, timeout=60):
        """Import a throwaway project, then run godot-gdscript's compile check on it."""
        check = ROOT / "skills/godot/godot-gdscript/assets/check_scripts_compile.gd"
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/name="Compile check"\n', encoding="utf-8"
            )
            for name, source in files.items():
                (project / name).write_text(source, encoding="utf-8")
            output = ""
            for args in (["--import"], ["--script", str(check)]):
                try:
                    result = subprocess.run(
                        [ENGINE, "--headless", "--path", directory, *args],
                        capture_output=True, text=True, timeout=timeout,
                    )
                except subprocess.TimeoutExpired as error:
                    self.fail(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
                output += result.stdout + result.stderr
        return result.returncode, output

    def run_asset(self, relative, files, *args, code=0, project_settings="", import_first=False):
        """Exercise the published runner in the project as a user would copy it."""
        script = ROOT / "skills/godot" / relative
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text('config_version=5\n' + project_settings, encoding="utf-8")
            for name, content in files.items():
                path = project / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(textwrap.dedent(content), encoding="utf-8")
            shutil.copyfile(script, project / script.name)
            if import_first:
                subprocess.run([ENGINE, "--headless", "--path", directory, "--import"],
                               capture_output=True, timeout=25)
            command = [ENGINE, "--headless", "--path", directory, "--script", "res://" + script.name]
            if args:
                command.extend(["--", *args])
            result = subprocess.run(command, capture_output=True, timeout=25, encoding="utf-8", errors="replace")
            log = result.stdout + result.stderr
            self.assertEqual(result.returncode, code, log)
            self.assertNotIn("SCRIPT ERROR:", log)
            if code == 0:
                self.assertNotIn("ERROR:", log)
            return log

    def test_frame_stats_exercises_the_scene_and_checks_the_budget(self):
        asset = ROOT / "skills/disciplines/performance-optimization/assets/frame_stats.gd"
        files = {
            "main.tscn": """\
                [gd_scene load_steps=2 format=3]
                [ext_resource type="Script" path="res://bench.gd" id="1"]
                [node name="Bench" type="Node"]
                script = ExtResource("1")
            """,
            "bench.gd": """\
                extends Node
                func _ready():
                    print("BENCH_SCENE_READY")
                func _process(_dt):
                    OS.delay_usec(1000)
            """,
        }
        log = self.run_asset(asset, files, "res://main.tscn", "1", "30000")
        self.assertIn("BENCH_SCENE_READY", log)
        self.assertIn("over_budget=0/1", log)
        log = self.run_asset(asset, files, "res://main.tscn", "20", "0.01", code=1)
        self.assertIn("over_budget=20/20", log)
        self.assertRegex(log, r"FRAME avg=.*p95=.*p99=.*max=")

    def test_frame_stats_rejects_invalid_inputs_without_reporting_a_pass(self):
        asset = ROOT / "skills/disciplines/performance-optimization/assets/frame_stats.gd"
        self.assertIn("Could not load benchmark scene", self.run_asset(asset, {}, code=2))
        for count, budget in [("0", "16"), ("-1", "16"), ("1.5", "16"), ("5", "1ms"), ("2", "0")]:
            with self.subTest(count=count, budget=budget):
                log = self.run_asset(asset, {}, "res://main.tscn", count, budget, code=2)
                self.assertIn("positive sample count", log)
                self.assertNotIn("FRAME avg=", log)

    def test_perf_probe_reports_a_stall_and_times_a_step(self):
        probe = (ROOT / "skills/godot/godot-android-performance/assets/perf_probe.gd").read_text(encoding="utf-8")
        runner = textwrap.dedent("""\
            extends SceneTree
            func _initialize():
                call_deferred("_run")
            func _run():
                var script = load("res://perf_probe.gd")
                var probe = script.new()
                probe.interval = 0.05
                probe.stall_ms = 300.0
                root.add_child(probe)
                for i in 3:
                    await process_frame
                OS.delay_msec(450)
                for i in 4:
                    await process_frame
                OS.delay_msec(60)
                await process_frame
                if script.measure("double", func(): return 21 * 2) != 42:
                    push_error("measure did not return the step's result")
                quit(0)
        """)
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text('config_version=5\n', encoding="utf-8")
            (project / "perf_probe.gd").write_text(probe, encoding="utf-8")
            (project / "runner.gd").write_text(runner, encoding="utf-8")
            result = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "runner.gd"],
                                    capture_output=True, text=True, timeout=40)
        log = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, log)
        self.assertRegex(log, r"PERF start renderer=")
        self.assertRegex(log, r"PERF stall \d+ ms in .*pipelines compiled meanwhile: \d+")
        self.assertRegex(log, r"PERF \S+ fps=[\d.]+ worst=\d+ms gpu=[\d.]+ms .*tris=\d+k draws=\d+")
        self.assertIn("PERF step double:", log)
        self.assertNotRegex(log, r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:)")

    def test_android_quality_preset_reaches_code_built_nodes(self):
        quality = snippet("skills/godot/godot-android-performance/SKILL.md", "### 1. One quality preset")
        body = """
            var scene := Node3D.new()
            root.add_child(scene)
            var env := WorldEnvironment.new()
            env.environment = Environment.new()
            env.environment.glow_enabled = true
            scene.add_child(env)
            var sun := DirectionalLight3D.new()
            scene.add_child(sun)
            var lamp := OmniLight3D.new()
            lamp.add_to_group("decor_lights")
            scene.add_child(lamp)
            var preset = load("res://quality.gd")
            preset.apply(scene, true)
            var vp := scene.get_viewport()
            var ok := vp.msaa_3d == Viewport.MSAA_DISABLED and vp.mesh_lod_threshold == 8.0
            ok = ok and vp.scaling_3d_mode == Viewport.SCALING_3D_MODE_BILINEAR
            ok = ok and not env.environment.glow_enabled and not lamp.visible
            ok = ok and sun.directional_shadow_mode == DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
            preset.apply(scene, false)
            ok = ok and vp.msaa_3d == Viewport.MSAA_2X and env.environment.glow_enabled and lamp.visible
            ok = ok and sun.directional_shadow_mode == DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
            if not ok:
                push_error("quality preset did not apply")
        """
        self.run_godot({"quality.gd": quality}, body)

    NAV_SCENE = """\
        [gd_scene format=3]
        [sub_resource type="NavigationPolygon" id="np"]
        vertices = PackedVector2Array(0, 0, 400, 0, 400, 400, 0, 400)
        polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3)])
        outlines = Array[PackedVector2Array]([PackedVector2Array(0, 0, 400, 0, 400, 400, 0, 400)])
        [node name="Level" type="Node2D"]
        [node name="NavigationRegion2D" type="NavigationRegion2D" parent="."]
        navigation_polygon = SubResource("np")
        [node name="Enemy" type="CharacterBody2D" parent="."]
        position = Vector2(50, 50)
        [node name="NavigationAgent2D" type="NavigationAgent2D" parent="Enemy"]
        [node name="Goal" type="Marker2D" parent="." groups=["nav_target"]]
        position = Vector2(350, 350)
    """

    def test_navigation_checker_reports_unbaked_split_and_misplaced_agents(self):
        asset = "godot-navigation/assets/check_navigation.gd"
        scene = self.NAV_SCENE
        log = self.run_asset(asset, {"level.tscn": scene}, "res://level.tscn")
        self.assertIn("navigation problems: 0", log)
        split = scene.replace(
            "vertices = PackedVector2Array(0, 0, 400, 0, 400, 400, 0, 400)\n"
            "        polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3)])",
            "vertices = PackedVector2Array(0, 0, 150, 0, 150, 400, 0, 400, 250, 0, 400, 0, 400, 400, 250, 400)\n"
            "        polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3), PackedInt32Array(4, 5, 6, 7)])")
        self.assertNotEqual(split, scene)
        log = self.run_asset(asset, {"level.tscn": split}, "res://level.tscn", code=1)
        self.assertIn("Enemy/NavigationAgent2D cannot reach Goal", log)
        unbaked = re.sub(r"(?m)^\s*(vertices|polygons) = .*\n", "", scene)
        log = self.run_asset(asset, {"level.tscn": unbaked}, "res://level.tscn", code=1)
        self.assertIn("NavigationRegion2D has no baked polygons", log)
        self.assertIn("navigation problems: 0", self.run_asset(
            asset, {"level.tscn": unbaked}, "res://level.tscn", "--bake"))
        off_mesh = scene.replace("position = Vector2(50, 50)", "position = Vector2(-80, 50)")
        log = self.run_asset(asset, {"level.tscn": off_mesh}, "res://level.tscn", code=1)
        self.assertIn("starts 80.00 units off the navigation mesh", log)
        layers = scene.replace('parent="Enemy"]', 'parent="Enemy"]\nnavigation_layers = 2')
        log = self.run_asset(asset, {"level.tscn": layers}, "res://level.tscn", code=1)
        self.assertIn("uses navigation_layers 2 but no enabled region", log)

    def test_navigation_checker_bakes_a_3d_level_and_finds_the_gap_in_a_wall(self):
        scene = """\
            [gd_scene format=3]
            [sub_resource type="NavigationMesh" id="nm"]
            [sub_resource type="BoxShape3D" id="floor"]
            size = Vector3(20, 1, 20)
            [sub_resource type="BoxShape3D" id="wall"]
            size = Vector3(1, 3, 20)
            [node name="Level" type="Node3D"]
            [node name="NavigationRegion3D" type="NavigationRegion3D" parent="."]
            navigation_mesh = SubResource("nm")
            [node name="Floor" type="StaticBody3D" parent="NavigationRegion3D"]
            transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 0, -0.5, 0)
            [node name="Shape" type="CollisionShape3D" parent="NavigationRegion3D/Floor"]
            shape = SubResource("floor")
            [node name="Wall" type="StaticBody3D" parent="NavigationRegion3D"]
            transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 1.5, 0)
            [node name="Shape" type="CollisionShape3D" parent="NavigationRegion3D/Wall"]
            shape = SubResource("wall")
            [node name="Enemy" type="CharacterBody3D" parent="."]
            transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, -5, 0, 0)
            [node name="NavigationAgent3D" type="NavigationAgent3D" parent="Enemy"]
            [node name="Goal" type="Marker3D" parent="." groups=["nav_target"]]
            transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 5, 0, 0)
        """
        asset = "godot-navigation/assets/check_navigation.gd"
        log = self.run_asset(asset, {"level.tscn": scene}, "res://level.tscn", "--bake", code=1)
        self.assertIn("Enemy/NavigationAgent3D cannot reach Goal", log)
        gap = scene.replace("size = Vector3(1, 3, 20)", "size = Vector3(1, 3, 12)").replace(
            "0, 0, 1, 0, 1.5, 0)", "0, 0, 1, 0, 1.5, -4)")
        log = self.run_asset(asset, {"level.tscn": gap}, "res://level.tscn", "--bake")
        self.assertIn("navigation problems: 0", log)

    def test_navigation_agent_pattern_walks_around_a_wall_with_and_without_avoidance(self):
        enemy = snippet("skills/godot/godot-navigation/SKILL.md", "### 1. An agent-driven CharacterBody2D")
        body = """
            for avoid in [false, true]:
                var level := Node2D.new()
                root.add_child(level)
                var region := NavigationRegion2D.new()
                var outline := NavigationPolygon.new()
                outline.agent_radius = 12.0
                outline.add_outline(PackedVector2Array([Vector2(0, 0), Vector2(400, 0), Vector2(400, 400), Vector2(0, 400)]))
                region.navigation_polygon = outline
                level.add_child(region)
                var wall := StaticBody2D.new()
                var wall_shape := CollisionShape2D.new()
                wall_shape.shape = RectangleShape2D.new()
                wall_shape.shape.size = Vector2(40, 300)
                wall.add_child(wall_shape)
                wall.position = Vector2(200, 150)
                region.add_child(wall)
                region.bake_navigation_polygon(false)
                var enemy := CharacterBody2D.new()
                var shape := CollisionShape2D.new()
                shape.shape = CircleShape2D.new()
                shape.shape.radius = 10.0
                enemy.add_child(shape)
                var agent := NavigationAgent2D.new()
                agent.name = "NavigationAgent2D"
                agent.avoidance_enabled = avoid
                enemy.add_child(agent)
                enemy.set_script(load("res://enemy.gd"))
                enemy.speed = 300.0
                enemy.position = Vector2(50, 50)
                level.add_child(enemy)
                enemy.go_to(Vector2(350, 50))
                var frames := 0
                while frames < 600 and not (frames > 10 and agent.is_navigation_finished()):
                    await physics_frame
                    frames += 1
                if not agent.is_navigation_finished() or enemy.global_position.distance_to(Vector2(350, 50)) > 15.0:
                    push_error("agent (avoidance %s) stopped at %s" % [avoid, enemy.global_position])
                if frames > 300:
                    push_error("agent (avoidance %s) took %d frames; max_speed is not applied" % [avoid, frames])
                level.free()
        """
        self.run_godot({"enemy.gd": enemy}, body, timeout=40)

    def test_navigation_wait_helper_and_grid_pattern(self):
        skill = "skills/godot/godot-navigation/SKILL.md"
        helper = "extends Node2D\n\n" + snippet(skill, "### 2. Wait for the map") + "\n" + snippet(
            skill, "### 4. AStarGrid2D on a TileMapLayer")
        body = """
            var helper = load("res://helper.gd").new()
            helper.position = Vector2(50, 50)
            root.add_child(helper)
            if await helper.wait_for_navigation(10):
                push_error("wait_for_navigation returned true with no navigation region")
            var region := NavigationRegion2D.new()
            var outline := NavigationPolygon.new()
            outline.add_outline(PackedVector2Array([Vector2(0, 0), Vector2(400, 0), Vector2(400, 400), Vector2(0, 400)]))
            region.navigation_polygon = outline
            root.add_child(region)
            region.bake_navigation_polygon(false)
            if not await helper.wait_for_navigation():
                push_error("wait_for_navigation timed out with a baked region")
            var map: RID = helper.get_world_2d().navigation_map
            if NavigationServer2D.map_get_path(map, Vector2(50, 50), Vector2(300, 300), true).is_empty():
                push_error("path still empty after wait_for_navigation")

            var tiles := TileSet.new()
            tiles.tile_size = Vector2i(16, 16)
            tiles.add_physics_layer()
            var atlas := TileSetAtlasSource.new()
            atlas.texture = ImageTexture.create_from_image(Image.create(32, 16, false, Image.FORMAT_RGBA8))
            atlas.texture_region_size = Vector2i(16, 16)
            atlas.create_tile(Vector2i(0, 0))
            atlas.create_tile(Vector2i(1, 0))
            tiles.add_source(atlas, 0)
            var wall := atlas.get_tile_data(Vector2i(1, 0), 0)
            wall.add_collision_polygon(0)
            wall.set_collision_polygon_points(0, 0, PackedVector2Array([Vector2(-8, -8), Vector2(8, -8), Vector2(8, 8), Vector2(-8, 8)]))
            var layer := TileMapLayer.new()
            layer.tile_set = tiles
            root.add_child(layer)
            for x in 5:
                for y in 5:
                    layer.set_cell(Vector2i(x, y), 0, Vector2i(0, 0))
            for y in 4:
                layer.set_cell(Vector2i(2, y), 0, Vector2i(1, 0))
            helper.build_grid(layer)
            var cells: Array[Vector2i] = helper.cells_between(Vector2i(0, 0), Vector2i(4, 0))
            if cells.is_empty() or cells[-1] != Vector2i(4, 0):
                push_error("no grid path around the wall: %s" % [cells])
            for i in range(1, cells.size()):
                var a := cells[i - 1]
                var b := cells[i]
                if helper.grid.is_point_solid(b):
                    push_error("grid path crosses a wall tile at %s" % b)
                var side_a := Vector2i(a.x, b.y)
                var side_b := Vector2i(b.x, a.y)
                if a.x != b.x and a.y != b.y and (helper.grid.is_point_solid(side_a) or helper.grid.is_point_solid(side_b)):
                    push_error("grid path cuts a wall corner from %s to %s" % [a, b])
            layer.set_cell(Vector2i(2, 4), 0, Vector2i(1, 0))
            helper.build_grid(layer)
            if not helper.cells_between(Vector2i(0, 0), Vector2i(4, 0)).is_empty():
                push_error("grid path found through a closed wall")
        """
        self.run_godot({"helper.gd": helper}, body, timeout=40)

    def test_particle_checker_flags_invisible_and_broken_emitters(self):
        scene = """\
            [gd_scene format=3]
            [sub_resource type="ParticleProcessMaterial" id="spark"]
            gravity = Vector3(0, 98, 0)
            initial_velocity_min = 40.0
            initial_velocity_max = 60.0
            [sub_resource type="ParticleProcessMaterial" id="smoke"]
            gravity = Vector3(0, -2, 0)
            color = Color(0.5, 0.5, 0.5, 1)
            [sub_resource type="StandardMaterial3D" id="mat"]
            vertex_color_use_as_albedo = true
            billboard_mode = 3
            [sub_resource type="QuadMesh" id="quad"]
            material = SubResource("mat")
            [node name="FX" type="Node3D"]
            [node name="Sparks" type="GPUParticles2D" parent="."]
            one_shot = true
            explosiveness = 1.0
            process_material = SubResource("spark")
            [node name="Smoke" type="GPUParticles3D" parent="."]
            process_material = SubResource("smoke")
            draw_pass_1 = SubResource("quad")
        """
        asset = "godot-particles/assets/check_particles.gd"
        self.assertIn("particle problems: 0, warnings: 0 (emitters: 2)",
                      self.run_asset(asset, {"fx.tscn": scene}, "res://fx.tscn"))
        cases = {
            'process_material = SubResource("spark")\n': ("", "Sparks (GPUParticles2D) emits nothing"),
            'draw_pass_1 = SubResource("quad")\n': ("", "draw_pass_1 needs a mesh"),
            "vertex_color_use_as_albedo = true\n": ("", "so the colours are ignored"),
            "initial_velocity_max = 60.0\n": ("initial_velocity_max = 60.0\nanim_speed_max = 1.0\n",
                                              "flipbook does not animate"),
            'draw_pass_1 = SubResource("quad")': ('draw_pass_1 = SubResource("quad")\nsub_emitter = NodePath("../Sparks")',
                                                  "sub_emitter must be another GPUParticles3D"),
        }
        for old, (new, message) in cases.items():
            with self.subTest(message=message):
                broken = scene.replace(textwrap.indent(old, " " * 12), textwrap.indent(new, " " * 12))
                self.assertNotEqual(broken, scene)
                self.assertIn(message, self.run_asset(asset, {"fx.tscn": broken}, "res://fx.tscn", code=1))
        far = scene.replace("initial_velocity_max = 60.0", "initial_velocity_max = 600.0")
        log = self.run_asset(asset, {"fx.tscn": far}, "res://fx.tscn")
        self.assertIn("still the default; they vanish", log)
        self.run_asset(asset, {"fx.tscn": far}, "res://fx.tscn", "--strict", code=1)
        trail = scene.replace('draw_pass_1 = SubResource("quad")', 'draw_pass_1 = SubResource("quad")\ntrail_enabled = true')
        compat = 'config_version=5\n[rendering]\nrenderer/rendering_method="gl_compatibility"\n'
        log = self.run_asset(asset, {"fx.tscn": trail, "project.godot": compat}, "res://fx.tscn", code=1)
        self.assertIn("Use Particle Trails off", log)
        self.assertIn("Compatibility renderer does not draw", log)

    def test_particle_patterns_burst_pool_intensity_and_conversion(self):
        skill = "skills/godot/godot-particles/SKILL.md"
        utils = "extends Node\n\n" + "\n".join(snippet(skill, heading) for heading in (
            "### 3. Change intensity", "### 4. A 3D emitter from code", "### 5. Swap a GPU emitter"))
        files = {
            "burst.gd": snippet(skill, "### 1. A one-shot burst"),
            "fx_pool.gd": snippet(skill, "### 2. A small pool"),
            "utils.gd": utils,
        }
        body = """
            var burst := GPUParticles2D.new()
            burst.one_shot = true
            burst.explosiveness = 1.0
            burst.lifetime = 0.2
            burst.emitting = false
            burst.process_material = ParticleProcessMaterial.new()
            burst.set_script(load("res://burst.gd"))
            root.add_child(burst)
            if not burst.emitting:
                push_error("burst did not start in _ready()")
            for i in 120:
                await process_frame
                if not is_instance_valid(burst):
                    break
            if is_instance_valid(burst):
                push_error("one-shot burst did not free itself on finished")

            var template := GPUParticles2D.new()
            template.one_shot = true
            template.process_material = ParticleProcessMaterial.new()
            var effect := PackedScene.new()
            effect.pack(template)
            template.free()
            var pool = load("res://fx_pool.gd").new()
            pool.effect = effect
            pool.size = 2
            root.add_child(pool)
            if pool.get_child_count() != 2 or pool.get_child(0).emitting:
                push_error("pool did not prepare idle copies")
            pool.play(Vector2(10, 20))
            pool.play(Vector2(30, 40))
            pool.play(Vector2(50, 60))
            var first: GPUParticles2D = pool.get_child(0)
            if first.global_position != Vector2(50, 60) or not first.emitting:
                push_error("pool did not reuse its first copy: %s" % first.global_position)

            var utils = load("res://utils.gd").new()
            var rain := GPUParticles2D.new()
            rain.name = "Rain"
            rain.amount = 200
            utils.add_child(rain)
            root.add_child(utils)
            utils.set_rain(1.5)
            utils.set_rain(0.25)
            if rain.amount_ratio != 0.25 or rain.amount != 200:
                push_error("set_rain changed %s / %s" % [rain.amount_ratio, rain.amount])
            var dust: GPUParticles3D = utils.make_dust()
            var draw := dust.draw_pass_1.surface_get_material(0) as StandardMaterial3D
            if draw == null or not draw.vertex_color_use_as_albedo or draw.billboard_mode != BaseMaterial3D.BILLBOARD_PARTICLES:
                push_error("make_dust draw material is not set up for particle colour")
            dust.free()
            var gpu := GPUParticles2D.new()
            gpu.name = "Sparks"
            gpu.position = Vector2(30, 40)
            gpu.amount = 40
            var process := ParticleProcessMaterial.new()
            process.initial_velocity_max = 120.0
            gpu.process_material = process
            utils.add_child(gpu)
            var cpu: CPUParticles2D = utils.to_cpu(gpu)
            await process_frame
            if cpu.position != Vector2(30, 40) or cpu.name != "Sparks" or cpu.amount != 40:
                push_error("to_cpu lost %s %s %s" % [cpu.position, cpu.name, cpu.amount])
            if cpu.get_param_max(CPUParticles2D.PARAM_INITIAL_LINEAR_VELOCITY) != 120.0 or is_instance_valid(gpu):
                push_error("to_cpu did not copy the velocity or free the GPU emitter")
        """
        self.run_godot(files, body, timeout=40)

    def run_translation_check(self, files, *args):
        """Import a throwaway project (CSV files need their .translation outputs), then check it."""
        check = ROOT / "skills/godot/godot-localization/assets/check_translations.gd"
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for name, content in files.items():
                path = project / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(textwrap.dedent(content), encoding="utf-8")
            imported = subprocess.run([ENGINE, "--headless", "--path", directory, "--import"],
                                      capture_output=True, timeout=60, encoding="utf-8", errors="replace")
            command = [ENGINE, "--headless", "--path", directory, "--script", str(check)]
            if args:
                command.extend(["--", *args])
            result = subprocess.run(command, capture_output=True, timeout=30, encoding="utf-8", errors="replace")
        log = imported.stdout + imported.stderr + result.stdout + result.stderr
        self.assertNotIn("SCRIPT ERROR:", log)
        return result.returncode, log

    def test_translation_checker_reads_csv_and_po_and_finds_missing_keys(self):
        files = {
            "project.godot": """\
                config_version=5
                [internationalization]
                locale/translations=PackedStringArray("res://i18n/text.en.translation", "res://i18n/text.es.translation", "res://i18n/fr.po")
            """,
            "i18n/text.csv": """\
                keys,?plural,?context,en,es,_notes
                GREET,,,"Hello, {name}!","¡Hola, {name}!",shown on the title screen
                COIN,COINS,,{n} coin,{n} moneda,
                ,,,{n} coins,{n} monedas,
                CLOSE,,Door,Close,Cerrar,
                MENU_PLAY,,,Play,Jugar,
            """,
            "i18n/fr.po": """\
                msgid ""
                msgstr ""
                "Language: fr\\n"
                "Plural-Forms: nplurals=2; plural=(n > 1);\\n"

                msgid "GREET"
                msgstr "Bonjour, {name} !"

                msgid "COIN"
                msgid_plural "COINS"
                msgstr[0] "{n} pièce"
                msgstr[1] "{n} pièces"

                msgctxt "Door"
                msgid "CLOSE"
                msgstr "Fermer"

                msgid "MENU_PLAY"
                msgstr "Jouer"
            """,
            "main.gd": """\
                extends Node

                func _ready() -> void:
                    print(tr("GREET").format({"name": "Ana"}))
                    print(tr_n("COIN", "COINS", get_child_count()).format({"n": 2}))
                    print(tr("CLOSE", "Door"))
            """,
            "ui/menu.tscn": """\
                [gd_scene format=3]
                [node name="Menu" type="Control"]
                [node name="Play" type="Button" parent="."]
                text = "MENU_PLAY"
            """,
        }
        code, log = self.run_translation_check(files)
        self.assertEqual(code, 0, log)
        self.assertIn("translation problems: 0, warnings: 0 (locales: en, es, fr, messages: 4, keys used: 4)", log)

        broken = dict(files)
        broken["i18n/text.csv"] = files["i18n/text.csv"].replace('"¡Hola, {name}!"', '"¡Hola, {nombre}!"').replace(
            "MENU_PLAY,,,Play,Jugar,", "MENU_PLAY,,,Play,,")
        broken["main.gd"] = files["main.gd"] + '    print(atr("MISSING_KEY"))\n'
        broken["ui/menu.tscn"] = files["ui/menu.tscn"] + 'tooltip_text = "MENU_PLAY_HINT"\n'
        code, log = self.run_translation_check(broken)
        self.assertEqual(code, 1, log)
        self.assertIn('GREET: the es text uses ["{nombre}"] but the source uses ["{name}"]', log)
        self.assertIn("MENU_PLAY has no es translation", log)
        self.assertIn('res://main.gd:7: tr("MISSING_KEY") has no translation', log)
        self.assertIn('res://ui/menu.tscn:5: the text "MENU_PLAY_HINT" has no translation', log)

        extra = dict(files, **{"extra.csv": "keys,en,es\nEXTRA_KEY,Extra,Extra\n",
                               "semicolon.csv": "keys;en;es\nSAVE_GAME;Save;Guardar\n"})
        code, log = self.run_translation_check(extra)
        self.assertIn("res://extra.csv is imported but none of its translations are registered", log)
        self.assertIn("res://semicolon.csv produced no translations", log)
        self.assertEqual(code, 1, log)

    def test_localization_patterns_language_label_and_pseudolocalization(self):
        skill = "skills/godot/godot-localization/SKILL.md"
        language = snippet(skill, "### 2. A language setting").replace('"user://settings.cfg"', '"res://settings.cfg"')
        files = {
            "language.gd": language,
            "coin_label.gd": snippet(skill, "### 3. Text built in code"),
            "debug_keys.gd": "extends Node\n\n" + snippet(skill, "### 4. Pseudolocalization"),
        }
        body = """
            for locale in ["en", "es"]:
                var catalog := Translation.new()
                catalog.locale = locale
                catalog.add_plural_message("COIN", ["{n} coin", "{n} coins"] if locale == "en" else ["{n} moneda", "{n} monedas"])
                TranslationServer.add_translation(catalog)
            TranslationServer.set_locale("en")
            var language = load("res://language.gd").new()
            root.add_child(language)
            if language.options() != ["en", "es"]:
                push_error("options() returned %s" % [language.options()])
            var label = load("res://coin_label.gd").new()
            root.add_child(label)
            label.set_coins(3)
            if label.text != "3 coins":
                push_error("label shows '%s'" % label.text)
            language.choose("es")
            await process_frame
            if label.text != "3 monedas":
                push_error("label did not follow the language: '%s'" % label.text)
            TranslationServer.set_locale("en")
            var again = load("res://language.gd").new()
            root.add_child(again)
            if TranslationServer.get_locale() != "es":
                push_error("saved language not restored: %s" % TranslationServer.get_locale())
            var keys = load("res://debug_keys.gd").new()
            root.add_child(keys)
            var press := InputEventKey.new()
            press.keycode = KEY_F9
            press.pressed = true
            keys._unhandled_input(press)
            if not TranslationServer.pseudolocalization_enabled or not label.tr("COIN").begins_with("["):
                push_error("F9 did not turn pseudolocalization on")
            keys._unhandled_input(press)
            if TranslationServer.pseudolocalization_enabled:
                push_error("F9 did not turn pseudolocalization off")
        """
        self.run_godot(files, body)

    def test_bus_check_ignores_its_own_comments_and_reports_actual_references(self):
        asset = "godot-audio/assets/check_audio_buses.gd"
        files = {
            "main.gd": """\
                extends Node
                # bus = "Nothing"
                var message = 'bus = "Example"'
                func _ready():
                    print(AudioServer.get_bus_index(&"Master")) # bus = "Missing"
            """,
            "levels/ignored/.gdignore": "",
            "levels/ignored/test.gd": 'bus = "Missing"',
        }
        self.assertIn("unknown bus references: 0", self.run_asset(asset, files))
        files.update({"level.tscn": 'bus = &"FX#2"', "other.gd": "var bad = AudioServer.get_bus_index('Music')"})
        log = self.run_asset(asset, files, code=1)
        self.assertIn("unknown bus references: 2", log)
        self.assertIn('level.tscn:1: unknown audio bus "FX#2"', log)
        self.assertIn('other.gd:1: unknown audio bus "Music"', log)

    def test_animation_checker_rejects_missing_scene_and_disconnected_graph(self):
        asset = "godot-animation/assets/test_animation_states.gd"
        self.assertIn("Cannot instantiate", self.run_asset(asset, {}, code=1))
        files = {
            "player.tscn": """\
                [gd_scene load_steps=2 format=3]
                [ext_resource type="Script" path="res://player.gd" id="1"]
                [node name="Player" type="Node"]
                script = ExtResource("1")
            """,
            "player.gd": """\
                extends Node
                func _ready():
                    var anim := AnimationPlayer.new()
                    anim.name = "AnimationPlayer"
                    var library := AnimationLibrary.new()
                    for clip in ["idle", "run", "attack"]:
                        library.add_animation(clip, Animation.new())
                    anim.add_animation_library("", library)
                    add_child(anim)
                    var graph := AnimationNodeStateMachine.new()
                    for state in ["idle", "run"]:
                        var node := AnimationNodeAnimation.new()
                        node.animation = state
                        graph.add_node(state, node)
                    graph.add_transition("idle", "run", AnimationNodeStateMachineTransition.new())
                    var tree := AnimationTree.new()
                    tree.name = "AnimationTree"
                    tree.anim_player = ^"../AnimationPlayer"
                    tree.tree_root = graph
                    add_child(tree)
                    tree.active = true
            """,
        }
        self.assertIn("animation checks failed: 0", self.run_asset(asset, files))
        files["player.gd"] = files["player.gd"].replace("graph.add_transition", "# graph.add_transition")
        log = self.run_asset(asset, files, code=1)
        self.assertIn("FAIL enabled path from 'idle' to 'run'", log)
        self.assertIn("state machine reaches 'run'", log)  # travel() teleported

    def test_controller_checker_plays_both_published_controllers(self):
        scene = """\
            [gd_scene load_steps=3 format=3]
            [ext_resource type="Script" path="res://player.gd" id="1"]
            [sub_resource type="RectangleShape2D" id="Body"]
            size = Vector2(16, 16)
            [node name="Player" type="CharacterBody2D"]
            script = ExtResource("1")
            [node name="Shape" type="CollisionShape2D" parent="."]
            shape = SubResource("Body")
        """
        for heading in ("### 1. Platformer", "### 2. Top-down"):
            with self.subTest(heading=heading):
                code = snippet("skills/godot/godot-2d-movement/SKILL.md", heading)
                log = self.run_asset("godot-2d-movement/assets/test_character_controller.gd",
                                     {"player.gd": code, "player.tscn": scene})
                self.assertIn("controller checks failed: 0", log)

    def test_3d_scene_checker_detects_a_missing_camera(self):
        scene = """\
            [gd_scene format=3]
            [node name="Stage" type="Node3D"]
            [node name="KeyLight" type="DirectionalLight3D" parent="."]
            [node name="Camera" type="Camera3D" parent="."]
        """
        asset = "godot-3d-essentials/assets/check_3d_scene.gd"
        log = self.run_asset(asset, {"stage.tscn": scene}, "res://stage.tscn")
        self.assertIn("3D scene problems: 0", log)
        log = self.run_asset(asset, {"stage.tscn": scene.replace("Camera3D", "Node3D")},
                             "res://stage.tscn", code=1)
        self.assertIn("no current Camera3D", log)

    def test_compile_check_accepts_abstract_classes_and_reports_broken_scripts(self):
        shape = "@abstract\nclass_name Shape\nextends RefCounted\n\n@abstract func area() -> float\n"
        square = "class_name Square\nextends Shape\n\nfunc area() -> float:\n    return 1.0\n"
        code, output = self.run_compile_check({"shape.gd": shape, "square.gd": square})
        self.assertEqual(code, 0, output)
        self.assertIn("scripts checked: 2, broken: 0", output)
        code, output = self.run_compile_check({
            "shape.gd": shape,
            "square.gd": square,
            "missing_impl.gd": "class_name Missing\nextends Shape\n",
            "type_error.gd": 'extends Node\n\nfunc f() -> void:\n    var x: int = "no"\n',
        })
        self.assertEqual(code, 1, output)
        self.assertIn("scripts checked: 4, broken: 2", output)
        self.assertIn("BROKEN res://missing_impl.gd", output)
        self.assertIn("BROKEN res://type_error.gd", output)
        self.assertNotIn("BROKEN res://shape.gd", output)

    def test_root_and_named_child_animation_parameters(self):
        source = snippet("skills/godot/godot-animation/SKILL.md", "### 3. Blend space")
        self.run_godot({"example.gd": "extends Node\nvar tree: AnimationTree\n" + source}, """
            var example = load("res://example.gd").new()
            root.add_child(example)
            var tree = AnimationTree.new()
            example.tree = tree
            example.add_child(tree)
            tree.tree_root = AnimationNodeBlendSpace2D.new()
            example.update_locomotion(Vector2(0.25, -0.5))
            assert(tree.get("parameters/blend_position") == Vector2(0.25, -0.5))
            var nested = AnimationNodeBlendTree.new()
            nested.add_node("Move", AnimationNodeBlendSpace2D.new())
            tree.tree_root = nested
            tree.set("parameters/Move/blend_position", Vector2(-0.75, 0.5))
            assert(tree.get("parameters/Move/blend_position") == Vector2(-0.75, 0.5))
            example.free()
        """)

    def test_spawn_preserves_world_position_and_ready_initial_state(self):
        source = snippet("skills/godot/godot-nodes-scenes/SKILL.md", "### 1. Instance a scene")
        self.run_godot({
            "spawner.gd": source,
            "bullet.gd": textwrap.dedent("""\
                extends Node2D
                var direction: Vector2
                var ready_position: Vector2
                var ready_direction: Vector2
                func _ready():
                    ready_position = global_position
                    ready_direction = direction
            """),
            "bullet.tscn": '[gd_scene load_steps=2 format=3]\n'
                           '[ext_resource type="Script" path="res://bullet.gd" id="1"]\n'
                           '[node name="Bullet" type="Node2D"]\nscript = ExtResource("1")\n',
        }, """
            for transform in [Transform2D.IDENTITY,
                    Transform2D(0.0, Vector2.ONE, 0.0, Vector2(100, -30)),
                    Transform2D(0.7, Vector2(2, 0.5), 0.0, Vector2(100, -30))]:
                var spawner = load("res://spawner.gd").new()
                root.add_child(spawner)
                spawner.transform = transform
                var target = Vector2(10, 20)
                spawner.shoot(target, Vector2.LEFT)
                var bullet = spawner.get_child(0)
                assert(bullet.global_position.is_equal_approx(target))
                assert(bullet.ready_position.is_equal_approx(target))
                assert(bullet.ready_direction == Vector2.LEFT)
                spawner.free()
        """)

    def test_hit_stop_restores_prior_speed_on_expiry_and_scene_exit(self):
        source = snippet("skills/disciplines/game-feel/SKILL.md", "### 2. Hit-stop")
        self.run_godot({"impact.gd": source}, """
            var impact = load("res://impact.gd").new()
            root.add_child(impact)
            Engine.time_scale = 0.5
            impact.hit_stop(0.1, 0.05)
            var deadline = impact._until
            impact.hit_stop(0.01, 0.2)
            assert(impact._until >= deadline)
            assert(is_equal_approx(Engine.time_scale, 0.05))
            impact.hit_stop(0.15, 0.0)
            assert(Engine.time_scale == 0.0)
            await create_timer(0.23, true, false, true).timeout
            assert(is_equal_approx(Engine.time_scale, 0.5))
            impact.hit_stop(2.0)
            root.remove_child(impact)
            assert(is_equal_approx(Engine.time_scale, 0.5))
            Engine.time_scale = 0.0
            root.add_child(impact)
            impact.hit_stop()
            assert(Engine.time_scale == 0.0)
            impact.free()
            assert(Engine.time_scale == 0.0)
            Engine.time_scale = 1.0
        """)

    def test_shake_decays_at_zero_time_scale_and_pop_keeps_original_size(self):
        path = "skills/disciplines/game-feel/SKILL.md"
        self.run_godot({
            "shake.gd": snippet(path, "### 1. Screen shake"),
            "pop.gd": snippet(path, "### 3. Squash"),
        }, """
            var camera = load("res://shake.gd").new()
            var base = Vector2(40, -20)
            camera.offset = base
            camera.rotation = 0.25
            camera.decay = 8.0
            root.add_child(camera)
            Engine.time_scale = 0.0
            camera.add_trauma(0.7)
            camera.add_trauma(0.9)
            assert(camera.trauma == 1.0)
            camera.strength = 0.0
            camera._process(0.0)
            assert(camera.offset == base)
            camera.strength = 1.0
            await create_timer(0.23, true, false, true).timeout
            assert(camera.trauma == 0.0)
            assert(camera.offset == base and is_equal_approx(camera.rotation, 0.25))
            camera.free()
            Engine.time_scale = 1.0
            var visual = load("res://pop.gd").new()
            var size = Vector2(0.55, 1.3)
            visual.scale = size
            root.add_child(visual)
            visual.pop()
            visual.pop()
            await visual._pop.finished
            assert(visual.scale.is_equal_approx(size))
            visual.pop()
            root.remove_child(visual)
            assert(visual.scale.is_equal_approx(size))
            visual.free()
        """)

    def test_safe_area_rounds_inwards_and_ignores_transient_empty_layouts(self):
        source = snippet("skills/disciplines/game-ui-ux/SKILL.md", "### 3. Safe-area")
        self.run_godot({"hud.gd": source}, """
            var hud = load("res://hud.gd").new()
            var margin = MarginContainer.new()
            margin.name = "Margin"
            hud.add_child(margin)
            root.add_child(hud)
            var win = Rect2(10, 20, 800, 1600)
            var size = Vector2(400, 800)
            hud._fit(Rect2(21, 85, 770, 1500), win, size)
            for invalid in [Rect2(), Rect2(-100, -100, 10, 10)]:
                hud._fit(invalid, win, size)
                hud._fit(win, invalid, size)
            var names = ["margin_left", "margin_top", "margin_right", "margin_bottom"]
            for i in range(4):
                assert(margin.get_theme_constant(names[i]) == [6, 33, 10, 18][i])
            hud._fit(Rect2(0, 0, 900, 1700), win, size)
            for key in names:
                assert(margin.get_theme_constant(key) == 0)
            hud.free()
        """)

    def test_modal_restores_focus_and_handles_a_removed_menu_item(self):
        source = snippet("skills/disciplines/game-ui-ux/references/layout-and-flow.md", "## 3. Focus")
        self.run_godot({"ui.gd": source}, """
            var ui = load("res://ui.gd").new()
            var menu = Control.new()
            var modal = Control.new()
            menu.name = "Menu"
            modal.name = "Modal"
            ui.add_child(menu)
            ui.add_child(modal)
            modal.hide()
            var play = Button.new()
            var more = Button.new()
            var ok = Button.new()
            play.name = "Play"
            ok.name = "OK"
            menu.add_child(play)
            menu.add_child(more)
            modal.add_child(ok)
            root.add_child(ui)
            more.grab_focus()
            assert(root.gui_get_focus_owner() == more)
            ui.open_modal()
            ui.open_modal()
            assert(root.gui_get_focus_owner() == ok)
            assert(play.get_focus_mode_with_override() == Control.FOCUS_NONE)
            assert(play.get_mouse_filter_with_override() == Control.MOUSE_FILTER_IGNORE)
            ui.close_modal()
            assert(root.gui_get_focus_owner() == more)
            ui.open_modal()
            more.free()
            ui.close_modal()
            assert(root.gui_get_focus_owner() == play)
            ui.free()
        """)

    def test_hud_initial_sync_signal_updates_and_empty_health_range(self):
        source = snippet("skills/disciplines/game-ui-ux/SKILL.md", "### 5. Event-driven HUD")
        self.run_godot({
            "hud.gd": "extends Node\nvar player\n" + source,
            "player.gd": "extends Node\nsignal health_changed(current, max_health)\n"
                         "var hp = 100\nvar max_hp = 100\n",
        }, """
            var player = load("res://player.gd").new()
            root.add_child(player)
            var hud = load("res://hud.gd").new()
            var bar = ProgressBar.new()
            bar.name = "HealthBar"
            hud.add_child(bar)
            hud.player = player
            root.add_child(hud)
            assert(is_equal_approx(bar.value, 100.0))
            for sample in [[50, 100, 0.5], [0, 100, 0.0], [100, 100, 1.0],
                    [5, 0, 0.0], [5, -10, 0.0], [200, 100, 1.0], [-5, 100, 0.0]]:
                player.health_changed.emit(sample[0], sample[1])
                assert(is_equal_approx(bar.ratio, sample[2]))
            hud.free()
            player.free()
        """)

    def test_level_reachability_tracks_keys_on_one_directed_path(self):
        source = snippet("skills/disciplines/level-design/SKILL.md", "### 3. Gating")
        self.run_godot({"level.gd": "extends Node\n" + source}, """
            var level = load("res://level.gd").new()
            assert(not level.goal_reachable(level.ROOMS, "entry", "boss"))
            var rooms = {
                "entry": {"exits": [{"to": "key"}, {"to": "goal", "needs": "red"}]},
                "key": {"grants": "red", "exits": []},
                "goal": {"exits": []},
            }
            assert(not level.goal_reachable(rooms, "entry", "goal"))
            rooms["key"]["exits"] = [{"to": "entry"}]
            assert(level.goal_reachable(rooms, "entry", "goal"))
            rooms["goal"] = {"exits": [{"to": "end", "needs": "blue"}]}
            assert(not level.goal_reachable(rooms, "entry", "end"))
            rooms["goal"]["grants"] = "blue"
            assert(level.goal_reachable(rooms, "entry", "end"))
            assert(level.goal_reachable(rooms, "entry", "entry"))
            assert(not level.goal_reachable(rooms, "entry", "missing"))
            level.free()
        """)

    def test_deadzone_zero_and_radial_response(self):
        source = snippet("skills/disciplines/input-systems/SKILL.md", "### 2. Analog deadzone")
        self.run_godot({"input.gd": "extends Node\n" + source}, """
            var input = load("res://input.gd").new()
            assert(input.apply_deadzone(Vector2.ZERO, 0.0) == Vector2.ZERO)
            assert(input.apply_deadzone(Vector2(0.2, 0), 0.2).is_zero_approx())
            assert(input.apply_deadzone(Vector2(0.1, 0), 0.2) == Vector2.ZERO)
            assert(input.apply_deadzone(Vector2(0.6, 0), 0.2).is_equal_approx(Vector2(0.5, 0)))
            assert(input.apply_deadzone(Vector2(0.6, 0), 0.2, 2.0).is_equal_approx(Vector2(0.25, 0)))
            var diagonal = input.apply_deadzone(Vector2.ONE)
            assert(diagonal.is_equal_approx(Vector2.ONE.normalized()))
            input.free()
        """)

    def test_deadzone_invalid_settings_report_errors_and_stop_movement(self):
        source = snippet("skills/disciplines/input-systems/SKILL.md", "### 2. Analog deadzone")
        # The harness still rejects ERROR output after every result and the completion marker.
        with self.assertRaisesRegex(GodotDiagnosticError, "apply_deadzone requires"):
            self.run_godot({"input.gd": "extends Node\n" + source}, """
                var input = load("res://input.gd").new()
                for settings in [[1.0, 1.0], [-0.1, 1.0], [1.1, 1.0], [0.2, 0.0], [0.2, -1.0]]:
                    var value = input.apply_deadzone(Vector2.RIGHT, settings[0], settings[1])
                    assert(value.is_finite() and value == Vector2.ZERO)
                input.free()
            """)

    def test_audio_preroll_first_beat_and_strict_next_boundary(self):
        source = snippet("skills/disciplines/audio-design/SKILL.md", "### 4. Beat-synced events")
        self.run_godot({
            "audio.gd": "extends Node\n" + source,
            # Override the clock, not the published quantization functions.
            "clock.gd": 'extends "res://audio.gd"\nvar time = 0.0\n'
                        'func song_time() -> float:\n    return time\n',
        }, """
            var audio = load("res://clock.gd").new()
            for sample in [[-0.1, 0.1, -1], [-0.6, 0.6, -2], [0.0, 0.5, 0],
                    [0.1, 0.4, 0], [0.5, 0.5, 1], [0.75, 0.25, 1]]:
                audio.time = sample[0]
                assert(is_equal_approx(audio.time_until_next_beat(), sample[1]))
                assert(audio.current_beat() == sample[2])
            audio.free()
        """)

    def test_pause_menu_runs_while_paused_and_timers_follow_their_mode(self):
        source = snippet("skills/godot/godot-nodes-scenes/SKILL.md", "### 5. Pause the game")
        self.run_godot({
            "pause_menu.gd": source,
            "counter.gd": "extends Node\nvar frames = 0\nfunc _process(_delta):\n    frames += 1\n",
        }, """
            var counter = load("res://counter.gd").new()
            root.add_child(counter)
            var menu = load("res://pause_menu.gd").new()
            root.add_child(menu)
            var node_timer = Timer.new()
            node_timer.one_shot = true
            root.add_child(node_timer)
            await process_frame
            menu.toggle_pause()
            assert(paused and menu.visible and menu.can_process() and not counter.can_process())
            var fired = {"default": false, "pausable": false, "node": false}
            create_timer(0.1).timeout.connect(func(): fired["default"] = true)
            create_timer(0.1, false).timeout.connect(func(): fired["pausable"] = true)
            node_timer.timeout.connect(func(): fired["node"] = true)
            node_timer.start(0.1)
            var frozen = counter.frames
            await create_timer(0.3).timeout
            assert(counter.frames == frozen)
            assert(fired["default"] and not fired["pausable"] and not fired["node"])
            var press = InputEventAction.new()
            press.action = &"ui_cancel"
            press.pressed = true
            Input.parse_input_event(press)
            await process_frame
            await process_frame
            assert(not paused and not menu.visible)
            await create_timer(0.3).timeout
            assert(fired["pausable"] and fired["node"])
            menu.free()
            counter.free()
            node_timer.free()
        """)

    def test_scene_changer_fades_loads_in_background_and_unpauses(self):
        source = snippet("skills/godot/godot-nodes-scenes/references/tree-and-instancing.md",
                         "## Scene changer with")
        self.run_godot({
            "scene_changer.gd": source,
            "level_b.tscn": '[gd_scene format=3]\n\n[node name="LevelB" type="Node2D"]\n',
        }, """
            var changer = load("res://scene_changer.gd").new()
            root.add_child(changer)
            var ratios = []
            changer.progress_changed.connect(func(ratio): ratios.append(ratio))
            paused = true
            await changer.change_to("res://level_b.tscn")
            assert(current_scene != null and current_scene.name == "LevelB")
            assert(not paused)
            assert(not ratios.is_empty() and is_equal_approx(ratios[-1], 1.0))
            assert(is_equal_approx(changer._fade.modulate.a, 0.0))
            assert(changer._fade.mouse_filter == Control.MOUSE_FILTER_IGNORE)
            changer.free()
        """)

    def test_moving_platform_carries_a_body_and_brains_share_one_interface(self):
        recipes = "skills/godot/godot-2d-movement/references/controller-recipes.md"
        brains = "## Input from a swappable brain"
        self.run_godot({
            "platform.gd": snippet(recipes, "## Moving platforms"),
            "brain.gd": snippet(recipes, brains, index=0),
            "player_brain.gd": snippet(recipes, brains, index=1),
            "chase_brain.gd": snippet(recipes, brains, index=2),
            "rider.gd": "extends CharacterBody2D\nfunc _physics_process(delta):\n"
                        "    velocity += get_gravity() * delta\n    move_and_slide()\n",
        }, """
            for action in ["move_left", "move_right", "jump"]:
                InputMap.add_action(action)
            var shapes = []
            for size in [Vector2(200, 16), Vector2(16, 16)]:
                var shape = CollisionShape2D.new()
                shape.shape = RectangleShape2D.new()
                shape.shape.size = size
                shapes.append(shape)
            var platform = load("res://platform.gd").new()
            platform.add_child(shapes[0])
            var rider = load("res://rider.gd").new()
            rider.add_child(shapes[1])
            rider.position = Vector2(0, -20)
            root.add_child(platform)
            root.add_child(rider)
            for i in 60:
                await physics_frame
            var platform_x = platform.position.x
            var rider_x = rider.position.x
            for i in 45:
                await physics_frame
            var moved = platform.position.x - platform_x
            assert(moved > 20.0)
            assert(absf((rider.position.x - rider_x) - moved) < 3.0)
            var target = Node2D.new()
            target.position = Vector2(-500, 0)
            root.add_child(target)
            var chase = load("res://chase_brain.gd").new()
            chase.target = target
            rider.add_child(chase)
            assert(chase.move_axis() == -1.0)
            var player = load("res://player_brain.gd").new()
            rider.add_child(player)
            assert(player.move_axis() == 0.0 and not player.wants_jump())
        """, import_first=True)

    def test_health_component_signals_and_bar_reads_the_first_value(self):
        skill = "skills/godot/godot-signals-groups/SKILL.md"
        heading = "### 5. A value that announces"
        self.run_godot({
            "health.gd": snippet(skill, heading, index=0),
            "health_bar.gd": snippet(skill, heading, index=1),
        }, """
            var parent = Node.new()
            var health = load("res://health.gd").new()
            health.maximum = 4
            var bar = load("res://health_bar.gd").new()
            bar.health = health
            parent.add_child(health)
            parent.add_child(bar)
            var seen = {"changed": 0, "depleted": 0, "value_changed": 0}
            health.changed.connect(func(_current, _maximum): seen["changed"] += 1)
            health.depleted.connect(func(): seen["depleted"] += 1)
            bar.value_changed.connect(func(_value): seen["value_changed"] += 1)
            root.add_child(parent)
            assert(bar.max_value == 4.0 and bar.value == 4.0)
            health.current -= 1
            assert(bar.value == 3.0)
            health.current = 3
            health.current = -10
            assert(health.current == 0 and bar.value == 0.0)
            assert(seen["changed"] == 3 and seen["depleted"] == 1 and seen["value_changed"] == 0)
            parent.free()
        """, import_first=True)

    def test_shared_stats_keep_health_on_each_node_and_sound_variants(self):
        resources = "skills/godot/godot-resources/SKILL.md"
        heading = "### 3. Settings in the resource"
        audio = snippet("skills/godot/godot-audio/SKILL.md", "### 5. Variants without repeats")
        self.run_godot({
            "enemy_stats.gd": snippet(resources, heading, index=0),
            "enemy.gd": snippet(resources, heading, index=1),
            "variants.gd": "extends Node\n" + audio,
        }, """
            var stats = load("res://enemy_stats.gd").new()
            stats.max_health = 3
            var a = load("res://enemy.gd").new()
            var b = load("res://enemy.gd").new()
            a.stats = stats
            b.stats = stats
            root.add_child(a)
            root.add_child(b)
            a.take_damage(2)
            assert(a.health == 1 and b.health == 3 and stats.max_health == 3)
            a.take_damage(5)
            assert(a.health == 0)
            var variants = load("res://variants.gd").new()
            var streams: Array[AudioStream] = [AudioStreamWAV.new(), AudioStreamWAV.new(), AudioStreamWAV.new()]
            var randomizer = variants.make_variants(streams)
            assert(randomizer.streams_count == 3)
            assert(randomizer.playback_mode == AudioStreamRandomizer.PLAYBACK_RANDOM_NO_REPEATS)
            assert(is_equal_approx(randomizer.random_pitch, 1.1))
            assert(is_equal_approx(randomizer.random_volume_offset_db, 2.0))
            a.free()
            b.free()
            variants.free()
        """, import_first=True)

    def test_built_in_signal_catalog_claims(self):
        """Ordering and "never emitted" claims in godot-signals-groups' built-in-signals.md."""
        self.run_godot({
            "custom_resource.gd": "extends Resource\n@export var coins := 0\n",
        }, """
            var order = []
            var parent = Node.new()
            var child = Node.new()
            parent.add_child(child)
            parent.tree_entered.connect(func(): order.append("parent_entered"))
            child.tree_entered.connect(func(): order.append("child_entered"))
            child.ready.connect(func(): order.append("child_ready"))
            parent.ready.connect(func(): order.append("parent_ready"))
            root.add_child(parent)
            assert(order == ["parent_entered", "child_entered", "child_ready", "parent_ready"])
            var exits = []
            parent.tree_exiting.connect(func(): exits.append(parent.is_inside_tree()))
            parent.tree_exited.connect(func(): exits.append(parent.is_inside_tree()))
            parent.queue_free()
            await process_frame
            assert(exits == [true, false])
            var outer = Node2D.new()
            var inner = Node2D.new()
            outer.add_child(inner)
            root.add_child(outer)
            var count = {"visibility": 0, "custom": 0, "curve": 0, "sprite_finished": 0,
                    "sprite_looped": 0, "tween_finished": 0, "tween_loops": 0, "audio": 0,
                    "value": 0, "pressed": 0, "toggled": 0}
            inner.visibility_changed.connect(func(): count["visibility"] += 1)
            outer.visible = false
            assert(count["visibility"] == 1)
            var custom = load("res://custom_resource.gd").new()
            custom.changed.connect(func(): count["custom"] += 1)
            custom.coins = 5
            var curve = Curve.new()
            curve.changed.connect(func(): count["curve"] += 1)
            curve.add_point(Vector2(0.5, 0.5))
            assert(count["custom"] == 0 and count["curve"] > 0)
            var frames = SpriteFrames.new()
            var texture = ImageTexture.create_from_image(Image.create(2, 2, false, Image.FORMAT_RGBA8))
            frames.add_animation(&"once")
            for clip in [&"default", &"once"]:
                frames.add_frame(clip, texture)
                frames.add_frame(clip, texture)
                frames.set_animation_speed(clip, 20.0)
            frames.set_animation_loop(&"default", true)
            frames.set_animation_loop(&"once", false)
            var sprite = AnimatedSprite2D.new()
            sprite.sprite_frames = frames
            root.add_child(sprite)
            sprite.animation_finished.connect(func(): count["sprite_finished"] += 1)
            sprite.animation_looped.connect(func(): count["sprite_looped"] += 1)
            sprite.play(&"default")
            var tween = sprite.create_tween().set_loops()
            tween.tween_interval(0.05)
            tween.finished.connect(func(): count["tween_finished"] += 1)
            tween.loop_finished.connect(func(_loop): count["tween_loops"] += 1)
            await create_timer(0.4).timeout
            tween.kill()
            assert(count["sprite_finished"] == 0 and count["sprite_looped"] > 0)
            assert(count["tween_finished"] == 0 and count["tween_loops"] > 0)
            sprite.play(&"once")
            await create_timer(0.4).timeout
            assert(count["sprite_finished"] == 1)
            var player = AudioStreamPlayer.new()
            var wav = AudioStreamWAV.new()
            wav.format = AudioStreamWAV.FORMAT_16_BITS
            wav.mix_rate = 22050
            var data = PackedByteArray()
            data.resize(22050)
            wav.data = data
            player.stream = wav
            root.add_child(player)
            player.finished.connect(func(): count["audio"] += 1)
            player.play()
            await create_timer(0.05).timeout
            player.stop()
            await create_timer(0.6).timeout
            assert(count["audio"] == 0)
            var slider = HSlider.new()
            root.add_child(slider)
            slider.value_changed.connect(func(_value): count["value"] += 1)
            slider.value = 30
            slider.set_value_no_signal(40)
            var button = Button.new()
            button.toggle_mode = true
            root.add_child(button)
            button.pressed.connect(func(): count["pressed"] += 1)
            button.toggled.connect(func(_on): count["toggled"] += 1)
            button.button_pressed = true
            button.set_pressed_no_signal(false)
            assert(count["value"] == 1 and count["pressed"] == 0 and count["toggled"] == 1)
            var sub = SubViewport.new()
            assert(root.physics_object_picking and not sub.physics_object_picking)
            sub.free()
            for node in [outer, sprite, player, slider, button]:
                node.free()
        """)

    # godot-state-machines: the templates, the player family and the checker.
    FSM_SKILL = "skills/godot/godot-state-machines/SKILL.md"
    FSM_REF = "skills/godot/godot-state-machines/references/advanced-states.md"
    FSM_INPUT = (
        '[input]\n'
        'move_left={"deadzone": 0.2, "events": []}\n'
        'move_right={"deadzone": 0.2, "events": []}\n'
        'jump={"deadzone": 0.2, "events": []}\n'
        'dash={"deadzone": 0.2, "events": []}\n'
    )

    def fsm_templates(self):
        assets = ROOT / "skills/godot/godot-state-machines/assets"
        return {name: (assets / name).read_text(encoding="utf-8") for name in ("state.gd", "state_machine.gd")}

    def fsm_player_files(self):
        """The full player from SKILL.md Pattern 3 and the reference, as a project would hold it."""
        files = self.fsm_templates()
        files["player_state.gd"] = snippet(self.FSM_SKILL, "### 3. A typed family", index=0)
        files["states/jump.gd"] = snippet(self.FSM_SKILL, "### 3. A typed family", index=1)
        for index, name in enumerate(["player.gd", "states/idle.gd", "states/run.gd", "states/fall.gd", "states/dash.gd"]):
            files[name] = snippet(self.FSM_REF, "## The full player", index=index)
        states = "".join(
            f'[ext_resource type="Script" path="res://states/{name.lower()}.gd" id="{name}"]\n'
            for name in ("Idle", "Run", "Jump", "Fall", "Dash"))
        nodes = "".join(
            f'[node name="{name}" type="Node" parent="Player/StateMachine"]\n'
            f'unique_name_in_owner = true\nscript = ExtResource("{name}")\n'
            for name in ("Idle", "Run", "Jump", "Fall", "Dash"))
        files["tests/flat_floor.tscn"] = (
            '[gd_scene format=3]\n'
            '[ext_resource type="Script" path="res://player.gd" id="player"]\n'
            '[ext_resource type="Script" path="res://state_machine.gd" id="machine"]\n' + states +
            '[sub_resource type="RectangleShape2D" id="floor_shape"]\nsize = Vector2(400, 20)\n'
            '[sub_resource type="RectangleShape2D" id="body_shape"]\nsize = Vector2(16, 16)\n'
            '[node name="Level" type="Node2D"]\n'
            '[node name="Floor" type="StaticBody2D" parent="."]\n'
            '[node name="Shape" type="CollisionShape2D" parent="Floor"]\nshape = SubResource("floor_shape")\n'
            '[node name="Player" type="CharacterBody2D" parent="."]\nposition = Vector2(0, -19)\n'
            'script = ExtResource("player")\n'
            '[node name="Shape" type="CollisionShape2D" parent="Player"]\nshape = SubResource("body_shape")\n'
            '[node name="StateMachine" type="Node" parent="Player" node_paths=PackedStringArray("initial_state")]\n'
            'script = ExtResource("machine")\ninitial_state = NodePath("Fall")\ndrive_physics = false\n' + nodes)
        return files

    def test_state_machine_template_queues_locks_forces_and_forwards(self):
        files = self.fsm_templates()
        files["probe.gd"] = textwrap.dedent("""\
            extends State
            var events: Array = []
            var on_enter: State
            var on_tick: State
            var ticks := 0
            func enter(previous: State) -> void:
                events.append("enter %s<-%s" % [name, previous.name if previous else "-"])
                if on_enter:
                    var next := on_enter
                    on_enter = null
                    machine.transition_to(next)
                    events.append("after request in %s" % name)
            func exit(next: State) -> void:
                events.append("exit %s->%s" % [name, next.name if next else "-"])
            func physics_update(_delta: float) -> State:
                ticks += 1
                var next := on_tick
                on_tick = null
                return next
            func handle_input(event: InputEvent) -> State:
                return get_parent().get_node("C") if event.is_action_pressed("ui_accept") else null
        """)
        self.run_godot(files, """
            var events = []
            var actor = Node.new()
            var machine = load("res://state_machine.gd").new()
            actor.add_child(machine)
            var states = {}
            for state_name in ["A", "B", "C"]:
                var state = load("res://probe.gd").new()
                state.name = state_name
                state.events = events
                machine.add_child(state)
                states[state_name] = state
            machine.initial_state = states["A"]
            states["A"].on_enter = states["B"]
            var changes = []
            machine.state_changed.connect(func(from, to): changes.append([str(from.name) if from else "-", str(to.name)]))
            root.add_child(actor)
            assert(machine.current == null and machine.actor == actor)
            await process_frame
            assert(events == ["enter A<--", "after request in A", "exit A->B", "enter B<-A"])
            assert(changes == [["-", "A"], ["A", "B"]])
            assert(machine.current == states["B"] and machine.previous == states["A"])
            await physics_frame
            await physics_frame
            assert(states["B"].ticks >= 1 and states["A"].ticks == 0 and states["C"].ticks == 0)
            states["B"].on_tick = states["C"]
            await physics_frame
            assert(machine.current == states["C"] and machine.time_in_state < 0.02)
            machine.transition_to(states["C"])
            assert(events[-1] == "enter C<-B")
            machine.transition_to(states["C"], true)
            assert(events.slice(-2) == ["exit C->C", "enter C<-C"])
            machine.locked = true
            machine.transition_to(states["A"])
            assert(machine.current == states["C"])
            machine.transition_to(states["A"], true)
            assert(machine.current == states["A"])
            machine.locked = false
            var press = InputEventAction.new()
            press.action = &"ui_accept"
            press.pressed = true
            Input.parse_input_event(press)
            await process_frame
            await process_frame
            assert(machine.current == states["C"])
            machine.stop()
            assert(machine.current == null and events[-1] == "exit C->-")
            actor.free()
        """, import_first=True)

    def test_enum_state_machine_lands_jumps_falls_and_runs(self):
        source = snippet(self.FSM_SKILL, "### 1. A few states with enum and match")
        self.run_godot({"player.gd": source}, """
            for action in ["move_left", "move_right", "jump"]:
                InputMap.add_action(action)
            var floor_body = StaticBody2D.new()
            var floor_shape = CollisionShape2D.new()
            floor_shape.shape = RectangleShape2D.new()
            floor_shape.shape.size = Vector2(400, 20)
            floor_body.add_child(floor_shape)
            root.add_child(floor_body)
            var player = load("res://player.gd").new()
            var body_shape = CollisionShape2D.new()
            body_shape.shape = RectangleShape2D.new()
            body_shape.shape.size = Vector2(16, 16)
            player.add_child(body_shape)
            player.position = Vector2(0, -19)
            var states = []
            player.state_changed.connect(func(to): states.append(to))
            root.add_child(player)
            var S = load("res://player.gd").State
            for i in 10:
                await physics_frame
            assert(states == [S.IDLE])
            Input.action_press("jump")
            for i in 2:
                await physics_frame
            Input.action_release("jump")
            for i in 90:
                await physics_frame
            assert(states == [S.IDLE, S.JUMP, S.FALL, S.IDLE])
            Input.action_press("move_right")
            for i in 5:
                await physics_frame
            Input.action_release("move_right")
            assert(states[-1] == S.RUN and player.velocity.x > 0.0)
        """)

    def test_player_states_run_jump_dash_and_coyote_jump(self):
        files = self.fsm_player_files()
        body = """
            var level = load("res://tests/flat_floor.tscn").instantiate()
            root.add_child(level)
            var player = level.get_node("Player")
            var machine = level.get_node("Player/StateMachine")
            var path = []
            machine.state_changed.connect(func(_from, to): path.append(str(to.name)))
            for i in 10:
                await physics_frame
            assert(path == ["Fall", "Idle"])
            Input.action_press("move_right")
            for i in 10:
                await physics_frame
            assert(machine.current.name == "Run" and player.velocity.x > 0.0)
            Input.action_release("move_right")
            for i in 3:
                await physics_frame
            assert(machine.current.name == "Idle")
            path.clear()
            Input.action_press("jump")
            for i in 2:
                await physics_frame
            Input.action_release("jump")
            for i in 90:
                await physics_frame
            assert(path == ["Jump", "Fall", "Idle"])
            path.clear()
            Input.action_press("dash")
            for i in 2:
                await physics_frame
            Input.action_release("dash")
            assert(machine.current.name == "Dash" and absf(player.velocity.x) == player.dash_speed)
            for i in 30:
                await physics_frame
            assert(path[0] == "Dash" and machine.current.name == "Idle")
            player.position = Vector2(190, -19)
            player.reset_physics_interpolation()
            for i in 3:
                await physics_frame
            Input.action_press("move_right")
            var waited = 0
            while machine.current.name != "Fall" and waited < 60:
                await physics_frame
                waited += 1
            Input.action_release("move_right")
            assert(machine.current.name == "Fall")
            Input.action_press("jump")
            for i in 2:
                await physics_frame
            Input.action_release("jump")
            assert(machine.current.name == "Jump")
            level.free()
        """
        self.run_godot(files, body, import_first=True, timeout=40, project_settings=self.FSM_INPUT)

    def test_pattern_4_transition_test_passes_on_the_published_player(self):
        files = self.fsm_player_files()
        files["tests/test_player_states.gd"] = snippet(self.FSM_SKILL, "### 4. Headless test")
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text("config_version=5\n" + self.FSM_INPUT, encoding="utf-8")
            for name, content in files.items():
                (project / name).parent.mkdir(parents=True, exist_ok=True)
                (project / name).write_text(content, encoding="utf-8")
            subprocess.run([ENGINE, "--headless", "--path", directory, "--import"], capture_output=True, timeout=25)
            result = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://tests/test_player_states.gd"],
                                    capture_output=True, timeout=25, encoding="utf-8", errors="replace")
            log = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, log)
            self.assertNotRegex(log, r"(?m)^\s*(SCRIPT ERROR|ERROR):")
            # The same file, dropped into a godot-dev-cycle project, runs as one standalone check.
            shutil.copyfile(ROOT / "skills/godot/godot-dev-cycle/assets/test_runner.gd", project / "tests/test_runner.gd")
            result = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://tests/test_runner.gd"],
                                    capture_output=True, timeout=90, encoding="utf-8", errors="replace")
        log = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, log)
        self.assertIn("PASS test_player_states (standalone)", log)
        self.assertIn("Results: 1 passed, 0 failed", log)

    HEADLESS = "skills/godot/godot-gdscript-headless-testing/SKILL.md"

    def test_headless_testing_runners_exit_codes_and_results_line(self):
        """Patterns 1 and 2 print the line Pattern 3's CI step greps, and exit 1 once broken."""
        icon = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16"/></svg>\n'
        cases = [("### 1.", 'assert_eq(4, 2 + 2, "add")', 'assert_eq(5, 2 + 2, "add")', 2),
                 ("### 2.", "timer.one_shot = true", "timer.one_shot = false", 1)]
        for heading, good, bad, count in cases:
            source = snippet(self.HEADLESS, heading)
            self.assertIn(good, source)
            for broken in (False, True):
                with self.subTest(pattern=heading, broken=broken), tempfile.TemporaryDirectory() as directory:
                    project = Path(directory)
                    (project / "project.godot").write_text("config_version=5\n", encoding="utf-8")
                    (project / "icon.svg").write_text(icon, encoding="utf-8")
                    (project / "tests").mkdir()
                    (project / "tests/test_runner.gd").write_text(source.replace(good, bad) if broken else source,
                                                                  encoding="utf-8")
                    subprocess.run([ENGINE, "--headless", "--path", directory, "--import"], capture_output=True, timeout=60)
                    result = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://tests/test_runner.gd"],
                                            capture_output=True, timeout=30, encoding="utf-8", errors="replace")
                log = result.stdout + result.stderr
                if broken:
                    self.assertEqual(result.returncode, 1, log)
                    self.assertNotRegex(log, r"(?m)^Results: [1-9][0-9]* passed, 0 failed")
                else:
                    self.assertEqual(result.returncode, 0, log)
                    self.assertRegex(log, rf"(?m)^Results: {count} passed, 0 failed")
                    self.assertNotRegex(log, r"(?m)^\s*(SCRIPT ERROR:|ERROR:|Parse Error:)")

    def test_pushdown_pause_and_nested_grounded_machine(self):
        files = self.fsm_player_files()
        for index, name in enumerate(["stack_state_machine.gd", "playing.gd", "paused.gd"]):
            files[name] = snippet(self.FSM_REF, "## Pushdown interruptions", index=index)
        files["level.tscn"] = '[gd_scene format=3]\n[node name="Level" type="Node2D"]\n'
        files["grounded.gd"] = snippet(self.FSM_REF, "## A nested machine", index=0)
        files["grounded_idle.gd"] = snippet(self.FSM_REF, "## A nested machine", index=1)
        files["grounded_run.gd"] = (
            "extends PlayerState\n\nfunc physics_update(_delta: float) -> State:\n"
            "    player.velocity.x = player.move_axis() * player.speed\n"
            "    return idle if player.move_axis() == 0.0 else null\n")
        files["nested_fall.gd"] = files["states/fall.gd"].replace(
            "return idle if axis == 0.0 else run", "return %Grounded")
        self.assertNotEqual(files["nested_fall.gd"], files["states/fall.gd"])
        body = """
            var flow = load("res://stack_state_machine.gd").new()
            flow.process_mode = Node.PROCESS_MODE_ALWAYS
            var playing_state = load("res://playing.gd").new()
            playing_state.name = "Playing"
            playing_state.level_path = "res://level.tscn"
            var pause_state = load("res://paused.gd").new()
            pause_state.name = "Paused"
            for state in [playing_state, pause_state]:
                flow.add_child(state)
                state.owner = flow
                state.unique_name_in_owner = true
            flow.initial_state = playing_state
            root.add_child(flow)
            await process_frame
            await process_frame
            var level = current_scene
            assert(level != null and level.name == "Level")
            var escape = InputEventAction.new()
            escape.action = &"ui_cancel"
            escape.pressed = true
            Input.parse_input_event(escape)
            await process_frame
            await process_frame
            assert(flow.current == pause_state and paused)
            Input.parse_input_event(escape)
            await process_frame
            await process_frame
            assert(flow.current == playing_state and not paused and current_scene == level)
            flow.free()
            # Nested: Grounded runs Idle and Run in its own machine.
            var scene = load("res://tests/flat_floor.tscn").instantiate()
            var outer = scene.get_node("Player/StateMachine")
            for state_name in ["Idle", "Run"]:
                outer.get_node(state_name).free()
            var grounded = load("res://grounded.gd").new()
            grounded.name = "Grounded"
            outer.add_child(grounded)
            grounded.owner = scene
            grounded.unique_name_in_owner = true
            var sub = load("res://state_machine.gd").new()
            sub.name = "StateMachine"
            sub.autostart = false
            sub.drive_physics = false
            grounded.add_child(sub)
            sub.owner = scene
            for pair in [["Idle", "res://grounded_idle.gd"], ["Run", "res://grounded_run.gd"]]:
                var state = load(pair[1]).new()
                state.name = pair[0]
                sub.add_child(state)
                state.owner = scene
                state.unique_name_in_owner = true
            sub.initial_state = sub.get_node("Idle")
            outer.get_node("Fall").set_script(load("res://nested_fall.gd"))
            var player = scene.get_node("Player")
            root.add_child(scene)
            var outer_path = []
            var sub_path = []
            outer.state_changed.connect(func(_from, to): outer_path.append(str(to.name)))
            sub.state_changed.connect(func(_from, to): sub_path.append(str(to.name)))
            for i in 10:
                await physics_frame
            assert(outer.current == grounded and sub.current.name == "Idle")
            Input.action_press("move_right")
            for i in 5:
                await physics_frame
            Input.action_release("move_right")
            assert(sub.current.name == "Run" and player.velocity.x > 0.0)
            Input.action_press("jump")
            for i in 2:
                await physics_frame
            Input.action_release("jump")
            assert(outer.current.name == "Jump" and sub.current == null)
            for i in 90:
                await physics_frame
            assert(outer.current == grounded and sub.current.name == "Idle")
            assert(outer_path.slice(-3) == ["Jump", "Fall", "Grounded"])
            scene.free()
        """
        self.run_godot(files, body, import_first=True, timeout=40, project_settings=self.FSM_INPUT)

    def test_await_sequence_stops_when_the_state_is_left_and_debug_label(self):
        files = self.fsm_player_files()
        files["states/charge.gd"] = snippet(self.FSM_REF, "## Timed steps with await")
        files["state_label.gd"] = snippet(self.FSM_REF, "## A debug label")
        files["states/hold.gd"] = "extends State\n"  # leaves velocity alone, so a late lunge shows
        body = """
            var level = load("res://tests/flat_floor.tscn").instantiate()
            var machine = level.get_node("Player/StateMachine")
            var charge = load("res://states/charge.gd").new()
            charge.name = "Charge"
            var hold = load("res://states/hold.gd").new()
            hold.name = "Hold"
            for state in [charge, hold]:
                machine.add_child(state)
                state.owner = level
            var label = load("res://state_label.gd").new()
            label.machine = machine
            level.add_child(label)
            root.add_child(level)
            var player = level.get_node("Player")
            for i in 10:
                await physics_frame
            assert(label.text == "Idle")
            machine.transition_to(charge)
            await create_timer(0.05).timeout
            machine.transition_to(hold)
            await create_timer(0.3).timeout
            assert(player.velocity.x == 0.0 and label.text == "Hold")
            machine.transition_to(charge)
            await create_timer(0.3).timeout
            assert(machine.current == charge and player.velocity.x == player.dash_speed)
            level.free()
        """
        self.run_godot(files, body, import_first=True, timeout=40, project_settings=self.FSM_INPUT)

    def test_state_machine_checker_reports_setup_problems_and_paths(self):
        asset = "godot-state-machines/assets/check_state_machine.gd"
        files = self.fsm_player_files()
        log = self.run_asset(asset, files, "res://tests/flat_floor.tscn", project_settings=self.FSM_INPUT,
                             import_first=True)
        self.assertIn("Player/StateMachine: Fall -> Idle", log)
        self.assertIn("Results: 0 error(s), 0 warning(s)", log)
        files = self.fsm_templates()
        files["leaky.gd"] = "extends State\nvar ticks := 0\nfunc _physics_process(_delta: float) -> void:\n\tticks += 1\n"
        files["flip.gd"] = ("extends State\n@export var other: State\n"
                            "func physics_update(_delta: float) -> State:\n\treturn other\n")
        files["bad.tscn"] = """\
            [gd_scene format=3]
            [ext_resource type="Script" path="res://state_machine.gd" id="machine"]
            [ext_resource type="Script" path="res://leaky.gd" id="leaky"]
            [ext_resource type="Script" path="res://flip.gd" id="flip"]
            [node name="Bad" type="Node2D"]
            [node name="Machine" type="Node" parent="."]
            script = ExtResource("machine")
            [node name="Stray" type="Node" parent="Machine"]
            [node name="Leaky" type="Node" parent="Machine"]
            script = ExtResource("leaky")
            [node name="Flicker" type="Node" parent="." node_paths=PackedStringArray("initial_state")]
            script = ExtResource("machine")
            initial_state = NodePath("Ping")
            [node name="Ping" type="Node" parent="Flicker" node_paths=PackedStringArray("other")]
            script = ExtResource("flip")
            other = NodePath("../Pong")
            [node name="Pong" type="Node" parent="Flicker" node_paths=PackedStringArray("other")]
            script = ExtResource("flip")
            other = NodePath("../Ping")
        """
        log = self.run_asset(asset, files, "res://bad.tscn", code=1, import_first=True)
        self.assertIn("Machine: initial_state is empty", log)
        self.assertIn("Machine/Stray is not a state", log)
        self.assertIn("Machine/Leaky defines _physics_process()", log)
        self.assertIn("Machine: never entered a state", log)
        self.assertRegex(log, r"Flicker: \d+ transitions in 2\.0 s")  # Ping and Pong undo each other
        self.assertIn("usage:", self.run_asset(asset, {}, "--help"))

    def test_harness_requires_completion_marker(self):
        with self.assertRaisesRegex(AssertionError, "GODOT_EXAMPLES_COMPLETE"):
            self.run_godot({}, "quit(0)", complete=False)

    def test_harness_bounds_a_stalled_script(self):
        with self.assertRaisesRegex(AssertionError, "timed out"):
            self.run_godot({}, "while true:\n    pass", timeout=0.5)


@unittest.skipUnless(os.environ.get("GODOT_MONO_BIN"), "Set GODOT_MONO_BIN to the Godot 4.8 .NET editor")
class GodotDotnetExamplesTests(unittest.TestCase):
    def test_build_and_reenter_tree(self):
        """Use the editor's bundled NuGet feed, even with an empty local cache."""
        from xml.sax.saxutils import quoteattr

        editor = Path(os.environ["GODOT_MONO_BIN"]).resolve()
        feed = editor.parent / "GodotSharp/Tools/nupkgs"
        self.assertTrue((feed / "Godot.NET.Sdk.4.8.0.nupkg").is_file(), feed)
        skill = "skills/godot/godot-csharp/SKILL.md"
        files = {
            "Probe.csproj": """<Project Sdk="Godot.NET.Sdk/4.8.0">
              <PropertyGroup>
                <TargetFramework>net10.0</TargetFramework>
                <EnableDynamicLoading>true</EnableDynamicLoading>
              </PropertyGroup>
            </Project>""",
            "NuGet.Config": f"""<configuration><packageSources><clear/>
              <add key="editor" value={quoteattr(str(feed))}/>
            </packageSources></configuration>""",
            "project.godot": ('config_version=5\n[application]\nconfig/name="Probe"\n'
                              'run/main_scene="res://main.tscn"\n[dotnet]\nproject/assembly_name="Probe"\n'),
            "main.tscn": """[gd_scene load_steps=2 format=3]
                [ext_resource type="Script" path="res://Probe.cs" id="1"]
                [node name="Probe" type="Node"]
                script = ExtResource("1")
            """,
            "spark.tscn": '[gd_scene format=3]\n[node name="Spark" type="Node2D"]\n',
            "Player.cs": snippet(skill, "### 1.", "csharp"),
            "Health.cs": snippet(skill, "### 2.", "csharp"),
            "Spawner.cs": snippet(skill, "### 3.", "csharp"),
            "Probe.cs": """using Godot;

                public partial class Probe : Node
                {
                    public override void _Ready()
                    {
                        var hp = new Health();
                        AddChild(hp);
                        hp.TakeDamage(5);
                        RemoveChild(hp);
                        hp.TakeDamage(5);
                        AddChild(hp);
                        hp.TakeDamage(5);

                        var spawner = new Spawner { Position = new Vector2(32, 16) };
                        AddChild(spawner);
                        spawner.Spawn(new Vector2(72, 90));
                        GD.Print("SPARK ", spawner.GetChild<Node2D>(0).GlobalPosition);
                        GetTree().Quit();
                    }
                }""",
        }
        with tempfile.TemporaryDirectory() as directory:
            for name, content in files.items():
                (Path(directory) / name).write_text(content, encoding="utf-8")
            env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
                       NUGET_PACKAGES=str(Path(directory) / ".packages"))
            for command in (["dotnet", "build", "Probe.csproj", "--disable-build-servers"],
                            [editor, "--headless", "--path", ".", "--quit-after", "60"]):
                completed = subprocess.run(command, cwd=directory, capture_output=True, env=env,
                                           encoding="utf-8", errors="replace", timeout=90)
                log = completed.stdout + completed.stderr
                self.assertEqual(completed.returncode, 0, log)
                self.assertNotRegex(log, r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Unhandled exception)", log)
            self.assertEqual(re.findall(r"HP \d+/100", log), ["HP 95/100", "HP 85/100"], log)
            self.assertIn("SPARK (72, 90)", log)

    def test_csharp_runner_exit_codes(self):
        """The published runner and Pattern 1 pass; failures, throws and hangs exit 1 without hanging."""
        from xml.sax.saxutils import quoteattr

        editor = Path(os.environ["GODOT_MONO_BIN"]).resolve()
        feed = editor.parent / "GodotSharp/Tools/nupkgs"
        skill_dir = ROOT / "skills/godot/godot-csharp-headless-testing"
        files = {
            "Probe.csproj": """<Project Sdk="Godot.NET.Sdk/4.8.0">
              <PropertyGroup>
                <TargetFramework>net10.0</TargetFramework>
                <EnableDynamicLoading>true</EnableDynamicLoading>
              </PropertyGroup>
            </Project>""",
            "NuGet.Config": f"""<configuration><packageSources><clear/>
              <add key="editor" value={quoteattr(str(feed))}/>
            </packageSources></configuration>""",
            "project.godot": 'config_version=5\n[application]\nconfig/name="Probe"\n[dotnet]\nproject/assembly_name="Probe"\n',
            "Wallet.cs": """using Godot;

                public partial class Wallet : Node
                {
                    [Signal] public delegate void CoinsChangedEventHandler(int coins);
                    public int Coins { get; private set; }

                    public void Add(int amount)
                    {
                        if (amount <= 0) throw new System.ArgumentOutOfRangeException(nameof(amount));
                        Coins += amount;
                        EmitSignal(SignalName.CoinsChanged, Coins);
                    }
                }""",
            "tests/GodotTestRunner.cs": (skill_dir / "assets/GodotTestRunner.cs").read_text(encoding="utf-8"),
            "tests/WalletTests.cs": snippet("skills/godot/godot-csharp-headless-testing/SKILL.md", "### 1.", "csharp"),
            "tests/BrokenTests.cs": """using System.Threading.Tasks;
                using Godot;

                public class BrokenTests
                {
                    [GodotTest] public static void Wrong(TestContext t) => t.Equal(3, 1 + 1, "maths");
                    [GodotTest] public static void Throws(TestContext t) => throw new System.Exception("boom");
                    [GodotTest] public static async Task Hangs(TestContext t) =>
                        await t.Tree.ToSignal(t.Scratch, Node.SignalName.Renamed);
                }""",
        }
        with tempfile.TemporaryDirectory() as directory:
            for name, content in files.items():
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
                       NUGET_PACKAGES=str(Path(directory) / ".packages"))

            def run(command):
                completed = subprocess.run(command, cwd=directory, capture_output=True, env=env,
                                           encoding="utf-8", errors="replace", timeout=90)
                return completed.returncode, completed.stdout + completed.stderr

            code, log = run(["dotnet", "build", "Probe.csproj", "--disable-build-servers"])
            self.assertEqual(code, 0, log)
            runner = [editor, "--headless", "--path", ".", "--script", "res://tests/GodotTestRunner.cs", "--"]
            code, log = run(runner + ["--filter", "WalletTests"])
            self.assertEqual(code, 0, log)
            self.assertIn("Results: 2 passed, 0 failed", log)
            self.assertNotRegex(log, r"(?m)^\s*(?:SCRIPT ERROR:|ERROR:)", log)
            code, log = run(runner + ["--filter", "BrokenTests", "--timeout", "1"])
            self.assertEqual(code, 1, log)
            self.assertIn("Results: 0 passed, 3 failed", log)
            self.assertIn("FAIL BrokenTests.Wrong: maths: expected 3, got 2", log)
            self.assertIn("FAIL BrokenTests.Hangs: timed out after 1 s", log)
            self.assertRegex(log, r"FAIL BrokenTests\.Throws: System\.Exception: boom")
            code, log = run(runner + ["--filter", "NoSuchTest"])
            self.assertEqual(code, 1, log)
            self.assertIn("no [GodotTest] methods matched", log)


if __name__ == "__main__":
    unittest.main()
