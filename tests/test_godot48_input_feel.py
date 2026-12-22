"""Godot 4.8 checks for the input-systems, platformer and game-feel skills.

Each test runs a published snippet, or the engine behaviour a sentence in those skills
describes, in a throwaway headless project. test_godot_examples.py already covers the
deadzone, shake, hit-stop and pop snippets.
"""
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)
from tests.test_godot_examples import ENGINE, setUpModule, snippet  # noqa: F401

INPUT = "skills/disciplines/input-systems/SKILL.md"
RECIPES = "skills/disciplines/game-feel/references/feedback-recipes.md"

PROJECT = ('config_version=5\n[application]\nconfig/name="Input and feel checks"\n'
           '[rendering]\nrenderer/rendering_method="gl_compatibility"\n')

# check() collects failures with a message; the watchdog ends a run whose coroutine died.
# _run starts on the first process frame: a deferred call lands inside a physics step whenever
# startup takes longer than one tick (a busy CI runner), and the body then reads input as
# _physics_process would.
RUNNER = '''extends SceneTree

var failures := 0


func check(ok: bool, what: String) -> void:
    if not ok:
        failures += 1
        printerr("CHECK FAILED: ", what)


func _initialize() -> void:
    create_timer(25.0, true, false, true).timeout.connect(_watchdog)
    process_frame.connect(_run, CONNECT_ONE_SHOT)


func _watchdog() -> void:
    printerr("CHECK FAILED: watchdog, the run did not finish")
    quit(3)


func _run() -> void:
{body}
    print("CHECKS DONE")
    quit(1 if failures else 0)
'''


def key(code):
    return f'Object(InputEventKey,"device":-1,"physical_keycode":{code})'


def pad(button):
    return f'Object(InputEventJoypadButton,"device":-1,"button_index":{button})'


def axis(index, value):
    return f'Object(InputEventJoypadMotion,"device":-1,"axis":{index},"axis_value":{value})'


def input_map(actions):
    """A project.godot [input] section, as the Input Map editor writes it."""
    lines = ["[input]"]
    for name, events in actions.items():
        lines.append(f'{name}={{\n"deadzone": 0.2,\n"events": [{", ".join(events)}]\n}}')
    return "\n".join(lines) + "\n"


