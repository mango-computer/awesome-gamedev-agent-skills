"""Godot 4.8 checks for the Godot parts of camera-systems, fps-shooter, game-ui-ux and
create-game-assets: the published GDScript snippets that tests/test_godot_examples.py does not
run, and the engine facts those skills state (defaults, project settings, import options).

Each test checks behaviour on a headless editor: the camera stays inside its limits, the spring
arm pulls in when blocked, a ray from inside the shooter hits the wall, and so on.
"""
import re
import struct
import subprocess
import tempfile
import textwrap
import unittest
import zlib
from pathlib import Path

import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)
from tests.test_godot_examples import ENGINE, ROOT, snippet   # no TestCase: none runs twice

CAMERA = "skills/disciplines/camera-systems/SKILL.md"
FRAMING = "skills/disciplines/camera-systems/references/follow-and-framing.md"
UI = "skills/disciplines/game-ui-ux/SKILL.md"
UI_FLOW = "skills/disciplines/game-ui-ux/references/layout-and-flow.md"
ENGINES_3D = ("GodotPhysics3D", "Jolt Physics")   # DEFAULT is GodotPhysics3D; new 4.6+ projects get Jolt


def png(width, height, rgba):
    """A solid-colour RGBA PNG, so the import test needs no image library."""
    raw = b"".join(b"\x00" + bytes(rgba) * width for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to a Godot 4.8 editor")
class Godot48CameraUiTests(unittest.TestCase):
    def run_godot(self, files, body, project_settings="", fixed_fps=None, import_first=False, timeout=60):
        """Run body in an isolated project and fail on any script or engine error.

        fixed_fps makes every frame the same length, so smoothing can be checked frame by frame.
        Returns the log and the project's files read back after the run (for .import files).
        """
        # A failed assert stops _run before quit(); the watchdog then ends the run with code 1.
        # _run starts on the first process frame, before any _process: a deferred call lands
        # inside a physics step whenever startup takes longer than one tick (a busy CI runner).
        runner = ("extends SceneTree\n\nfunc _initialize():\n    create_timer(30.0).timeout.connect(quit.bind(1))\n"
                  "    process_frame.connect(_run, CONNECT_ONE_SHOT)\n\nfunc _run():\n")
        runner += textwrap.indent(textwrap.dedent(body).strip() + "\n", "    ")
        runner += '    print("GODOT48_COMPLETE")\n    quit(0)\n'
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/name="Godot 4.8 checks"\n'
                '[rendering]\nrenderer/rendering_method="gl_compatibility"\n' + project_settings,
                encoding="utf-8",
            )
            for name, source in {**files, "runner.gd": runner}.items():
                target = project / name
                if isinstance(source, bytes):
                    target.write_bytes(source)
                else:
                    target.write_text(source, encoding="utf-8")
            command = [ENGINE, "--headless", "--path", directory]
            try:
                if import_first:
                    subprocess.run([*command, "--import"], capture_output=True, text=True, timeout=timeout)
                if fixed_fps:
                    command += ["--fixed-fps", str(fixed_fps)]
                result = subprocess.run([*command, "--script", "runner.gd"],
                                        capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired as error:
                self.fail(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
            imports = {path.name: path.read_text(encoding="utf-8") for path in project.glob("*.import")}
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("GODOT48_COMPLETE", result.stdout, output)
        self.assertNotRegex(output, r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:)")
        return output, imports

    # camera-systems ---------------------------------------------------------------------

    def test_camera2d_builtin_follow_smooths_drags_and_stays_inside_limits(self):
        source = snippet(CAMERA, "### 1. Godot 2D built-in follow")
        self.run_godot({"player.gd": "extends Node2D\nvar level_width := 2000\nvar level_height := 400\n" + source}, """
            var viewport := SubViewport.new()
            viewport.size = Vector2i(320, 180)
            root.add_child(viewport)
            var player: Node2D = load("res://player.gd").new()
            var cam := Camera2D.new()
            cam.name = "Camera2D"
            player.add_child(cam)
            player.position = Vector2(1000, 200)
            viewport.add_child(player)
            await process_frame
            assert(cam.is_current())
            assert(cam.get_screen_center_position().is_equal_approx(Vector2(1000, 200)))
            # Inside the default drag margin (0.2 of the half view = 32 px) the view stays put.
            player.position.x += 20
            for i in 60:
                await process_frame
            assert(is_equal_approx(cam.get_screen_center_position().x, 1000.0))
            # Past it the view trails (smoothing), then settles with the player at the margin.
            player.position.x = 1300
            await process_frame
            var first := cam.get_screen_center_position().x
            assert(first > 1000.0 and first < 1268.0)
            for i in 180:
                await process_frame
            assert(absf(cam.get_screen_center_position().x - 1268.0) < 0.5)
            # Respawn: the smoothed view would slide across; reset_smoothing() hard-cuts to the goal.
            player.position.x = 300
            await process_frame
            assert(cam.get_screen_center_position().x > 1000.0)
            cam.reset_smoothing()                        # takes effect on the next scroll update
            await process_frame
            assert(is_equal_approx(cam.get_screen_center_position().x, 332.0))
            # Far outside the level: on every frame the whole view stays inside the limits.
            var half := Vector2(160, 90)
            for goal in [Vector2(5000, 1000), Vector2(-500, -500)]:
                player.position = goal
                for i in 240:
                    await process_frame
                    var c := cam.get_screen_center_position()
                    assert(c.x - half.x > -0.01 and c.x + half.x < 2000.01)
                    assert(c.y - half.y > -0.01 and c.y + half.y < 400.01)
            assert(cam.get_screen_center_position().is_equal_approx(half))
            player.free()
        """, fixed_fps=60)

    def test_exponential_follow_lag_matches_the_workflow_numbers(self):
        source = snippet(CAMERA, "### 2. Frame-rate-independent smooth follow")
        self.run_godot({"follow.gd": "extends Node2D\nvar rate := 8.0\nvar target: Node2D\n" + source}, """
            # Workflow step 8: a target at 300 px/s for 2 s, stepped at 30 and 144 FPS.
            var lags := []
            for dt in [1.0 / 30.0, 1.0 / 144.0]:
                var target := Node2D.new()
                var cam = load("res://follow.gd").new()
                cam.target = target
                root.add_child(target)
                root.add_child(cam)
                var fixed := Vector2.ZERO
                for i in roundi(2.0 / dt):
                    target.global_position.x += 300.0 * dt
                    cam._follow(dt)
                    fixed = fixed.lerp(target.global_position, 0.1)   # the WRONG line, per frame
                lags.append([target.global_position.x - cam.global_position.x,
                             target.global_position.x - fixed.x])
                cam.free()
                target.free()
            print("lags ", lags)
            assert(roundi(lags[0][0]) == 33 and roundi(lags[1][0]) == 36)
            assert(roundi(lags[0][1]) == 90 and roundi(lags[1][1]) == 19)
        """)

    def test_deadzone_moves_focus_by_the_overflow_and_eases_the_look_ahead(self):
        source = snippet(CAMERA, "### 3. Deadzone + look-ahead")
        header = ("extends Node2D\nvar target: CharacterBody2D\nvar _focus := Vector2.ZERO\n"
                  "var _lead := Vector2.ZERO\nvar deadzone_half_extents := Vector2(48, 32)\n"
                  "var look_ahead_dist := 80.0\nvar lead_rate := 10.0\n")
        self.run_godot({"rig.gd": header + source}, """
            var body := CharacterBody2D.new()
            root.add_child(body)
            var rig = load("res://rig.gd").new()
            rig.target = body
            root.add_child(rig)
            body.global_position = Vector2(40, -20)               # inside the deadzone box
            assert(rig._camera_target(1.0 / 60.0) == Vector2.ZERO)
            body.global_position = Vector2(100, -50)
            body.velocity = Vector2(200, 0)
            var aim: Vector2 = rig._camera_target(1.0 / 60.0)
            assert(rig._focus.is_equal_approx(Vector2(52, -18)))  # moved by the overflow only
            assert(aim.x > 52.0 and aim.x < 52.0 + 40.0)          # the lead eases in, no snap
            for i in 120:
                aim = rig._camera_target(1.0 / 60.0)
            assert(aim.distance_to(Vector2(132, -18)) < 0.01)     # lead ahead of travel
            body.velocity = Vector2(-200, 0)                      # direction flip
            var before := aim.x
            aim = rig._camera_target(1.0 / 60.0)
            assert(before - aim.x > 0.0 and before - aim.x < 40.0)   # swings, does not whip 160 px
            for i in 120:
                aim = rig._camera_target(1.0 / 60.0)
            assert(aim.distance_to(Vector2(-28, -18)) < 0.01)
            # The easing is frame-rate independent: 0.5 s at 30 and at 144 FPS lands in the same place.
            var leads := []
            for dt in [1.0 / 30.0, 1.0 / 144.0]:
                var fresh = load("res://rig.gd").new()
                fresh.target = body
                fresh._focus = body.global_position
                for i in roundi(0.5 / dt):
                    fresh._camera_target(dt)
                leads.append(fresh._lead.x)
                fresh.free()
            assert(absf(leads[0] - leads[1]) < 0.01 and leads[0] < -70.0)
            rig.free()
            body.free()
        """)

    def test_shake_offset_rides_on_top_of_the_follow(self):
        source = snippet(CAMERA, "### 5. Screen shake hook")
        self.run_godot({"shake.gd": "extends Node2D\n" + source}, """
            var cam = load("res://shake.gd").new()
            root.add_child(cam)
            cam.shake_offset = Vector2(4, -3)
            cam._apply(Vector2(100, 50))
            cam._apply(Vector2(100, 50))                 # the offset does not accumulate
            assert(cam.global_position == Vector2(104, 47))
            cam.shake_offset = Vector2.ZERO
            cam._apply(Vector2(100, 50))
            assert(cam.global_position == Vector2(100, 50))
            cam.free()
        """)

    def test_orbit_reads_screen_relative_clamps_pitch_and_the_spring_arm_pulls_in(self):
        source = snippet(CAMERA, "### 4. 3D third-person orbit")
        header = ("extends Node3D\nvar sensitivity := 0.01\nvar _yaw := 0.0\nvar _pitch := 0.0\n"
                  "@onready var pivot: Node3D = $Pivot\n")
        # The headless display server cannot capture the mouse (Input.mouse_mode stays VISIBLE),
        # so a second copy replaces only that guard to exercise the look code.
        guard = "Input.mouse_mode == Input.MOUSE_MODE_CAPTURED"
        self.assertEqual(source.count(guard), 1)
        captured = "extends Node3D\nvar captured := true\n" + header.split("\n", 1)[1] + source.replace(guard, "captured")
        body = """
            var rigs := []
            for path in ["res://rig.gd", "res://captured.gd"]:
                var rig: Node3D = load(path).new()
                var pivot := Node3D.new()
                pivot.name = "Pivot"
                pivot.position = Vector3(0, 1.5, 0)
                rig.add_child(pivot)
                var arm := SpringArm3D.new()
                arm.spring_length = 4.0
                pivot.add_child(arm)
                arm.add_child(Camera3D.new())
                root.add_child(rig)
                rigs.append(rig)
            var motion := InputEventMouseMotion.new()
            motion.relative = Vector2(500, 500)          # stretch-scaled delta: must be ignored
            motion.screen_relative = Vector2(10, 0)
            root.push_input(motion)
            assert(rigs[0]._yaw == 0.0)                  # mouse not captured: no look
            var rig = rigs[1]
            assert(is_equal_approx(rig._yaw, -0.1))      # 10 px * 0.01, from screen_relative
            motion.screen_relative = Vector2(0, 10000)
            root.push_input(motion)
            assert(is_equal_approx(rig._pitch, deg_to_rad(-80.0)))
            motion.screen_relative = Vector2(0, -10000)
            root.push_input(motion)
            assert(is_equal_approx(rig._pitch, deg_to_rad(45.0)))
            await process_frame
            var pivot: Node3D = rig.get_node("Pivot")
            assert(pivot.rotation.is_equal_approx(Vector3(deg_to_rad(45.0), -0.1, 0)))
            # Spring arm: a wall behind the pivot pulls the camera in; turning away releases it.
            rig._pitch = 0.0
            rig._yaw = 0.0
            var wall := StaticBody3D.new()
            var shape := CollisionShape3D.new()
            shape.shape = BoxShape3D.new()
            shape.shape.size = Vector3(6, 6, 0.2)
            wall.add_child(shape)
            wall.position = Vector3(0, 1.5, 2.0)
            root.add_child(wall)
            var cam: Camera3D = pivot.get_child(0).get_child(0)
            for i in 4:
                await physics_frame
            assert(cam.position.z > 1.5 and cam.position.z < 1.95)
            motion.screen_relative = Vector2(-PI / 2.0 / 0.01, 0)   # yaw 90 degrees
            root.push_input(motion)
            for i in 4:
                await physics_frame
            assert(is_equal_approx(cam.position.z, 4.0))
            assert(cam.global_position.is_equal_approx(Vector3(4, 1.5, 0)))
            for node in rigs + [wall]:
                node.free()
        """
        for engine in ENGINES_3D:
            with self.subTest(physics=engine):
                self.run_godot({"rig.gd": header + source, "captured.gd": captured}, body,
                               project_settings=f'[physics]\n3d/physics_engine="{engine}"\n')

    def test_follow_views_turn_the_move_and_face_ahead_and_first_person_hides_the_head(self):
        source = "extends RefCounted\n\n" + snippet(FRAMING, "## 8. Behind and first-person views")
        body = """
            var c = load("res://camera_input.gd").new()
            var body := Vector3(2, 0, 3)
            var east := -PI / 2.0                         # the camera looks down +X
            var forward: Dictionary = c.camera_input(Vector2(0, -1), east, body)
            assert(forward.move.is_equal_approx(Vector2(1, 0)), "forward is the camera's forward: %s" % forward.move)
            assert(forward.aim_at.is_equal_approx(body + Vector3(20, 0, 0)), "it faces ahead: %s" % forward.aim_at)
            var left: Dictionary = c.camera_input(Vector2(-1, 0), east, body)
            assert(left.move.is_equal_approx(Vector2(0, -1)), "left is the camera's left (-Z): %s" % left.move)
            assert(left.aim_at.is_equal_approx(forward.aim_at), "walking sideways still faces ahead")
            var north: Dictionary = c.camera_input(Vector2(0, -1), 0.0, body)
            assert(north.move.is_equal_approx(Vector2(0, -1)), "at yaw 0 it is the world-space move")
            # First person: the head alone on layer 2, cleared from that camera's cull mask.
            var head := MeshInstance3D.new()
            head.mesh = BoxMesh.new()
            head.layers = 1 << 1
            var arm := MeshInstance3D.new()
            arm.mesh = BoxMesh.new()
            var eyes := Camera3D.new()
            eyes.cull_mask &= ~(1 << 1)
            root.add_child(head)
            root.add_child(arm)
            root.add_child(eyes)
            assert(eyes.cull_mask & head.layers == 0, "the first-person camera skips the head")
            assert(eyes.cull_mask & arm.layers != 0, "and still draws the arms")
            var other := Camera3D.new()
            assert(other.cull_mask & head.layers != 0, "other cameras draw the head")
            other.free()
        """
        self.run_godot({"camera_input.gd": source}, body)

    def test_view_clamp_accounts_for_zoom_like_the_camera2d_limits(self):
        source = snippet(FRAMING, "## 2. Full 2D rig")
        self.run_godot({"clamp.gd": "extends Camera2D\nvar level_rect := Rect2(0, 0, 1000, 400)\n" + source}, """
            var viewport := SubViewport.new()
            viewport.size = Vector2i(320, 180)
            root.add_child(viewport)
            for zoom in [Vector2(2, 2), Vector2(0.5, 0.5)]:
                var mine = load("res://clamp.gd").new()
                mine.zoom = zoom
                viewport.add_child(mine)
                var builtin := Camera2D.new()
                builtin.zoom = zoom
                builtin.limit_left = 0
                builtin.limit_top = 0
                builtin.limit_right = 1000
                builtin.limit_bottom = 400
                viewport.add_child(builtin)
                builtin.make_current()
                for point in [Vector2(5000, -100), Vector2(-50, 9000), Vector2(500, 200)]:
                    builtin.global_position = point
                    builtin.force_update_scroll()
                    assert(mine._clamp_to_level(point).is_equal_approx(builtin.get_screen_center_position()))
                assert(mine._clamp_to_level(Vector2(5000, -100)).is_equal_approx(
                    Vector2(1000, 0) + Vector2(-160, 90) / zoom))
                builtin.global_position = Vector2(5000, -100)
                builtin.offset = Vector2(50, 0)          # a shake offset is applied after the limits
                builtin.force_update_scroll()
                var right_edge: float = builtin.get_screen_center_position().x + 160.0 / zoom.x
                assert(is_equal_approx(right_edge, 1050.0))
                mine.free()
                builtin.free()
        """)

    def test_physics_interpolation_puts_camera2d_on_the_physics_tick(self):
        output, _ = self.run_godot({}, """
            assert(physics_interpolation)
            assert(ClassDB.class_has_method("Node3D", "get_global_transform_interpolated"))
            assert(not ClassDB.class_has_method("Node2D", "get_global_transform_interpolated"))
            var cam := Camera2D.new()
            root.add_child(cam)
            cam.make_current()
            await process_frame
            assert(cam.process_callback == Camera2D.CAMERA2D_PROCESS_IDLE)    # the default
            assert(cam.is_physics_processing_internal())                      # overridden
            cam.free()
            physics_interpolation = false
            for mode in [Camera2D.CAMERA2D_PROCESS_IDLE, Camera2D.CAMERA2D_PROCESS_PHYSICS]:
                var plain := Camera2D.new()
                plain.process_callback = mode
                root.add_child(plain)
                plain.make_current()
                await process_frame
                var physics: bool = mode == Camera2D.CAMERA2D_PROCESS_PHYSICS
                assert(plain.is_physics_processing_internal() == physics)
                assert(plain.is_processing_internal() != physics)
                plain.free()
            assert(ClassDB.class_has_method("Camera2D", "reset_smoothing"))
        """, project_settings="[physics]\ncommon/physics_interpolation=true\n")
        self.assertIn("Camera2D overridden to physics process mode due to use of physics interpolation", output)

    # fps-shooter ------------------------------------------------------------------------

    def test_camera3d_default_fov_is_75_vertical(self):
        self.run_godot({}, """
            var viewport := SubViewport.new()
            viewport.size = Vector2i(1920, 1080)
            root.add_child(viewport)
            var cam := Camera3D.new()
            viewport.add_child(cam)
            assert(cam.fov == 75.0 and cam.keep_aspect == Camera3D.KEEP_HEIGHT)
            var horizontal := cam.get_camera_projection().get_fov()
            var formula := rad_to_deg(2.0 * atan(tan(deg_to_rad(75.0) / 2.0) * 16.0 / 9.0))
            assert(snappedf(horizontal, 0.1) == 107.5 and absf(horizontal - formula) < 0.01)
            cam.keep_aspect = Camera3D.KEEP_WIDTH
            assert(absf(cam.get_camera_projection().get_fov() - 75.0) < 0.01)
        """)

    def test_ray_query_rules_from_the_shooter_table(self):
        body = """
            var shooter := StaticBody3D.new()
            shooter.collision_layer = 2                  # the player layer
            var hull := CollisionShape3D.new()
            hull.shape = BoxShape3D.new()
            hull.shape.size = Vector3(1, 2, 1)
            shooter.add_child(hull)
            root.add_child(shooter)
            var wall := StaticBody3D.new()
            var face := CollisionShape3D.new()
            face.shape = BoxShape3D.new()
            face.shape.size = Vector3(4, 4, 0.2)
            wall.add_child(face)
            wall.position = Vector3(0, 0, -1.6)          # 1 m beyond the shooter's front face
            root.add_child(wall)
            var pickup := Area3D.new()
            var zone := CollisionShape3D.new()
            zone.shape = BoxShape3D.new()
            zone.shape.size = Vector3(1, 1, 0.2)
            pickup.add_child(zone)
            pickup.position = Vector3(0, 0, -1.0)
            root.add_child(pickup)
            await physics_frame
            await physics_frame
            var space := shooter.get_world_3d().direct_space_state
            var query := PhysicsRayQueryParameters3D.create(Vector3.ZERO, Vector3(0, 0, -50))
            assert(not query.collide_with_areas and not query.hit_from_inside)
            assert(space.intersect_ray(query).collider == wall)       # inside start + area skipped
            query.hit_from_inside = true
            var inside := space.intersect_ray(query)
            assert(inside.collider == shooter and inside.normal == Vector3.ZERO)
            query.exclude = [shooter.get_rid()]
            assert(space.intersect_ray(query).collider == wall)
            query.exclude = []
            query.collision_mask = 1                     # a mask without the player layer
            assert(space.intersect_ray(query).collider == wall)
            query.collide_with_areas = true
            assert(space.intersect_ray(query).collider == pickup)
            for node in [shooter, wall, pickup]:
                node.free()
        """
        for engine in ENGINES_3D:
            with self.subTest(physics=engine):
                self.run_godot({}, body, project_settings=f'[physics]\n3d/physics_engine="{engine}"\n')

    # game-ui-ux -------------------------------------------------------------------------

    def test_published_stretch_settings_apply_to_the_root_window(self):
        text = snippet(UI, "### 2. Scaling settings", language="text")
        godot = text.split("[display]:", 1)[1].split("Unity", 1)[0]
        settings = re.findall(r"(window/[\w/]+=(?:\"\w+\"|\d+))", godot)
        self.assertEqual(len(settings), 4, godot)
        gotcha = re.search(r'`(window/stretch/scale_mode="integer")`', (ROOT / UI).read_text(encoding="utf-8"))
        self.assertIsNotNone(gotcha)
        self.run_godot({}, """
            assert(root.content_scale_mode == Window.CONTENT_SCALE_MODE_CANVAS_ITEMS)
            assert(root.content_scale_aspect == Window.CONTENT_SCALE_ASPECT_EXPAND)
            assert(root.content_scale_size == Vector2i(1920, 1080))
            assert(root.content_scale_stretch == Window.CONTENT_SCALE_STRETCH_INTEGER)
        """, project_settings="[display]\n" + "\n".join(settings + [gotcha.group(1)]) + "\n")
        usage = subprocess.run([ENGINE, "--help"], capture_output=True, text=True, timeout=30).stdout
        self.assertRegex(usage, r"--resolution\s+\S*<W>\S*x\S*<H>")   # the size-sweep flag

    def test_anchor_preset_and_container_space_the_hearts(self):
        source = snippet(UI, "### 1. Anchors and containers")
        header = ("extends Control\nvar lives := 3\nfunc make_heart() -> Control:\n"
                  "    var heart := ColorRect.new()\n    heart.custom_minimum_size = Vector2(16, 16)\n"
                  "    return heart\n")
        self.run_godot({"hud.gd": header + source}, """
            var hud: Control = load("res://hud.gd").new()
            hud.size = Vector2(400, 300)
            var score := Label.new()
            score.name = "Score"
            score.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
            var hearts := HBoxContainer.new()
            hearts.name = "Hearts"
            hud.add_child(score)
            hud.add_child(hearts)
            root.add_child(hud)
            await process_frame
            for side in [SIDE_LEFT, SIDE_TOP, SIDE_RIGHT, SIDE_BOTTOM]:
                assert(score.get_anchor(side) == 0.0)
            assert(hearts.get_child_count() == 3)
            for i in range(1, 3):
                var left: Control = hearts.get_child(i - 1)
                assert(hearts.get_child(i).position.x >= left.position.x + left.size.x)
            hud.free()
        """)

    def test_focus_on_open_overrides_the_automatic_neighbour(self):
        source = snippet(UI, "### 4. Focus on open")
        self.run_godot({"menu.gd": "extends Control\n" + source}, """
            var menu: Control = load("res://menu.gd").new()
            menu.size = Vector2(400, 400)
            var layout := {"PlayButton": Vector2(0, 100), "SettingsButton": Vector2(200, 0),
                           "QuitButton": Vector2(0, 200)}
            for key in layout:
                var button := Button.new()
                button.name = key
                button.position = layout[key]
                button.size = Vector2(100, 40)
                menu.add_child(button)
            root.add_child(menu)
            await process_frame
            var play: Button = menu.get_node("PlayButton")
            assert(play.find_valid_focus_neighbor(SIDE_BOTTOM).name == "QuitButton")  # the guess
            menu._on_screen_shown()
            assert(root.gui_get_focus_owner() == play)
            var down := InputEventAction.new()
            down.action = "ui_down"
            down.pressed = true
            root.push_input(down)
            assert(root.gui_get_focus_owner().name == "SettingsButton")
            var up := InputEventAction.new()
            up.action = "ui_up"
            up.pressed = true
            root.push_input(up)
            assert(root.gui_get_focus_owner() == play)
            menu.free()
        """)

    def test_screen_stack_blocks_the_screen_below_and_restores_its_focus(self):
        source = snippet(UI_FLOW, "## 4. Screen/menu stack")
        self.run_godot({"stack.gd": "extends CanvasLayer\n" + source}, """
            var stack = load("res://stack.gd").new()
            root.add_child(stack)
            var screens := []
            for title in ["Title", "Pause"]:
                var screen := Control.new()
                screen.name = title
                for key in ["DefaultFocus", "Other"]:
                    var button := Button.new()
                    button.name = key
                    screen.add_child(button)
                    button.owner = screen
                screen.get_node("DefaultFocus").unique_name_in_owner = true
                screens.append(screen)
            var title: Control = screens[0]
            var pause: Control = screens[1]
            stack.push(title)
            assert(root.gui_get_focus_owner() == title.get_node("DefaultFocus"))
            stack.push(pause)
            assert(root.gui_get_focus_owner() == pause.get_node("DefaultFocus"))
            for button in title.get_children():
                assert(button.get_focus_mode_with_override() == Control.FOCUS_NONE)
                assert(button.get_mouse_filter_with_override() == Control.MOUSE_FILTER_IGNORE)
            stack.pop()
            assert(not pause.visible and pause.is_queued_for_deletion())
            assert(root.gui_get_focus_owner() == title.get_node("DefaultFocus"))
            for button in title.get_children():
                assert(button.get_focus_mode_with_override() == Control.FOCUS_ALL)
                assert(button.get_mouse_filter_with_override() == Control.MOUSE_FILTER_STOP)
            await process_frame
            assert(not is_instance_valid(pause))
            stack.pop()
            stack.pop()                                  # popping an empty stack is a no-op
            await process_frame
            assert(not is_instance_valid(title))
            stack.free()
        """)

    def test_paused_menu_needs_process_mode_always_and_ignores_set_process_input(self):
        self.run_godot({}, """
            var pressed := {}
            var buttons := []
            for mode in [Node.PROCESS_MODE_INHERIT, Node.PROCESS_MODE_ALWAYS]:
                var button := Button.new()
                button.process_mode = mode
                button.pressed.connect(func(): pressed[mode] = true)
                root.add_child(button)
                buttons.append(button)
            await process_frame
            var events := []
            for down in [true, false]:
                var accept := InputEventAction.new()
                accept.action = "ui_accept"
                accept.pressed = down
                events.append(accept)
            # set_process_input(false) does not stop a button: GUI input is not _input.
            buttons[0].set_process_input(false)
            buttons[0].grab_focus()
            for event in events:
                root.push_input(event)
            assert(pressed.has(Node.PROCESS_MODE_INHERIT))
            pressed.clear()
            paused = true                                # get_tree().paused
            for button in buttons:
                button.grab_focus()
                for event in events:
                    root.push_input(event)
            assert(pressed.keys() == [Node.PROCESS_MODE_ALWAYS])
            for button in buttons:
                button.free()
        """)

    # create-game-assets -----------------------------------------------------------------

    def test_png_import_has_no_filter_or_repeat_and_2d_settings_live_in_the_project(self):
        output, imports = self.run_godot({"px.png": png(16, 16, (255, 0, 0, 128))}, """
            var texture: Texture2D = load("res://px.png")
            assert(texture is CompressedTexture2D and texture.get_size() == Vector2(16, 16))
            assert(root.canvas_item_default_texture_filter == Viewport.DEFAULT_CANVAS_ITEM_TEXTURE_FILTER_NEAREST)
            assert(root.canvas_item_default_texture_repeat == Viewport.DEFAULT_CANVAS_ITEM_TEXTURE_REPEAT_DISABLED)
            assert(root.snap_2d_transforms_to_pixel)
            var sprite := Sprite2D.new()                 # nodes inherit filter and repeat from the parent
            assert(sprite.texture_filter == CanvasItem.TEXTURE_FILTER_PARENT_NODE)
            assert(sprite.texture_repeat == CanvasItem.TEXTURE_REPEAT_PARENT_NODE)
            sprite.free()
            assert(StandardMaterial3D.new().texture_repeat)   # 3D materials repeat by default
        """, project_settings="textures/canvas_textures/default_texture_filter=0\n"
                              "2d/snap/snap_2d_transforms_to_pixel=true\n", import_first=True)
        params = imports["px.png.import"].split("[params]", 1)[1]
        keys = re.findall(r"(?m)^([\w/]+)=", params)
        self.assertIn("mipmaps/generate=false", params)
        self.assertTrue(keys and not [key for key in keys if "filter" in key or "repeat" in key], keys)


if __name__ == "__main__":
    unittest.main()
