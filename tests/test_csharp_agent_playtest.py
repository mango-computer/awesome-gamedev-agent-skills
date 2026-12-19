"""C# version of godot-agent-playtest: PlaytestRun.cs plays a C# maze headless (references/csharp.md)."""
import json
import subprocess
import sys

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet
from tests.test_godot_agent_playtest import contract_problems, ms   # functions only: no test class runs twice

SKILL = ROOT / "skills/godot/godot-agent-playtest"
CS = "skills/godot/godot-agent-playtest/references/csharp.md"
REPORT = SKILL / "scripts/playtest_report.py"

# The same mazes as tests/test_godot_agent_playtest.py.
OPEN = "############\n#S....#....#\n#.##..#.##.#\n#.#^..#..#.#\n#.#.###..#.#\n#...C.....G#\n############\n"
LEVELS = {
    "open": OPEN,
    "blocked": OPEN.replace("#.#.###..#.#", "#.#.###..###").replace("#...C.....G#", "#...C....#G#"),
    "trap": OPEN.replace("#...C.....G#", "#...C..T..G#"),
    "bug": OPEN.replace("#...C.....G#", "#...C..X..G#"),
    "spikes": OPEN.replace("#...C.....G#", "#...C..^..G#"),
    "crash": OPEN.replace("#...C.....G#", "#...C..K..G#"),
}
ROUTE = SKILL / "SKILL.md"

# The C# twin of the GDScript sample game.
GAME = {
    "project.godot": ('config_version=5\n[application]\nconfig/name="Examples"\nrun/main_scene="res://main.tscn"\n'
                      '[dotnet]\nproject/assembly_name="Examples"\n[input]\n' +
                      "".join(f'{a}={{"deadzone": 0.2, "events": []}}\n'
                              for a in ("move_left", "move_right", "move_up", "move_down")) +
                      '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'),
    "Player.cs": """using Godot;

public partial class Player : CharacterBody2D
{
    private const float Speed = 120f;

    public override void _Ready() => AddToGroup("player");

    public override void _PhysicsProcess(double delta)
    {
        Velocity = Input.GetVector("move_left", "move_right", "move_up", "move_down") * Speed;
        MoveAndSlide();
    }
}
""",
    "Main.cs": """using System;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

// Builds a top-down maze from res://level.txt: # wall, S start, C checkpoint, G goal, ^ spikes,
// T trap (walls close around the player), X bug (an exception), K crash.
public partial class Main : Node2D
{
    private const int Cell = 32;

    private readonly NavigationRegion2D _region = new();
    private readonly RectangleShape2D _box = new() { Size = new Vector2(Cell, Cell) };
    private readonly RectangleShape2D _zone = new() { Size = new Vector2(24, 24) };
    private Vector2 _spawn;
    private CharacterBody2D _player;
    private PlaytestProbe _probe;

    public override void _Ready()
    {
        _player = GetNode<CharacterBody2D>("Player");
        _probe = GetNodeOrNull<PlaytestProbe>("PlaytestProbe");
        string[] rows = FileAccess.GetFileAsString("res://level.txt").StripEdges().Split("\\n");
        Vector2 size = new Vector2(rows[0].Length, rows.Length) * Cell;
        var nav = new NavigationPolygon
        {
            AgentRadius = 14f,                       // at least half the 20 px player's diagonal
            ParsedGeometryType = NavigationPolygon.ParsedGeometryTypeEnum.StaticColliders,
        };
        nav.AddOutline(new[] { Vector2.Zero, new Vector2(size.X, 0), size, new Vector2(0, size.Y) });
        _region.NavigationPolygon = nav;
        AddChild(_region);
        for (int y = 0; y < rows.Length; y++)
        {
            for (int x = 0; x < rows[y].Length; x++)
            {
                Vector2 center = new Vector2(x + 0.5f, y + 0.5f) * Cell;
                switch (rows[y][x])
                {
                    case '#': AddWall(center, _region); break;
                    case 'S': _spawn = center; break;
                    case 'C': AddZone(center, () => OnCheckpoint(center)); break;
                    case 'G':
                        Area2D goal = AddZone(center, OnGoal);
                        if (_probe != null)
                            _probe.Goal = goal;
                        break;
                    case '^': AddZone(center, OnSpikes); break;
                    case 'T': AddZone(center, () => Callable.From(() => CloseTrap(center)).CallDeferred()); break;
                    case 'X': AddZone(center, OnBug); break;
                    case 'K': AddZone(center, () => OS.Crash("sample game crash tile")); break;
                }
            }
        }
        _region.BakeNavigationPolygon(false);
        _player.Position = _spawn;
        // Deferred: the bot connects to the probe after the scene has entered the tree.
        Callable.From(() => Report("level_start", new GodotDictionary { ["variant"] = (int)(GD.Randi() % 1000) })).CallDeferred();
        GD.Print("GAME_READY");
    }

    private void AddWall(Vector2 center, Node parent)
    {
        var wall = new StaticBody2D { Position = center };
        wall.AddChild(new CollisionShape2D { Shape = _box });
        parent.AddChild(wall);
    }

    private Area2D AddZone(Vector2 center, Action onEnter)
    {
        var zone = new Area2D { Position = center };
        zone.AddChild(new CollisionShape2D { Shape = _zone });
        zone.BodyEntered += body =>
        {
            if (body == _player)
                onEnter();
        };
        AddChild(zone);
        return zone;
    }

    private void Report(string eventName, GodotDictionary data) => _probe?.Report(eventName, data);

    private void OnCheckpoint(Vector2 center)
    {
        if (_spawn == center)
            return;
        _spawn = center;
        Report("checkpoint", new GodotDictionary { ["id"] = $"{(int)center.X},{(int)center.Y}" });
    }

    private void OnGoal()
    {
        if (_probe == null || _probe.Status != "playing")
            return;
        _probe.Status = "won";
        Report("level_end", new GodotDictionary { ["result"] = "complete" });
    }

    private void OnSpikes()
    {
        Report("death", new GodotDictionary { ["cause"] = "spikes" });
        Callable.From(Respawn).CallDeferred();
    }

    private void Respawn()
    {
        _player.Position = _spawn;
        _player.Velocity = Vector2.Zero;
    }

    private void CloseTrap(Vector2 center)
    {
        _player.Position = center;
        foreach (Vector2 side in new[] { Vector2.Left, Vector2.Right, Vector2.Up, Vector2.Down })
            AddWall(center + side * Cell, this);
    }

    private void OnBug()
    {
        Node missing = null;
        missing.QueueFree();
    }
}
""",
    "main.tscn": """[gd_scene format=3]
[ext_resource type="Script" path="res://Main.cs" id="1"]
[ext_resource type="Script" path="res://Player.cs" id="2"]
[ext_resource type="Script" path="res://PlaytestProbe.cs" id="3"]
[sub_resource type="RectangleShape2D" id="body"]
size = Vector2(20, 20)
[node name="Main" type="Node2D"]
script = ExtResource("1")
[node name="Player" type="CharacterBody2D" parent="."]
motion_mode = 1
script = ExtResource("2")
[node name="Shape" type="CollisionShape2D" parent="Player"]
shape = SubResource("body")
[node name="PlaytestProbe" type="Node" parent="." node_paths=PackedStringArray("Player")]
script = ExtResource("3")
Player = NodePath("../Player")
""",
}


