"""godot-agent-playtest: the GDScript bot harness plays a small maze headless, and the report reads it."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/godot/godot-agent-playtest"
REPORT = SKILL / "scripts/playtest_report.py"
CONTRACT = ROOT / "skills/godot/godot-telemetry/assets/event-schema.json"
ENGINE = os.environ.get("GODOT_BIN") or os.environ.get("GODOT_MONO_BIN") or shutil.which("godot") or shutil.which("godot4")


def block(heading, language="gdscript", index=0, doc="SKILL.md"):
    section = (SKILL / doc).read_text(encoding="utf-8").split(heading, 1)[1]
    return re.findall(r"```" + language + r"\n(.*?)```", section, re.S)[index]


# Mazes for the sample game: # wall, S start, C checkpoint, G goal, ^ spikes, T trap, X script error, K crash.
OPEN = "############\n#S....#....#\n#.##..#.##.#\n#.#^..#..#.#\n#.#.###..#.#\n#...C.....G#\n############\n"
LEVELS = {
    "open": OPEN,
    "blocked": OPEN.replace("#.#.###..#.#", "#.#.###..###").replace("#...C.....G#", "#...C....#G#"),
    "trap": OPEN.replace("#...C.....G#", "#...C..T..G#"),
    "bug": OPEN.replace("#...C.....G#", "#...C..X..G#"),
    "spikes": OPEN.replace("#...C.....G#", "#...C..^..G#"),
    "crash": OPEN.replace("#...C.....G#", "#...C..K..G#"),
}

# A top-down maze game built from res://level.txt. The probe is the one published in SKILL.md.
GAME = {
    "project.godot": ('config_version=5\n[application]\nconfig/name="Playtest sample"\nrun/main_scene="res://main.tscn"\n'
                      "[input]\n" + "".join(f'{a}={{"deadzone": 0.2, "events": []}}\n'
                                            for a in ("move_left", "move_right", "move_up", "move_down")) +
                      '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'),
    "player.gd": ("extends CharacterBody2D\n\nconst SPEED := 120.0\n\n\nfunc _ready() -> void:\n\tadd_to_group(\"player\")\n\n\n"
                  "func _physics_process(_delta: float) -> void:\n"
                  "\tvelocity = Input.get_vector(\"move_left\", \"move_right\", \"move_up\", \"move_down\") * SPEED\n"
                  "\tmove_and_slide()\n"),
    "main.tscn": """[gd_scene format=3]
[ext_resource type="Script" path="res://main.gd" id="1"]
[ext_resource type="Script" path="res://player.gd" id="2"]
[ext_resource type="Script" path="res://playtest_probe.gd" id="3"]
[sub_resource type="RectangleShape2D" id="body"]
size = Vector2(20, 20)
[node name="Main" type="Node2D"]
script = ExtResource("1")
[node name="Player" type="CharacterBody2D" parent="."]
motion_mode = 1
script = ExtResource("2")
[node name="Shape" type="CollisionShape2D" parent="Player"]
shape = SubResource("body")
[node name="PlaytestProbe" type="Node" parent="." node_paths=PackedStringArray("player")]
script = ExtResource("3")
player = NodePath("../Player")
""",
    "main.gd": """extends Node2D
# Builds a top-down maze from res://level.txt: # wall, S start, C checkpoint, G goal, ^ spikes,
# T trap (walls close around the player), X bug (a script error), K crash.

const CELL := 32

var spawn := Vector2.ZERO
@onready var player: CharacterBody2D = $Player
@onready var probe: Node = get_node_or_null("PlaytestProbe")
var _region := NavigationRegion2D.new()
var _box := RectangleShape2D.new()
var _zone := RectangleShape2D.new()