SPACE, KEY_A, KEY_D, KEY_J, KEY_K, BACKTICK = 32, 65, 68, 74, 75, 96
CLEAN_BINDINGS = {
    "jump": [key(SPACE), pad(0)],
    "attack": [key(KEY_J), pad(2)],
    "move_left": [key(KEY_A), axis(0, -1.0)],
    "move_right": [key(KEY_D), axis(0, 1.0)],
}


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the Godot 4.8 checks")
class InputAndFeelOnGodot48Tests(unittest.TestCase):
    def godot(self, files, body=None, settings="", script="runner.gd", code=0, timeout=60):
        """Run one headless project; return its output after checking the exit code and errors."""
        if body is not None:
            indented = textwrap.indent(textwrap.dedent(body).strip("\n") + "\n", "    ")
            files = {**files, "runner.gd": RUNNER.replace("{body}\n", indented)}
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text(PROJECT + settings, encoding="utf-8")
            for name, source in files.items():
                target = project / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source, encoding="utf-8")
            try:
                result = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", script],
                                        capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired as error:
                self.fail(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, code, output)
        self.assertNotRegex(output, r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:|CHECK FAILED)")
        if body is not None:
            self.assertIn("CHECKS DONE", result.stdout, output)
        return output

    # input-systems ---------------------------------------------------------------------------

    def test_edge_read_fires_once_per_press_and_get_vector_is_radial(self):
        fragment = snippet(INPUT, "### 1. Actions over raw keys")
        reader = ("extends Node\nvar jump_ticks: Array[int] = []\n\n"
                  "func try_jump() -> void:\n    jump_ticks.append(Engine.get_physics_frames())\n\n"
                  "func _physics_process(_delta: float) -> void:\n    read_input()\n\n"
                  "func read_input() -> Vector2:\n" + textwrap.indent(fragment, "    ") + "    return dir\n")
        moves = {name: [] for name in ("move_left", "move_right", "move_up", "move_down")}
        moves["jump"] = [key(SPACE)]
        self.godot({"reader.gd": reader}, settings=input_map(moves), body="""
            var r = load("res://reader.gd").new()
            root.add_child(r)
            Input.action_press("move_right", 0.1)
            check(r.read_input() == Vector2.ZERO, "inside the 0.2 deadzone")
            Input.action_press("move_right", 0.6)
            check(r.read_input().is_equal_approx(Vector2(0.5, 0)), "rescaled from the deadzone edge")
            Input.action_press("move_right", 0.15)
            Input.action_press("move_down", 0.15)
            check(r.read_input() != Vector2.ZERO, "radial: (0.15, 0.15) is past a 0.2 radius")
            Input.action_press("move_right")
            Input.action_press("move_down")
            var diagonal: Vector2 = r.read_input()
            check(diagonal.is_equal_approx(Vector2.ONE.normalized()), "diagonal capped at length 1")
            InputMap.action_set_deadzone("move_right", 0.6)
            Input.action_release("move_down")
            Input.action_press("move_right", 0.25)
            check(r.read_input() == Vector2.ZERO, "deadzone is the average of the four actions (0.3)")
            Input.action_release("move_right")
            InputMap.add_action("fresh")
            check(is_equal_approx(InputMap.action_get_deadzone("fresh"), 0.2), "new actions default to 0.2")
            check(is_equal_approx(InputMap.action_get_deadzone("ui_left"), 0.5), "ui_ actions use 0.5")

            Input.action_press("jump")
            var pressed_tick := Engine.get_physics_frames()
            check(Input.is_action_just_pressed("jump"), "true on the process frame of the press")
            for i in 6:
                await physics_frame
            check(r.jump_ticks == [pressed_tick + 1],
                    "held for 6 ticks, fired once on the next tick: %s" % [r.jump_ticks])
            Input.action_release("jump")
            await physics_frame
            Input.action_press("jump")
            Input.action_release("jump")
            await physics_frame
            await physics_frame
            check(r.jump_ticks.size() == 2, "a tap released before the next tick still fires: %s" % [r.jump_ticks])
            var down := InputEventKey.new()
            down.physical_keycode = KEY_SPACE
            down.pressed = true
            var up: InputEventKey = down.duplicate()
            up.pressed = false
            var tapped_tick := Engine.get_physics_frames()
            Input.parse_input_event(down)
            Input.parse_input_event(up)
            for i in 3:
                await physics_frame
            check(r.jump_ticks.size() == 3 and r.jump_ticks[2] == tapped_tick + 1,
                    "a key tapped between ticks fires once, on the next tick: %s" % [r.jump_ticks])
            r.free()
        """)

    def test_action_buffer_fires_once_expires_and_freezes_with_game_time(self):
        clock = ("extends Node\nvar clock := 0.0\n\n"
                 "func _physics_process(delta: float) -> void:\n    clock += delta\n")
        self.godot({"action_buffer.gd": snippet(INPUT, "### 3. Action buffer"), "clock.gd": clock}, body="""
            var b = load("res://action_buffer.gd").new()
            check(is_equal_approx(b.window, 0.15), "window is 0.15 s")
            check(not b.consume(&"attack", 0.0), "nothing pressed")
            b.press(&"attack", 1.0)
            check(b.consume(&"attack", 1.15), "fires inside the window")
            check(not b.consume(&"attack", 1.15), "one press fires one action")
            b.press(&"attack", 2.0)
            check(not b.consume(&"attack", 2.2), "expires after the window")
            b.press(&"attack", 3.0)
            b.press(&"dodge", 3.0)
            check(b.consume(&"dodge", 3.1) and b.consume(&"attack", 3.1), "actions are independent")
            b.press(&"attack", 4.0)
            b.clear()
            check(not b.consume(&"attack", 4.0), "clear drops pending presses")
            b.press(&"attack", 5.0)
            b.press(&"attack", 5.1)
            check(b.consume(&"attack", 5.2), "the latest press counts")

            var game = load("res://clock.gd").new()
            root.add_child(game)
            await physics_frame
            b.press(&"attack", game.clock)
            Engine.time_scale = 0.0
            await create_timer(0.3, true, false, true).timeout
            check(b.consume(&"attack", game.clock), "game time stops during hit-stop")
            Engine.time_scale = 1.0
            b.press(&"attack", game.clock)
            paused = true
            await create_timer(0.3, true, false, true).timeout
            paused = false
            check(b.consume(&"attack", game.clock), "game time stops while paused")
            b.press(&"attack", game.clock)
            await create_timer(0.3, true, false, true).timeout
            check(not b.consume(&"attack", game.clock), "and runs again afterwards")
            game.free()
        """)

    def test_rebind_binds_physical_keys_all_pads_and_rejects_conflicts(self):
        rebinder = ("extends Node\nvar saved := 0\nvar warned: Array[InputEvent] = []\n\n"
                    "func save_bindings() -> void:\n    saved += 1\n\n"
                    "func show_conflict_warning(event: InputEvent) -> void:\n    warned.append(event)\n\n"
                    + snippet(INPUT, "### 4. Rebinding"))
        self.godot({"rebinder.gd": rebinder}, settings=input_map(CLEAN_BINDINGS), body="""
            var r = load("res://rebinder.gd").new()
            root.add_child(r)
            var release := InputEventKey.new()
            release.physical_keycode = KEY_W
            var repeat := InputEventKey.new()
            repeat.physical_keycode = KEY_W
            repeat.pressed = true
            repeat.echo = true
            var noise := InputEventJoypadMotion.new()
            noise.axis = JOY_AXIS_LEFT_Y
            noise.axis_value = 0.3
            check(not r._is_bindable(release) and not r._is_bindable(repeat), "releases and key repeat ignored")
            check(not r._is_bindable(noise), "stick noise ignored")
            check(not r._is_bindable(InputEventMouseMotion.new()), "mouse motion ignored")

            # AZERTY: the key in the QWERTY W position types Z.
            var azerty_w := InputEventKey.new()
            azerty_w.keycode = KEY_Z
            azerty_w.physical_keycode = KEY_W
            azerty_w.pressed = true
            r._waiting_for = &"jump"
            root.push_input(release)
            check(r._waiting_for == &"jump", "a release does not end the capture")
            root.push_input(azerty_w)
            check(r._waiting_for == &"" and r.saved == 1, "the press is captured and saved")
            var keys = InputMap.action_get_events(&"jump").filter(func(e): return e is InputEventKey)
            check(keys.size() == 1 and keys[0].physical_keycode == KEY_W and keys[0].keycode == KEY_NONE,
                    "jump is bound to the W position with keycode 0")
            check(InputMap.action_get_events(&"jump").any(func(e): return e is InputEventJoypadButton),
                    "the pad binding is kept")
            var labelled_w := InputEventKey.new()
            labelled_w.keycode = KEY_W
            labelled_w.physical_keycode = KEY_Z
            labelled_w.pressed = true
            check(azerty_w.is_action(&"jump") and not labelled_w.is_action(&"jump"), "matched by position")
            var space := InputEventKey.new()
            space.physical_keycode = KEY_SPACE
            space.pressed = true
            check(not space.is_action(&"jump"), "the old key binding was replaced")

            r._waiting_for = &"attack"
            root.push_input(azerty_w)
            check(r.warned.size() == 1 and r.saved == 1 and r._waiting_for == &"", "conflict warns, saves nothing")
            check(InputMap.action_get_events(&"attack").any(
                    func(e): return e is InputEventKey and e.physical_keycode == KEY_J), "attack keeps J")

            var north := InputEventJoypadButton.new()
            north.button_index = JOY_BUTTON_Y
            north.device = 1
            north.pressed = true
            check(r.rebind(&"attack", north), "a free pad button binds")
            var buttons = InputMap.action_get_events(&"attack").filter(func(e): return e is InputEventJoypadButton)
            check(buttons.size() == 1 and buttons[0].button_index == JOY_BUTTON_Y and buttons[0].device == -1,
                    "pad X replaced by Y for all devices")
            for device in [0, 3]:
                var press := InputEventJoypadButton.new()
                press.button_index = JOY_BUTTON_Y
                press.device = device
                press.pressed = true
                check(press.is_action(&"attack"), "pad %d triggers attack" % device)

            var right := InputEventJoypadMotion.new()
            right.axis = JOY_AXIS_LEFT_X
            right.axis_value = 0.7
            right.device = 1
            check(not r.rebind(&"jump", right), "stick right already moves right")
            var up := InputEventJoypadMotion.new()
            up.axis = JOY_AXIS_LEFT_Y
            up.axis_value = -0.8
            up.device = 1
            check(r.rebind(&"jump", up), "stick up is free")
            var sticks = InputMap.action_get_events(&"jump").filter(func(e): return e is InputEventJoypadMotion)
            check(sticks.size() == 1 and sticks[0].axis_value == -1.0 and sticks[0].device == -1,
                    "only the direction is stored, for all devices")
            var down := InputEventJoypadMotion.new()
            down.axis = JOY_AXIS_LEFT_Y
            down.axis_value = 0.9
            check(r.rebind(&"attack", down), "the other direction of a bound axis is free")

            var a := InputEventKey.new()
            a.physical_keycode = KEY_A
            var same := InputEventKey.new()
            same.physical_keycode = KEY_A
            check(not (a == same) and a.is_match(same), "== is identity; is_match compares bindings")
            var left_stick: InputEvent = InputMap.action_get_events(&"move_left")[1]
            var right_stick: InputEvent = InputMap.action_get_events(&"move_right")[1]
            check(not left_stick.is_match(right_stick), "is_match is exact by default")
            check(left_stick.is_match(right_stick, false), "a loose match ignores the stick direction")

            InputMap.load_from_project_settings()
            check(space.is_action(&"jump") and not azerty_w.is_action(&"jump"), "load_from_project_settings resets")
            r.free()
        """)

    def test_binding_audit_exits_zero_on_clean_bindings_and_one_on_problems(self):
        audit = {"tools/audit_bindings.gd": snippet(INPUT, "### 5. Binding audit")}
        script = "res://tools/audit_bindings.gd"
        clean = {**CLEAN_BINDINGS, "toggle_console": [key(BACKTICK)]}
        output = self.godot(audit, settings=input_map(clean), script=script)
        self.assertIn("Checked 5 actions, 0 problems", output)
        broken = {**clean, "dash": [key(KEY_K)], "block": [pad(3)], "confirm": [key(SPACE), pad(1)]}
        output = self.godot(audit, settings=input_map(broken), script=script, code=1)
        self.assertIn("BINDING: dash: no gamepad binding", output)
        self.assertIn("BINDING: block: no keyboard or mouse binding", output)
        self.assertRegex(output, r"BINDING: (jump and confirm|confirm and jump) share Space")
        self.assertNotIn("move_left and move_right", output)
        self.assertIn("Checked 8 actions, 3 problems", output)

    # platformer --------------------------------------------------------------------------------

    def test_character_body_rides_platforms_and_keeps_their_velocity_on_leave(self):
        platform = ("extends AnimatableBody2D\nconst SPEED := Vector2(120, 30)\n\n"
                    "func _physics_process(delta: float) -> void:\n    position += SPEED * delta\n")
        player = ("extends CharacterBody2D\nvar jump := false\n\n"
                  "func _physics_process(delta: float) -> void:\n"
                  "    if not is_on_floor():\n        velocity.y += 980.0 * delta\n"
                  "    if jump:\n        velocity.y = -400.0\n        jump = false\n"
                  "    move_and_slide()\n")
        self.godot({"platform.gd": platform, "player.gd": player}, body="""
            check(Engine.physics_ticks_per_second == 60, "60 physics ticks per second by default")
            check(ClassDB.class_get_property_default_value("CharacterBody2D", "platform_on_leave")
                    == CharacterBody2D.PLATFORM_ON_LEAVE_ADD_VELOCITY, "ADD_VELOCITY by default")
            check(ClassDB.class_has_method("CollisionShape2D", "set_one_way_collision"), "one-way shapes")
            var modes := [CharacterBody2D.PLATFORM_ON_LEAVE_ADD_VELOCITY,
                    CharacterBody2D.PLATFORM_ON_LEAVE_ADD_UPWARD_VELOCITY,
                    CharacterBody2D.PLATFORM_ON_LEAVE_DO_NOTHING, -1]
            var pairs := []
            for i in modes.size():
                var deck = load("res://platform.gd").new()
                var deck_shape := CollisionShape2D.new()
                deck_shape.shape = RectangleShape2D.new()
                deck_shape.shape.size = Vector2(600, 20)
                deck.add_child(deck_shape)
                deck.position = Vector2(i * 3000, 100)
                root.add_child(deck)
                var body = load("res://player.gd").new()
                var body_shape := CollisionShape2D.new()
                body_shape.shape = RectangleShape2D.new()
                body_shape.shape.size = Vector2(20, 20)
                body.add_child(body_shape)
                body.position = Vector2(i * 3000, 70)
                if modes[i] == -1:
                    body.platform_floor_layers = 0          # not followed
                else:
                    body.platform_on_leave = modes[i]
                check(not body.is_on_floor(), "no floor before the first move_and_slide")
                root.add_child(body)
                pairs.append([deck, body])
            for i in 40:
                await physics_frame
            var start := []
            for pair in pairs:
                check(pair[1].is_on_floor(), "standing after move_and_slide")
                start.append([pair[0].position.x, pair[1].position.x])
            for i in 30:
                await physics_frame
            for i in pairs.size():
                var deck_moved: float = pairs[i][0].position.x - start[i][0]
                var body_moved: float = pairs[i][1].position.x - start[i][1]
                if modes[i] == -1:
                    check(absf(body_moved) < 1.0, "outside platform_floor_layers: not carried (%f)" % body_moved)
                else:
                    check(absf(body_moved - deck_moved) < 1.0, "carried %f of %f px" % [body_moved, deck_moved])
                pairs[i][1].jump = true
            await physics_frame
            var leave := []
            for pair in pairs:
                check(not pair[1].is_on_floor(), "left the platform")
                leave.append(pair[1].velocity)
            check(leave[0].distance_to(Vector2(120, -370)) < 0.5, "ADD_VELOCITY adds all of it: %s" % leave[0])
            check(leave[1].distance_to(Vector2(120, -400)) < 0.5,
                    "ADD_UPWARD_VELOCITY drops the downward part: %s" % leave[1])
            check(leave[2].distance_to(Vector2(0, -400)) < 0.5, "DO_NOTHING adds nothing: %s" % leave[2])
        """)

    def test_one_way_platform_drop_through_by_clearing_one_bodys_mask(self):
        faller = ("extends CharacterBody2D\nvar rise := false\n\n"
                  "func _physics_process(delta: float) -> void:\n"
                  "    velocity.y = -300.0 if rise else velocity.y + 980.0 * delta\n"
                  "    move_and_slide()\n")
        self.godot({"faller.gd": faller}, body="""
            var ledge := StaticBody2D.new()
            ledge.collision_layer = 2
            var ledge_shape := CollisionShape2D.new()
            ledge_shape.shape = RectangleShape2D.new()
            ledge_shape.shape.size = Vector2(400, 16)
            ledge_shape.one_way_collision = true
            ledge.add_child(ledge_shape)
            ledge.position = Vector2(0, 100)
            root.add_child(ledge)
            var bodies := []
            for x in [-100, 0, 100]:
                var body = load("res://faller.gd").new()
                body.collision_mask = 1 | 2
                var shape := CollisionShape2D.new()
                shape.shape = RectangleShape2D.new()
                shape.shape.size = Vector2(16, 16)
                body.add_child(shape)
                body.position = Vector2(x, 60 if x <= 0 else 140)
                root.add_child(body)
                bodies.append(body)
            bodies[2].rise = true                            # starts below the ledge
            for i in 30:
                await physics_frame
            check(bodies[0].is_on_floor() and bodies[1].is_on_floor(), "both land on the one-way ledge")
            check(bodies[2].position.y < 60.0, "a body rising from below passes through")
            bodies[1].set_collision_mask_value(2, false)     # drop through: this body only
            for i in 30:
                await physics_frame
            check(bodies[1].position.y > 120.0, "the body without the layer falls through")
            check(bodies[0].is_on_floor() and absf(bodies[0].position.y - 84.0) < 1.0, "the other stays on it")
        """)

    # game-feel ---------------------------------------------------------------------------------

    def test_time_scale_reaches_delta_and_timers_but_not_real_time_timers_or_tweens(self):
        counter = ("extends Node\nvar idle := 0.0\nvar physics := 0.0\n\n"
                   "func _process(delta: float) -> void:\n    idle += delta\n\n"
                   "func _physics_process(delta: float) -> void:\n    physics += delta\n")
        self.godot({"counter.gd": counter}, body="""
            check(ClassDB.class_get_property_default_value("Camera2D", "ignore_rotation") == true,
                    "Camera2D ignores rotation by default")
            check(ClassDB.class_has_method("Timer", "set_ignore_time_scale"), "Timer.ignore_time_scale")
            check("playback_speed_scale" in AudioServer, "AudioServer.playback_speed_scale")
            for particles in ["GPUParticles2D", "GPUParticles3D"]:
                check(ClassDB.class_has_method(particles, "set_one_shot"), particles + ".one_shot")
            for scale in [0.0, 0.05]:
                var host = load("res://counter.gd").new()
                root.add_child(host)
                var fired := {}
                var scaled := Timer.new()
                var real := Timer.new()
                for timer in [scaled, real]:
                    timer.wait_time = 0.05
                    timer.one_shot = true
                    host.add_child(timer)
                real.ignore_time_scale = true
                scaled.timeout.connect(func(): fired["timer"] = true)
                real.timeout.connect(func(): fired["real timer"] = true)
                create_timer(0.05).timeout.connect(func(): fired["tree timer"] = true)
                create_timer(0.05, true, false, true).timeout.connect(func(): fired["real tree timer"] = true)
                var tween: Tween = host.create_tween()
                tween.tween_interval(0.05)
                tween.finished.connect(func(): fired["tween"] = true)
                var ui: Tween = host.create_tween().set_ignore_time_scale(true)
                ui.tween_interval(0.05)
                ui.finished.connect(func(): fired["real tween"] = true)
                Engine.time_scale = scale
                scaled.start()
                real.start()
                await create_timer(0.3, true, false, true).timeout
                Engine.time_scale = 1.0
                var ended := fired.keys()
                ended.sort()
                check(ended == ["real timer", "real tree timer", "real tween"],
                        "at %s only real-time waits end: %s" % [scale, ended])
                check(host.idle < 0.05 and host.physics < 0.05,
                        "at %s delta is scaled: %f %f" % [scale, host.idle, host.physics])
                host.free()
            var normal = load("res://counter.gd").new()
            root.add_child(normal)
            await create_timer(0.3, true, false, true).timeout
            check(normal.idle > 0.15 and normal.physics > 0.15,
                    "at 1.0 delta runs: %f %f" % [normal.idle, normal.physics])
            normal.free()
        """)

    def test_easing_table_curves_and_layered_sine_shake(self):
        self.godot({"shake.gd": "extends Node\n" + snippet(RECIPES, "## 1. The trauma model")}, body="""
            var curve := func(trans, kind, t): return Tween.interpolate_value(0.0, 1.0, t, 1.0, trans, kind)
            var peak := 0.0
            for i in 21:
                peak = maxf(peak, curve.call(Tween.TRANS_BACK, Tween.EASE_OUT, i / 20.0))
            check(peak > 1.05 and is_equal_approx(curve.call(Tween.TRANS_BACK, Tween.EASE_OUT, 1.0), 1.0),
                    "back overshoots, then settles")
            check(curve.call(Tween.TRANS_ELASTIC, Tween.EASE_OUT, 0.1) > 1.0, "elastic overshoots")
            var bounce := func(t): return curve.call(Tween.TRANS_BOUNCE, Tween.EASE_OUT, t)
            check(bounce.call(0.5) < bounce.call(0.4), "bounce falls back")
            for trans in [Tween.TRANS_CUBIC, Tween.TRANS_QUAD]:
                check(curve.call(trans, Tween.EASE_OUT, 0.5) > 0.7, "ease-out settles late")
            check(curve.call(Tween.TRANS_CUBIC, Tween.EASE_IN, 0.5) < 0.2, "ease-in starts slow")
            check(is_equal_approx(curve.call(Tween.TRANS_SINE, Tween.EASE_IN_OUT, 0.5), 0.5)
                    and curve.call(Tween.TRANS_SINE, Tween.EASE_IN_OUT, 0.1) < 0.1, "in-out is symmetric")

            var s = load("res://shake.gd").new()
            var largest := 0.0
            var largest_step := 0.0
            var previous: float = s._shake_axis(0.3, 0.0)
            for frame in range(1, 600):
                var value: float = s._shake_axis(0.3, frame / 60.0)
                largest = maxf(largest, absf(value))
                largest_step = maxf(largest_step, absf(value - previous))
                previous = value
            check(largest <= 1.0 and largest > 0.8, "bounded by 1 and uses the range: %f" % largest)
            check(largest_step <= (0.6 * 11.0 + 0.4 * 23.0) / 60.0, "smooth between frames: %f" % largest_step)
            check(s._shake_axis(0.3, 1.25) == s._shake_axis(0.3, 1.25), "deterministic in time")
            check(s._shake_axis(0.3, 1.25) != s._shake_axis(5.0, 1.25), "the seed decorrelates axes")
            s.free()
        """)


if __name__ == "__main__":
    unittest.main()