def events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def comparable(path):
    out = []
    for entry in events(path):
        if entry["event"] in ("playtest_frames", "hitch"):
            continue
        out.append((entry["event"], entry["frame"],
                    {k: v for k, v in entry["data"].items() if k not in ("wall_ms", "real_ms", "ts")}))
    return out


def report(*args):
    done = subprocess.run([sys.executable, str(REPORT), *map(str, args)], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=60)
    return done.returncode, done.stdout + done.stderr


class AgentPlaytestCSharp(DotnetExampleCase):
    def test_csharp_bots_play_the_sample_game(self):
        files = dict(GAME)
        files["PlaytestProbe.cs"] = csharp_snippet(CS, "## 1. Expose an observation API")
        files["route.jsonl"] = csharp_snippet(str(ROUTE.relative_to(ROOT)), "### 3. A route, and replaying a run",
                                              language="jsonl")
        files["level.txt"] = OPEN
        files["tests/.gitkeep"] = ""                 # csharp_harness copies its test runner into tests/
        for name in ("PlaytestRun.cs", "PlaytestPolicies.cs", "PlaytestErrorCatcher.cs",
                     "playtest_run.gd", "playtest_policies.gd"):
            files["playtest/" + name] = (SKILL / "assets" / name).read_text(encoding="utf-8")
        with self.dotnet_project(files) as project:
            runs = project.path / "runs"

            def play(level, name, *args, script="res://playtest/PlaytestRun.cs"):
                (project.path / "level.txt").write_text(LEVELS[level], encoding="utf-8")
                out = runs / f"{name}.jsonl"
                code, log = project.godot("--fixed-fps", "60", "--script", script, "--", "--out", str(out), *args)
                (runs / f"{name}.log").write_text(log, encoding="utf-8")
                return code, log, out

            with self.subTest("route reaches the goal and the report passes"):
                code, log, out = play("open", "route", "--policy", "route", "--route", "res://route.jsonl")
                self.assertEqual(code, 0, log)
                self.assertIn("PLAYTEST_END result=win reason=won", log)
                run = events(out)
                self.assertEqual((run[0]["event"], run[0]["data"]["schema"], run[0]["data"]["probe"]),
                                 ("run_start", "godot-agent-playtest", True))
                self.assertEqual([e["seq"] for e in run], list(range(len(run))))
                kinds = [e["event"] for e in run]
                for kind in ("level_start", "playtest_input", "playtest_sample", "playtest_frames", "checkpoint",
                             "level_end", "run_end"):
                    self.assertIn(kind, kinds)
                self.assertEqual(contract_problems(run), [])
                self.assertEqual((run[-1]["data"]["result"], run[-1]["data"]["reason"]), ("win", "won"))
                self.assertEqual(run[-1]["data"]["run_ms"], run[-1]["game_ms"])
                start, checkpoint, end = (next(e for e in run if e["event"] == kind)
                                          for kind in ("level_start", "checkpoint", "level_end"))
                self.assertEqual(start["data"]["attempt"], 1)
                self.assertEqual(checkpoint["data"]["level_ms"], ms(checkpoint["frame"] - start["frame"]))
                self.assertEqual((end["data"]["attempt"], end["data"]["deaths"]), (1, 0))
                self.assertEqual(end["data"]["level_ms"], ms(end["frame"] - start["frame"]))
                code, text = report(out, "--log", runs / "route.log")
                self.assertEqual(code, 0, text)
                self.assertIn("Functionality: PASS", text)

            with self.subTest("same seed, same run; a log replays as a route"):
                play("open", "random-a", "--policy", "random", "--seed", "7", "--time-limit", "15")
                play("open", "random-b", "--policy", "random", "--seed", "7", "--time-limit", "15")
                play("open", "random-c", "--policy", "random", "--seed", "8", "--time-limit", "15")
                first = comparable(runs / "random-a.jsonl")
                self.assertEqual(first[1][0], "level_start", "GD.Randi() is seeded too")
                self.assertEqual(first, comparable(runs / "random-b.jsonl"))
                self.assertNotEqual(first, comparable(runs / "random-c.jsonl"))
                for seed in ("3", "10"):
                    code, log, out = play("open", f"walls-{seed}", "--policy", "random", "--seed", seed, "--time-limit", "15")
                    self.assertNotIn("playtest_stuck", [e["event"] for e in events(out)], f"seed {seed}: turns away from walls")
                code, log, out = play("open", "replay", "--policy", "route", "--route", str(runs / "random-a.jsonl"),
                                      "--seed", "7", "--time-limit", "15")
                original = [e for e in first if e[0] not in ("run_start", "run_end")]
                replayed = [e for e in comparable(out) if e[0] not in ("run_start", "run_end")]
                self.assertEqual(original, replayed[:len(original)])

            with self.subTest("goal seeker completes and flags an unreachable goal"):
                code, log, out = play("open", "seek", "--policy", "seek", "--time-limit", "20")
                self.assertIn("PLAYTEST_END result=win reason=won", log)
                self.assertNotIn("playtest_stuck", [e["event"] for e in events(out)])
                code, log, out = play("blocked", "seek-blocked", "--policy", "seek", "--time-limit", "20")
                unreachable = next(e for e in events(out) if e["event"] == "playtest_unreachable")
                self.assertEqual(contract_problems(events(out)), [])
                self.assertEqual(unreachable["data"]["to"], [336.0, 176.0])
                code, text = report(out)
                self.assertEqual(code, 1, text)
                self.assertIn("goal at (336, 176) is unreachable", text)

            with self.subTest("softlock and an exception fail the report"):
                code, log, trap = play("trap", "trap", "--policy", "route", "--route", "res://route.jsonl")
                kinds = [e["event"] for e in events(trap)]
                self.assertLess(kinds.index("playtest_stuck"), kinds.index("playtest_softlock"))
                code, log, out = play("trap", "trap-random", "--policy", "random", "--seed", "1", "--time-limit", "120")
                self.assertEqual((events(out)[-1]["data"]["result"], events(out)[-1]["data"]["reason"]),
                                 ("abandon", "softlock"), "the explorer finds the trap on its own")
                code, log, bug = play("bug", "bug", "--policy", "route", "--route", "res://route.jsonl")
                error = next(e for e in events(bug) if e["event"] == "error")
                self.assertIn("NullReferenceException", error["data"]["message"], error)
                self.assertRegex(error["data"]["source"], r"ExceptionUtils\.cs:\d+$", "telemetry's source field")
                self.assertIn("Main.cs:line", error["data"]["message"], "the game's line is in the stack trace")
                self.assertEqual(contract_problems(events(bug)), [])
                self.assertEqual(events(bug)[-1]["data"]["result"], "win")
                code, text = report(trap, bug)
                self.assertEqual(code, 1, text)
                self.assertRegex(text, r"\[functionality\] softlock at \(\d+")
                self.assertRegex(text, r"\[functionality\] \w+ error x1: ")

            with self.subTest("repeated deaths are an experience proxy warning"):
                code, log, out = play("spikes", "spikes", "--policy", "route", "--route", "res://route.jsonl",
                                      "--time-limit", "8")
                deaths = [e for e in events(out) if e["event"] == "death"]
                self.assertGreaterEqual(len(deaths), 3)
                self.assertEqual(contract_problems(events(out)), [])
                checkpoint = next(e for e in events(out) if e["event"] == "checkpoint")
                self.assertEqual((deaths[0]["data"]["attempt"], deaths[0]["data"]["checkpoint"]), (1, "144,176"))
                self.assertEqual(deaths[0]["data"]["since_checkpoint_ms"], ms(deaths[0]["frame"] - checkpoint["frame"]))
                code, text = report(out)
                self.assertEqual(code, 0, text)
                self.assertRegex(text, r"WARNING .*\[experience\] \d+ deaths near \(218, 1\d\d(\.\d+)?\) \(spikes\).*proxy")

            with self.subTest("a snag is escaped"):
                route = runs / "down.jsonl"
                route.write_text('{"event": "playtest_input", "frame": 0, "data": {"actions": ["move_down"]}}\n'
                                 '{"event": "playtest_input", "frame": 400, "data": {"actions": []}}\n', encoding="utf-8")
                code, log, out = play("open", "snag", "--policy", "route", "--route", str(route), "--time-limit", "10")
                kinds = [e["event"] for e in events(out)]
                self.assertLess(kinds.index("playtest_stuck"), kinds.index("playtest_unstuck"))
                self.assertEqual(events(out)[-1]["data"]["reason"], "route_end")

            with self.subTest("a crash keeps the log and the report finds it"):
                code, log, out = play("crash", "crash", "--policy", "route", "--route", "res://route.jsonl")
                self.assertNotEqual(code, 0, log)
                kinds = [e["event"] for e in events(out)]
                self.assertNotIn("run_end", kinds)
                self.assertIn("checkpoint", kinds)
                code, text = report(out, "--log", runs / "crash.log")
                self.assertEqual(code, 1, text)
                self.assertIn("the run has no run_end", text)
                self.assertIn("crash: handle_crash: Program crashed", text)

            with self.subTest("input only, without a probe"):
                scene = project.path / "main.tscn"
                original = scene.read_text(encoding="utf-8")
                scene.write_text(original.split('[node name="PlaytestProbe"')[0], encoding="utf-8")
                code, log, out = play("open", "input-only", "--policy", "random", "--seed", "3", "--time-limit", "5")
                scene.write_text(original, encoding="utf-8")
                run = events(out)
                self.assertFalse(run[0]["data"]["probe"])
                self.assertEqual((run[-1]["data"]["result"], run[-1]["data"]["reason"]), ("abandon", "time_limit"))
                self.assertIn("Experience:    N/A", report(out)[1])

            with self.subTest("event input mode also plays"):
                code, log, out = play("open", "events", "--policy", "route", "--route", "res://route.jsonl",
                                      "--input", "event")
                self.assertEqual(events(out)[0]["data"]["input"], "event")
                self.assertIn("PLAYTEST_END result=win reason=won", log)

            with self.subTest("bad options exit 2"):
                code, log, out = play("open", "bad", "--policy", "random", "--time-limt", "5")
                self.assertEqual(code, 2, log)
                self.assertIn("PLAYTEST_ERROR unknown or incomplete option '--time-limt'", log)
                code, log, out = play("open", "bad2", "--policy", "dance")
                self.assertEqual(code, 2, log)

            with self.subTest("the GDScript harness plays the C# game"):
                code, log, out = play("open", "gd-route", "--policy", "route", "--route", "res://route.jsonl",
                                      script="res://playtest/playtest_run.gd")
                self.assertIn("PLAYTEST_END result=win reason=won", log)
                self.assertIn("checkpoint", [e["event"] for e in events(out)], "GameEvent reached the GDScript harness")