func _ready() -> void:
\t_box.size = Vector2(CELL, CELL)
\t_zone.size = Vector2(24, 24)
\tvar rows := FileAccess.get_file_as_string("res://level.txt").strip_edges().split("\\n")
\tvar size := Vector2(rows[0].length(), rows.size()) * CELL
\tvar nav := NavigationPolygon.new()
\tnav.agent_radius = 14.0                  # at least half the 20 px player's diagonal
\tnav.parsed_geometry_type = NavigationPolygon.PARSED_GEOMETRY_STATIC_COLLIDERS
\tnav.add_outline(PackedVector2Array([Vector2.ZERO, Vector2(size.x, 0), size, Vector2(0, size.y)]))
\t_region.navigation_polygon = nav
\tadd_child(_region)
\tfor y in rows.size():
\t\tfor x in rows[y].length():
\t\t\tvar center := Vector2(x + 0.5, y + 0.5) * CELL
\t\t\tmatch rows[y][x]:
\t\t\t\t"#": _add_wall(center, _region)
\t\t\t\t"S": spawn = center
\t\t\t\t"C": _add_zone(center, _on_checkpoint.bind(center))
\t\t\t\t"G":
\t\t\t\t\tvar goal := _add_zone(center, _on_goal)
\t\t\t\t\tif probe:
\t\t\t\t\t\tprobe.goal = goal
\t\t\t\t"^": _add_zone(center, _on_spikes)
\t\t\t\t"T": _add_zone(center, _on_trap.bind(center))
\t\t\t\t"X": _add_zone(center, _on_bug)
\t\t\t\t"K": _add_zone(center, _on_crash)
\t_region.bake_navigation_polygon(false)
\tplayer.position = spawn
\t# Deferred: the bot connects to the probe after the scene has entered the tree.
\t_report.call_deferred("level_start", {"variant": randi() % 1000})
\tprint("GAME_READY")


func _add_wall(center: Vector2, parent: Node) -> void:
\tvar wall := StaticBody2D.new()
\tvar shape := CollisionShape2D.new()
\tshape.shape = _box
\twall.add_child(shape)
\twall.position = center
\tparent.add_child(wall)


func _add_zone(center: Vector2, on_enter: Callable) -> Area2D:
\tvar zone := Area2D.new()
\tvar shape := CollisionShape2D.new()
\tshape.shape = _zone
\tzone.add_child(shape)
\tzone.position = center
\tzone.body_entered.connect(func(body: Node2D) -> void:
\t\tif body == player:
\t\t\ton_enter.call())
\tadd_child(zone)
\treturn zone


func _report(event_name: String, data := {}) -> void:
\tif probe:
\t\tprobe.report(event_name, data)


func _on_checkpoint(center: Vector2) -> void:
\tif spawn != center:
\t\tspawn = center
\t\t_report("checkpoint", {"id": "%d,%d" % [center.x, center.y]})


func _on_goal() -> void:
\tif probe and probe.status == "playing":
\t\tprobe.status = "won"
\t\t_report("level_end", {"result": "complete"})


func _on_spikes() -> void:
\t_report("death", {"cause": "spikes"})
\t_respawn.call_deferred()


func _respawn() -> void:
\tplayer.position = spawn
\tplayer.velocity = Vector2.ZERO


func _on_trap(center: Vector2) -> void:
\t_close_trap.call_deferred(center)         # bodies cannot be added while physics flushes queries


func _close_trap(center: Vector2) -> void:
\tplayer.position = center
\tfor side in [Vector2.LEFT, Vector2.RIGHT, Vector2.UP, Vector2.DOWN]:
\t\t_add_wall(center + side * CELL, self)


func _on_bug() -> void:
\tvar missing: Node = null
\tmissing.queue_free()


func _on_crash() -> void:
\tOS.crash("sample game crash tile")
""",
}

# The bot presses in tick 5 (SceneTree.physics_frame comes before every _physics_process()); a node
# reports what it reads in ticks 5 and 6.
JUST_PRESSED = {
    "just_pressed.gd": """extends SceneTree

func _initialize() -> void:
\tvar reader := Node.new()
\treader.set_script(load("res://just_reader.gd"))
\troot.add_child.call_deferred(reader)
\tphysics_frame.connect(func() -> void:
\t\tif Engine.get_physics_frames() == 5:
\t\t\tInput.action_press("move_right"))
""",
    "just_reader.gd": """extends Node

func _physics_process(_delta: float) -> void:
\tvar frame := Engine.get_physics_frames()
\tif frame == 5 or frame == 6:
\t\tprint("tick %d pressed=%s just=%s" % [frame, Input.is_action_pressed("move_right"), Input.is_action_just_pressed("move_right")])
\tif frame == 6:
\t\tget_tree().quit()
""",
}

# A node that busy-waits 2 ms per frame and 40 ms on every 20th frame, then reads the engine's
# Performance.TIME_PROCESS (what the harness does not rely on, SKILL.md gotchas).
TIME_PROCESS = {
    "time_process.gd": """extends SceneTree

func _initialize() -> void:
\tvar worker := Node.new()
\tworker.set_script(load("res://time_worker.gd"))
\troot.add_child.call_deferred(worker)
""",
    "time_worker.gd": """extends Node

var _frame := 0
var _start := 0
var _busy_ms := 0.0


func _ready() -> void:
\t_start = Time.get_ticks_usec()
\tprint("first=%.4f" % Performance.get_monitor(Performance.TIME_PROCESS))


func _process(_delta: float) -> void:
\tvar begin := Time.get_ticks_usec()
\twhile Time.get_ticks_usec() - begin < (40000 if _frame % 20 == 19 else 2000):
\t\tpass
\t_busy_ms += (Time.get_ticks_usec() - begin) / 1000.0
\t_frame += 1
\tif Time.get_ticks_usec() - _start > 2200000:
\t\tprint("monitor=%.2f mean=%.2f" % [Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0, _busy_ms / _frame])
\t\tget_tree().quit()
""",
}


def report(*args):
    done = subprocess.run([sys.executable, str(REPORT), *map(str, args)], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=60)
    return done.returncode, done.stdout + done.stderr


def events(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def comparable(path):
    """The run without wall-clock values: frame times, hitches, wall_ms, real_ms and the start time."""
    out = []
    for entry in events(path):
        if entry["event"] in ("playtest_frames", "hitch"):
            continue
        data = {k: v for k, v in entry["data"].items() if k not in ("wall_ms", "real_ms", "ts")}
        out.append((entry["event"], entry["frame"], data))
    return out


def contract_problems(run):
    """Lines that break godot-telemetry's event contract (its event-schema.json): a core event
    without a required data field or with the wrong type, or a bot-only event without playtest_."""
    schema = json.loads(CONTRACT.read_text(encoding="utf-8"))
    rules = {r["if"]["properties"]["event"]["const"]: r["then"]["properties"]["data"] for r in schema["allOf"]}
    types = {"integer": int, "number": (int, float), "string": str, "null": type(None), "boolean": bool,
             "array": list}
    problems = []
    for entry in run:
        name, data, rule = entry["event"], entry["data"], rules.get(entry["event"])
        if rule is None:
            if name != "run_start" and not name.startswith("playtest_"):
                problems.append(f"{name}: not a core event and no playtest_ prefix")
            continue
        for key in rule.get("required", []):
            spec = rule["properties"].get(key, {})
            allowed = spec.get("type", [])
            allowed = [allowed] if isinstance(allowed, str) else allowed
            value = data.get(key)
            if key not in data:
                problems.append(f"{name} seq {entry['seq']}: no {key}")
            elif "enum" in spec and value not in spec["enum"]:
                problems.append(f"{name} seq {entry['seq']}: {key}={value!r} not in {spec['enum']}")
            elif allowed and (not isinstance(value, tuple(types[t] for t in allowed)) or
                              (isinstance(value, bool) and "boolean" not in allowed)):
                problems.append(f"{name} seq {entry['seq']}: {key}={value!r} is not {allowed}")
            elif isinstance(value, (int, float)) and value < spec.get("minimum", value):
                problems.append(f"{name} seq {entry['seq']}: {key}={value!r} under {spec['minimum']}")
            elif isinstance(value, str) and len(value) > spec.get("maxLength", len(value)):
                problems.append(f"{name} seq {entry['seq']}: {key} longer than {spec['maxLength']}")
    return problems


def ms(frames):
    return int(frames * 1000 / 60)


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the bots")
class AgentPlaytestGdscript(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.project = Path(cls.temp.name) / "game"
        cls.runs = Path(cls.temp.name) / "runs"
        cls.runs.mkdir()
        files = dict(GAME)
        files["playtest_probe.gd"] = block("### 1. Expose an observation API")
        files["route.jsonl"] = block("### 3. A route, and replaying a run", "jsonl")
        files.update(JUST_PRESSED)
        files.update(TIME_PROCESS)
        files["level.txt"] = OPEN
        for name in ("playtest_run.gd", "playtest_policies.gd"):
            files["playtest/" + name] = (SKILL / "assets" / name).read_text(encoding="utf-8")
        for name, content in files.items():
            path = cls.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run([ENGINE, "--headless", "--path", str(cls.project), "--import"], capture_output=True, timeout=180)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def play(self, level, name, *args, scene_without_probe=False):
        (self.project / "level.txt").write_text(LEVELS[level], encoding="utf-8")
        out = self.runs / f"{name}.jsonl"
        done = subprocess.run([ENGINE, "--headless", "--path", str(self.project), "--fixed-fps", "60", "--script",
                               "res://playtest/playtest_run.gd", "--", "--out", str(out), *args],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        log = done.stdout + done.stderr
        (self.runs / f"{name}.log").write_text(log, encoding="utf-8")
        return done.returncode, log, out

    def kinds(self, out):
        return [entry["event"] for entry in events(out)]

    def test_route_reaches_the_goal_and_the_report_passes(self):
        code, log, out = self.play("open", "route", "--policy", "route", "--route", "res://route.jsonl")
        self.assertEqual(code, 0, log)
        self.assertIn("PLAYTEST_END result=win reason=won", log)
        run = events(out)
        self.assertEqual(run[0]["event"], "run_start")
        self.assertEqual(run[0]["data"]["schema"], "godot-agent-playtest")
        self.assertTrue(run[0]["data"]["probe"])
        self.assertEqual([e["seq"] for e in run], list(range(len(run))))
        for kind in ("playtest_input", "playtest_sample", "playtest_frames", "level_start", "checkpoint",
                     "level_end", "run_end"):
            self.assertIn(kind, self.kinds(out))
        self.assertEqual(contract_problems(run), [])
        self.assertEqual((run[-1]["data"]["result"], run[-1]["data"]["reason"]), ("win", "won"), "telemetry's run results")
        self.assertEqual(run[-1]["data"]["run_ms"], run[-1]["game_ms"])
        self.assertIsInstance(next(e for e in run if e["event"] == "playtest_frames")["data"]["frame_ms"][0], float)
        start, checkpoint, end = (next(e for e in run if e["event"] == kind)
                                  for kind in ("level_start", "checkpoint", "level_end"))
        self.assertEqual(start["data"]["attempt"], 1)
        self.assertEqual(checkpoint["data"]["level_ms"], ms(checkpoint["frame"] - start["frame"]))
        self.assertEqual((end["data"]["result"], end["data"]["attempt"], end["data"]["deaths"]), ("complete", 1, 0))
        self.assertEqual(end["data"]["level_ms"], ms(end["frame"] - start["frame"]))
        self.assertIsInstance(end["data"]["real_ms"], int)
        code, text = report(out, "--log", self.runs / "route.log")
        self.assertEqual(code, 0, text)
        self.assertIn("Functionality: PASS", text)
        self.assertRegex(text, r"Performance:\s+PASS\s+\d+ frames, p50")

    def test_same_seed_same_run_and_a_log_replays_as_a_route(self):
        self.play("open", "random-a", "--policy", "random", "--seed", "7", "--time-limit", "15")
        self.play("open", "random-b", "--policy", "random", "--seed", "7", "--time-limit", "15")
        self.play("open", "random-c", "--policy", "random", "--seed", "8", "--time-limit", "15")
        first = comparable(self.runs / "random-a.jsonl")
        self.assertEqual(first[1][0], "level_start", "the game's own randi() is seeded too")
        self.assertEqual(first, comparable(self.runs / "random-b.jsonl"))
        self.assertNotEqual(first, comparable(self.runs / "random-c.jsonl"))
        self.assertGreater(events(self.runs / "random-a.jsonl")[-1]["data"]["cells"], 5, "the explorer moved around")
        for seed in ("3", "10"):                  # without turning away from walls, these pushed into one for 3 s
            code, log, out = self.play("open", f"walls-{seed}", "--policy", "random", "--seed", seed, "--time-limit", "15")
            self.assertNotIn("playtest_stuck", self.kinds(out), f"seed {seed}: the explorer turns away from walls")
        code, log, out = self.play("open", "replay", "--policy", "route", "--route", str(self.runs / "random-a.jsonl"),
                                   "--seed", "7", "--time-limit", "15")
        self.assertEqual(code, 0, log)
        original = [e for e in first if e[0] not in ("run_start", "run_end")]
        replayed = [e for e in comparable(out) if e[0] not in ("run_start", "run_end")]
        self.assertEqual(original, replayed[:len(original)], "the replay takes the same path")

    def test_goal_seeker_completes_and_flags_an_unreachable_goal(self):
        code, log, out = self.play("open", "seek", "--policy", "seek", "--time-limit", "20")
        self.assertIn("PLAYTEST_END result=win reason=won", log)
        self.assertNotIn("playtest_stuck", self.kinds(out), "radius 14 keeps the seeker off wall corners")
        code, log, out = self.play("blocked", "seek-blocked", "--policy", "seek", "--time-limit", "20")
        self.assertEqual(code, 0, log)
        unreachable = next(e for e in events(out) if e["event"] == "playtest_unreachable")
        self.assertEqual(unreachable["data"]["to"], [336.0, 176.0])
        self.assertEqual((events(out)[-1]["data"]["result"], events(out)[-1]["data"]["reason"]), ("abandon", "unreachable"))
        self.assertEqual(contract_problems(events(out)), [])
        code, text = report(out)
        self.assertEqual(code, 1, text)
        self.assertIn("Functionality: FAIL", text)
        self.assertRegex(text, r"ERROR .*seek-blocked\.jsonl:\d+: \[functionality\] goal at \(336, 176\) is unreachable")

    def test_softlock_and_script_error_fail_the_report(self):
        self.play("trap", "trap", "--policy", "route", "--route", "res://route.jsonl", "--time-limit", "20")
        trap = self.kinds(self.runs / "trap.jsonl")
        self.assertIn("playtest_stuck", trap)
        self.assertIn("playtest_softlock", trap)
        self.assertEqual(events(self.runs / "trap.jsonl")[-1]["data"]["reason"], "softlock")
        code, log, out = self.play("trap", "trap-random", "--policy", "random", "--seed", "1", "--time-limit", "120")
        self.assertEqual(events(out)[-1]["data"]["reason"], "softlock", "the explorer finds the trap on its own")
        code, log, out = self.play("bug", "bug", "--policy", "route", "--route", "res://route.jsonl")
        error = next(e for e in events(out) if e["event"] == "error")
        self.assertEqual(error["data"]["kind"], "script")
        self.assertIn("queue_free", error["data"]["message"])
        bug_line = GAME["main.gd"].splitlines().index("\tmissing.queue_free()") + 1
        self.assertEqual(error["data"]["source"], f"res://main.gd:{bug_line}", "telemetry's source field")
        self.assertEqual(error["data"]["function"], "_on_bug")
        self.assertEqual(contract_problems(events(out)), [])
        self.assertEqual(events(out)[-1]["data"]["result"], "win", "the game kept running after the error")
        code, text = report(self.runs / "trap.jsonl", out, "--log", self.runs / "bug.log")
        self.assertEqual(code, 1, text)
        self.assertRegex(text, r"\[functionality\] softlock at \(\d+")
        self.assertRegex(text, r"\[functionality\] script error x1: Cannot call method 'queue_free'.* \(res://main\.gd:\d+\)")
        self.assertNotIn("error in the log", text, "the log error is the same one the run logged")

    def test_repeated_deaths_are_an_experience_proxy_warning(self):
        code, log, out = self.play("spikes", "spikes", "--policy", "route", "--route", "res://route.jsonl",
                                   "--time-limit", "8")
        run = events(out)
        deaths = [e for e in run if e["event"] == "death"]
        self.assertGreaterEqual(len(deaths), 3)
        self.assertEqual(deaths[0]["data"]["cause"], "spikes")
        self.assertIn("pos", deaths[0]["data"])
        self.assertEqual(contract_problems(run), [])
        start = next(e for e in run if e["event"] == "level_start")
        checkpoint = next(e for e in run if e["event"] == "checkpoint")
        self.assertEqual((deaths[0]["data"]["attempt"], deaths[0]["data"]["checkpoint"]), (1, "144,176"))
        self.assertEqual(deaths[0]["data"]["level_ms"], ms(deaths[0]["frame"] - start["frame"]))
        self.assertEqual(deaths[0]["data"]["since_checkpoint_ms"], ms(deaths[0]["frame"] - checkpoint["frame"]))
        self.assertEqual(run[-1]["data"]["deaths"], len(deaths))
        code, text = report(out)
        self.assertEqual(code, 0, text)
        self.assertIn("Experience:    WARN", text)
        self.assertRegex(text, r"WARNING .*\[experience\] \d+ deaths near \(218, 1\d\d(\.\d+)?\) \(spikes\).*proxy")
        code, text = report(out, "--strict")
        self.assertEqual(code, 1, text)

    def test_a_snag_is_escaped_and_reported_as_a_warning(self):
        route = self.runs / "down.jsonl"
        route.write_text('{"event": "playtest_input", "frame": 0, "data": {"actions": ["move_down"]}}\n'
                         '{"event": "playtest_input", "frame": 400, "data": {"actions": []}}\n', encoding="utf-8")
        code, log, out = self.play("open", "snag", "--policy", "route", "--route", str(route), "--time-limit", "10")
        kinds = self.kinds(out)
        self.assertIn("playtest_stuck", kinds)
        self.assertIn("playtest_unstuck", kinds)
        self.assertGreater(kinds.index("playtest_unstuck"), kinds.index("playtest_stuck"))
        self.assertEqual(events(out)[-1]["data"]["reason"], "route_end")
        code, text = report(out)
        self.assertEqual(code, 0, text)
        self.assertRegex(text, r"WARNING .*\[functionality\] snag at \(48, 18\d(\.\d+)?\): held move_down for 3\.0 s")

    def test_a_crash_keeps_the_log_and_the_report_finds_it(self):
        code, log, out = self.play("crash", "crash", "--policy", "route", "--route", "res://route.jsonl")
        self.assertNotEqual(code, 0, log)
        self.assertIn("handle_crash", log)
        self.assertNotIn("run_end", self.kinds(out))
        self.assertIn("checkpoint", self.kinds(out), "lines before the crash were flushed")
        code, text = report(out, "--log", self.runs / "crash.log")
        self.assertEqual(code, 1, text)
        self.assertIn("the run has no run_end", text)
        self.assertRegex(text, r"crash\.log:\d+: \[functionality\] crash: handle_crash: Program crashed")

    def test_input_only_without_a_probe(self):
        scene = self.project / "main.tscn"
        original = scene.read_text(encoding="utf-8")
        scene.write_text(original.split('[node name="PlaytestProbe"')[0], encoding="utf-8")
        try:
            code, log, out = self.play("open", "input-only", "--policy", "random", "--seed", "3", "--time-limit", "5")
        finally:
            scene.write_text(original, encoding="utf-8")
        run = events(out)
        self.assertFalse(run[0]["data"]["probe"])
        self.assertEqual((run[-1]["data"]["result"], run[-1]["data"]["reason"]), ("abandon", "time_limit"))
        self.assertIsInstance(next(e for e in run if e["event"] == "playtest_sample")["data"]["pos"], list)
        code, text = report(out)
        self.assertEqual(code, 0, text)
        self.assertIn("Experience:    N/A", text)
        self.assertIn("no playtest_probe", text)

    def test_event_input_mode_also_plays(self):
        code, log, out = self.play("open", "events", "--policy", "route", "--route", "res://route.jsonl",
                                   "--input", "event")
        self.assertEqual(events(out)[0]["data"]["input"], "event")
        self.assertIn("PLAYTEST_END result=win reason=won", log)

    def test_just_pressed_lands_one_tick_after_the_press(self):
        done = subprocess.run([ENGINE, "--headless", "--path", str(self.project), "--fixed-fps", "60", "--script",
                               "res://just_pressed.gd"], capture_output=True, encoding="utf-8", timeout=60)
        self.assertIn("tick 5 pressed=true just=false", done.stdout)
        self.assertIn("tick 6 pressed=true just=true", done.stdout)

    def test_time_process_holds_the_slowest_frame_of_the_last_second(self):
        done = subprocess.run([ENGINE, "--headless", "--path", str(self.project), "--script", "res://time_process.gd"],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertIn("first=0.0000", done.stdout, "0.0 before the first refresh")
        monitor, mean = map(float, re.search(r"monitor=([\d.]+) mean=([\d.]+)", done.stdout).groups())
        self.assertLess(mean, 5.0)
        self.assertGreaterEqual(monitor, 39.0, "the 40 ms frame, not the mean")

    def test_bad_options_exit_2(self):
        code, log, out = self.play("open", "bad", "--policy", "random", "--time-limt", "5")
        self.assertEqual(code, 2, log)
        self.assertIn("PLAYTEST_ERROR unknown or incomplete option '--time-limt'", log)
        code, log, out = self.play("open", "bad2", "--policy", "dance")
        self.assertEqual(code, 2, log)
        self.assertIn("unknown policy", log)


if __name__ == "__main__":
    unittest.main()
