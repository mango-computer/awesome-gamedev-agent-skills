"""C# versions of the core Godot skills: godot-gdscript, godot-nodes-scenes,
godot-signals-groups, godot-resources and godot-gdscript-headless-testing."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet, input_actions

GDSCRIPT = "skills/godot/godot-gdscript"
GDSCRIPT_CS = GDSCRIPT + "/references/csharp.md"
RESOURCES_CS = "skills/godot/godot-resources/references/csharp.md"
ICON = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16"/></svg>\n'


def gd_snippet(path, heading, index=0):
    return csharp_snippet(path, heading, index, language="gdscript")


def wrap(name, members, base="Node", usings="using Godot;\n"):
    """A member-level C# snippet inside a class, the way a project would hold it."""
    return f"{usings}\npublic partial class {name} : {base}\n{{\n{members}\n}}\n"


class GDScriptCSharpExamples(DotnetExampleCase):
    def test_patterns_exports_tool_preview_and_typing(self):
        refs = GDSCRIPT + "/references/annotations-and-typing.md"
        files = {
            "Spinner.cs": csharp_snippet(GDSCRIPT_CS, "## 1. A typed node script"),
            "Scoreboard.cs": csharp_snippet(GDSCRIPT_CS, "## 2. Typing values"),
            "Flasher.cs": csharp_snippet(GDSCRIPT_CS, "## 3. A coroutine"),
            "ExportShowcase.cs": csharp_snippet(GDSCRIPT_CS, "## Common export annotations"),
            "ArrayExports.cs": wrap("ArrayExports", csharp_snippet(GDSCRIPT_CS, "## Common export annotations", 1)
                                    + csharp_snippet(GDSCRIPT_CS, "## Inspector tooltips")),
            "items/ItemResource.cs": csharp_snippet(RESOURCES_CS, "## 1. A custom data resource"),
            "Turret.cs": csharp_snippet(GDSCRIPT_CS, "## Other annotations"),
            "JumpArcPreview.cs": csharp_snippet(GDSCRIPT_CS, "## Editor previews with @tool"),
            "TypingExamples.cs": csharp_snippet(GDSCRIPT_CS, "## Static typing details"),
            # The GDScript originals, to compare the Inspector hints both languages produce.
            "exports.gd": "extends Node\n" + gd_snippet(refs, "## Common export annotations"),
            "waves.gd": "extends Node\n" + gd_snippet(refs, "## Common export annotations", 1).splitlines()[0] + "\n",
            "icon.svg": ICON,
            "tests/EnumExports.cs": """\
                using System;
                using Godot;

                public partial class EnumExports : Node
                {
                    public enum Mode { Idle, Walk, Run }
                    [Flags] public enum Element { Fire = 1, Water = 2, Earth = 4 }
                    [Export] public Mode State { get; set; }
                    [Export] public Element Resist { get; set; }
                }
            """,
        }
        tests = """\
            using System.Collections.Generic;
            using System.Globalization;
            using System.Linq;
            using System.Threading.Tasks;
            using Godot;

            public class GDScriptPatternTests
            {
                // Exported members and groups as "name|type|hint|hint_string", numbers normalized.
                static List<string> Exports(GodotObject thing)
                {
                    var rows = new List<string>();
                    bool inScript = false;   // the engine's own groups come before the script's category
                    foreach (var p in thing.GetPropertyList())
                    {
                        var usage = (PropertyUsageFlags)(long)p["usage"];
                        string name = (string)p["name"];
                        if ((usage & PropertyUsageFlags.Category) != 0)
                            inScript = ((string)p["hint_string"]).StartsWith("res://");
                        else if (!inScript)
                            continue;
                        else if ((usage & (PropertyUsageFlags.Group | PropertyUsageFlags.Subgroup)) != 0)
                            rows.Add($"{usage & (PropertyUsageFlags.Group | PropertyUsageFlags.Subgroup)} {name}");
                        else if ((usage & PropertyUsageFlags.ScriptVariable) != 0 && (usage & PropertyUsageFlags.Editor) != 0)
                            rows.Add(string.Join("|", Pascal(name), (Variant.Type)(long)p["type"], (PropertyHint)(long)p["hint"], Normalize((string)p["hint_string"])));
                    }
                    return rows;
                }

                static string Pascal(string name) =>
                    string.Concat(name.Split('_').Select(w => w.Length == 0 ? w : char.ToUpperInvariant(w[0]) + w[1..]));

                static string Normalize(string hint) => string.Join(",", hint.Split(',').Select(part =>
                    double.TryParse(part, NumberStyles.Float, CultureInfo.InvariantCulture, out double n) ? n.ToString(CultureInfo.InvariantCulture) : part));

                static Godot.Collections.Dictionary Property(GodotObject thing, string name) =>
                    thing.GetPropertyList().First(p => (string)p["name"] == name);

                [GodotTest]
                public static async Task SpinnerTintsItsSpriteAndTurns(TestContext t)
                {
                    var spinner = new Spinner();
                    spinner.AddChild(new Sprite2D { Name = "Sprite2D" });
                    t.Scratch.AddChild(spinner);
                    t.Check(spinner.GetNode<Sprite2D>("Sprite2D").Modulate == Colors.Aqua, "_Ready() tints the sprite");
                    await t.ProcessFrames(10);
                    t.Check(spinner.RotationDegrees > 0f, "turns in _Process");
                    var speed = Property(spinner, "SpeedDeg");
                    t.Equal("0,720,1,suffix:°/s", (string)speed["hint_string"], "range hint with a unit");
                    t.Check(ProjectSettings.GetGlobalClassList().Any(c => (string)c["class"] == "Spinner"), "[GlobalClass] registers it");
                }

                [GodotTest]
                public static void ScoreboardTypesWhatComesBack(TestContext t)
                {
                    var board = new Scoreboard();
                    t.Scratch.AddChild(board);
                    t.Equal(0, board.Best("ana"), "missing key");
                    board.SetScore("ana", 7);
                    t.Equal(7, board.Best("ana"), "stored score");
                    t.Equal("", board.LabelText(), "no label");
                    var ui = new Node { Name = "UI" };
                    board.AddChild(ui);
                    ui.AddChild(new Node { Name = "Score" });
                    t.Equal("", board.LabelText(), "a node that is not a Label");
                    ui.GetNode("Score").Free();
                    ui.AddChild(new Label { Name = "Score", Text = "42" });
                    t.Equal("42", board.LabelText(), "the label's text");
                    var gd = (Node)t.Load<GDScript>("res://exports.gd").New();
                    t.Equal(200f, board.SpeedOf(gd), "Variant from Get() converted");
                    gd.Free();
                }

                [GodotTest]
                public static async Task FlashSurvivesRemovalAndFreeing(TestContext t)
                {
                    var kept = new Flasher();
                    var removed = new Flasher();
                    var freed = new Flasher();
                    foreach (var f in new[] { kept, removed, freed })
                    {
                        t.Scratch.AddChild(f);
                        f.Flash();
                    }
                    t.Check(kept.Modulate == Colors.Red, "red at once");
                    await t.ProcessFrames(2);
                    t.Scratch.RemoveChild(removed);
                    freed.Free();
                    await t.Seconds(0.4);
                    t.Check(kept.Modulate == Colors.White, "back to white");
                    t.Check(removed.Modulate == Colors.Red, "a removed node is left alone");
                    removed.Free();
                }

                [GodotTest]
                public static void ExportsMatchTheGDScriptHints(TestContext t)
                {
                    var cs = new ExportShowcase();
                    var gd = (Node)t.Load<GDScript>("res://exports.gd").New();
                    var csRows = Exports(cs);
                    var gdRows = Exports(gd);
                    t.Equal(string.Join("\\n", gdRows), string.Join("\\n", csRows), "same exports, groups and hints");
                    t.Check(csRows.Count == 18, $"all 16 exports and 2 groups ({string.Join(" / ", csRows)})");
                    var arrays = new ArrayExports();
                    var waves = (Node)t.Load<GDScript>("res://waves.gd").New();
                    t.Equal(Exports(waves)[0], Exports(arrays)[0], "typed array hint");
                    t.Check(((string)Property(arrays, "Loot")["hint_string"]).Contains("ItemResource"), "typed resource array");
                    t.Equal("0,10,0.1,suffix:s", (string)Property(arrays, "PatrolPause")["hint_string"], "tooltip example hint");
                    var enums = new EnumExports();
                    t.Equal((long)PropertyHint.Enum, (long)Property(enums, "State")["hint"], "enum is a dropdown");
                    t.Equal((long)PropertyHint.Flags, (long)Property(enums, "Resist")["hint"], "[Flags] enum is a bitmask");
                    foreach (GodotObject o in new GodotObject[] { cs, gd, arrays, waves, enums })
                        o.Free();
                }

                [GodotTest]
                public static void TurretButtonRpcAndIcon(TestContext t)
                {
                    var turret = new Turret();
                    t.Scratch.AddChild(turret);
                    t.Equal((long)PropertyHint.ToolButton, (long)Property(turret, "RebuildButton")["hint"], "tool button hint");
                    turret.RebuildButton.Call();
                    t.Equal(1, turret.Rebuilds, "the button's Callable runs Rebuild");
                    var rpc = turret.GetScript().As<Script>().GetRpcConfig().AsGodotDictionary();
                    var fire = rpc["Fire"].AsGodotDictionary();
                    t.Equal((long)MultiplayerApi.RpcMode.AnyPeer, fire["rpc_mode"].AsInt64(), "any_peer");
                    t.Check(fire["call_local"].AsBool(), "call_local");
                    t.Equal((long)MultiplayerPeer.TransferModeEnum.Reliable, fire["transfer_mode"].AsInt64(), "reliable");
                    var entry = ProjectSettings.GetGlobalClassList().First(c => (string)c["class"] == "Turret");
                    t.Equal("res://icon.svg", (string)entry["icon"], "[Icon] path");
                    t.Check(turret.GetScript().As<Script>().IsTool(), "[Tool]");
                }

                [GodotTest]
                public static void JumpArcRisesAndLands(TestContext t)
                {
                    Vector2[] arc = JumpArcPreview.ArcPoints(-400f, 980f, 200f);
                    t.Equal(31, arc.Length, "31 points");
                    t.Check(arc[0] == Vector2.Zero, "starts at the take-off point");
                    t.Check(Mathf.Abs(arc[30].Y) < 0.01f && Mathf.Abs(arc[30].X - 200f * 800f / 980f) < 0.01f, $"lands level ({arc[30]})");
                    t.Check(Mathf.Abs(arc.Min(p => p.Y) + 400f * 400f / (2f * 980f)) < 0.01f, "apex height v²/2g");
                    t.Equal(0, JumpArcPreview.ArcPoints(400f, 980f, 200f).Length, "no arc for a downward jump");
                    t.Equal(0, JumpArcPreview.ArcPoints(-400f, 0f, 200f).Length, "no arc without gravity");
                    var preview = new JumpArcPreview();
                    t.Scratch.AddChild(preview);
                    preview.Gravity = 500f;
                    t.Equal(500f, preview.Gravity, "setter stores the value");
                }

                [GodotTest]
                public static void TypingExamplesKeepTheirTypes(TestContext t)
                {
                    var typing = new TypingExamples();
                    t.Equal(6, typing.Doubled(), "var infers int");
                    t.Equal(100, TypingExamples.ClampHp(150), "clamped high");
                    t.Equal(0, TypingExamples.ClampHp(-5), "clamped low");
                    t.Equal(0, typing.BestScore("x"), "missing score");
                    t.Equal(0, typing.Hp(), "missing untyped key");
                    typing.Free();
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=7)

    def test_compile_check_still_covers_gdscript_in_a_dotnet_project(self):
        files = {
            "Spinner.cs": csharp_snippet(GDSCRIPT_CS, "## 1. A typed node script"),
            "good.gd": "extends Node\n\nfunc twice(x: int) -> int:\n    return x * 2\n",
            "tests/broken.gd": 'extends Node\n\nfunc f() -> void:\n    var x: int = "no"\n',
        }
        check = ROOT / GDSCRIPT / "assets/check_scripts_compile.gd"
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", str(check))
        self.assertEqual(code, 1, log)
        self.assertIn("scripts checked: 2, broken: 1", log)
        self.assertIn("BROKEN res://tests/broken.gd", log)


NODES = "skills/godot/godot-nodes-scenes"
NODES_CS = NODES + "/references/csharp.md"


def scene(name, root_type="Node2D", script=None):
    """A one-node .tscn, optionally with a C# script on its root."""
    text = "[gd_scene format=3]\n"
    if script:
        text += f'[ext_resource type="Script" path="res://{script}" id="1"]\n'
    text += f'[node name="{name}" type="{root_type}"]\n'
    if script:
        text += 'script = ExtResource("1")\n'
    return text


class CheckerReadsPublishedCSharp(unittest.TestCase):
    """check_godot_project.py on the published C# snippets (Python only, no Godot needed)."""

    def test_literal_load_paths_in_the_snippets_are_checked(self):
        checker = ROOT / NODES / "scripts/check_godot_project.py"
        files = {
            "project.godot": 'config_version=5\n[application]\nrun/main_scene="res://main.tscn"\n',
            "main.tscn": scene("Main"),
            "Spawner.cs": csharp_snippet(NODES_CS, "## 1. Instance a scene"),
            "LevelExit.cs": wrap("LevelExit", csharp_snippet(NODES_CS, "## 4. Change the running scene")),
            "Instancer.cs": wrap("Instancer", csharp_snippet(NODES_CS, "## Loading and instancing")),
            "SceneSaver.cs": wrap("SceneSaver", csharp_snippet(NODES_CS, "## Ownership when saving")),
            "SceneChanger.cs": csharp_snippet(NODES_CS, "## Scene changer with"),
            "LevelLoader.cs": wrap("LevelLoader", csharp_snippet(RESOURCES_CS, "## Threaded (background) loading")),
            "tests/ItemTests.cs": csharp_snippet(RESOURCES_CS, "## 5. Headless check"),
        }
        expected = ["res://bullet.tscn", "res://enemy.tscn", "res://items/sword.tres",
                    "res://levels/big_level.tscn", "res://levels/level_2.tscn"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")

            def missing():
                done = subprocess.run([sys.executable, str(checker), directory, "--json"],
                                      capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                return sorted(re.search(r'"(res://[^"]+)"', issue["message"]).group(1)
                              for issue in json.loads(done.stdout)["warnings"])

            self.assertEqual(missing(), expected)
            for path in expected:
                (root / path[len("res://"):]).parent.mkdir(parents=True, exist_ok=True)
                (root / path[len("res://"):]).write_text(scene("Made"), encoding="utf-8")
            self.assertEqual(missing(), [])


class NodesScenesCSharpExamples(DotnetExampleCase):
    def test_spawning_access_autoload_pause_and_tree_helpers(self):
        autoload = csharp_snippet(NODES_CS, "## Autoloads", language="ini")
        self.assertIn('GameState="*res://autoload/GameState.cs"', autoload)
        files = {
            "Spawner.cs": csharp_snippet(NODES_CS, "## 1. Instance a scene"),
            "Hud.cs": csharp_snippet(NODES_CS, "## 2. Safe node access"),
            "autoload/GameState.cs": csharp_snippet(NODES_CS, "## 3. An autoload singleton"),
            "LevelExit.cs": wrap("LevelExit", csharp_snippet(NODES_CS, "## 4. Change the running scene")),
            "PauseMenu.cs": csharp_snippet(NODES_CS, "## 5. Pause the game"),
            "Instancer.cs": wrap("Instancer", csharp_snippet(NODES_CS, "## Loading and instancing")),
            "SceneSaver.cs": wrap("SceneSaver", csharp_snippet(NODES_CS, "## Ownership when saving")),
            "Remover.cs": wrap("Remover", csharp_snippet(NODES_CS, "## Freeing and validity")),
            "Deferrer.cs": wrap("Deferrer", csharp_snippet(NODES_CS, "## Deferred calls")),
            "Bullet.cs": """\
                using Godot;

                public partial class Bullet : Node2D
                {
                    public Vector2 Direction { get; set; }
                    public Vector2 ReadyPosition { get; private set; }
                    public Vector2 ReadyDirection { get; private set; }

                    public override void _Ready()
                    {
                        ReadyPosition = GlobalPosition;
                        ReadyDirection = Direction;
                    }
                }
            """,
            "bullet.tscn": scene("Bullet", script="Bullet.cs"),
            "enemy.tscn": scene("Enemy"),
            "levels/level_2.tscn": scene("Level2"),
            "tests/Counter.cs": ("using Godot;\n\npublic partial class Counter : Node\n{\n    public int Frames;\n"
                                 "    public override void _Process(double delta) => Frames++;\n}\n"),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class NodesScenesTests
            {
                [GodotTest]
                public static void SpawnKeepsWorldPositionAndReadyState(TestContext t)
                {
                    var transforms = new[] { Transform2D.Identity, new Transform2D(0f, Vector2.One, 0f, new Vector2(100, -30)),
                        new Transform2D(0.7f, new Vector2(2, 0.5f), 0f, new Vector2(100, -30)) };
                    foreach (Transform2D transform in transforms)
                    {
                        var spawner = new Spawner();
                        t.Scratch.AddChild(spawner);
                        spawner.Transform = transform;
                        var target = new Vector2(10, 20);
                        spawner.Shoot(target, Vector2.Left);
                        var bullet = spawner.GetChild<Bullet>(0);
                        t.Check(bullet.GlobalPosition.IsEqualApprox(target), $"world position kept under {transform}");
                        t.Check(bullet.ReadyPosition.IsEqualApprox(target), "_Ready() sees the final position");
                        t.Check(bullet.ReadyDirection == Vector2.Left, "_Ready() sees the direction");
                        spawner.Free();
                    }
                }

                [GodotTest]
                public static void HudFindsPathAndUniqueNodesAndSkipsMissingOnes(TestContext t)
                {
                    var hud = new Hud();
                    var ui = new Control { Name = "UI" };
                    hud.AddChild(ui);
                    ui.AddChild(new Label { Name = "Label" });
                    var deep = new Control { Name = "Deep" };
                    ui.AddChild(deep);
                    var bar = new ProgressBar { Name = "HealthBar" };
                    deep.AddChild(bar);
                    foreach (Node n in new Node[] { ui, deep, bar })
                        n.Owner = hud;
                    bar.UniqueNameInOwner = true;
                    t.Scratch.AddChild(hud);   // _Ready() would log an exception if a lookup failed
                    hud.Update();
                    var maybe = new Node { Name = "Maybe" };
                    hud.AddChild(maybe);
                    var missing = new Node { Name = "Missing" };
                    maybe.AddChild(missing);
                    hud.Update();
                    t.Check(missing.IsQueuedForDeletion(), "an optional node that exists is freed");
                }

                [GodotTest]
                public static void AutoloadIsReachableAndAnnounces(TestContext t)
                {
                    var state = t.Tree.Root.GetNode<GameState>("/root/GameState");
                    int seen = -1;
                    GameState.ScoreChangedEventHandler handler = value => seen = value;
                    state.ScoreChanged += handler;
                    state.AddScore(5);
                    state.ScoreChanged -= handler;
                    t.Equal(5, state.Score, "score");
                    t.Equal(5, seen, "ScoreChanged value");
                }

                [GodotTest]
                public static async Task ChangeSceneToFileSwapsTheCurrentScene(TestContext t)
                {
                    var exit = new LevelExit();
                    t.Scratch.AddChild(exit);
                    exit.GoToLevel2();
                    await t.ProcessFrames(2);
                    t.Equal("Level2", (string)t.Tree.CurrentScene?.Name, "level 2 is the current scene");
                }

                [GodotTest]
                public static async Task PauseMenuRunsWhilePausedAndTimersFollowTheirMode(TestContext t)
                {
                    var counter = new Counter();
                    t.Scratch.AddChild(counter);
                    var menu = new PauseMenu();
                    t.Scratch.AddChild(menu);
                    var nodeTimer = new Timer { OneShot = true };
                    t.Scratch.AddChild(nodeTimer);
                    await t.ProcessFrames(1);
                    menu.TogglePause();
                    t.Check(t.Tree.Paused && menu.Visible && menu.CanProcess() && !counter.CanProcess(), "paused, menu still runs");
                    bool always = false, pausable = false, node = false;
                    t.Tree.CreateTimer(0.1).Timeout += () => always = true;
                    t.Tree.CreateTimer(0.1, processAlways: false).Timeout += () => pausable = true;
                    nodeTimer.Timeout += () => node = true;
                    nodeTimer.Start(0.1);
                    int frozen = counter.Frames;
                    await t.Seconds(0.3);
                    t.Check(counter.Frames == frozen, "pausable nodes stop processing");
                    t.Check(always && !pausable && !node, "only the default SceneTreeTimer counts during the pause");
                    Input.ParseInputEvent(new InputEventAction { Action = "ui_cancel", Pressed = true });
                    await t.ProcessFrames(2);
                    t.Check(!t.Tree.Paused && !menu.Visible, "ui_cancel unpauses");
                    await t.Seconds(0.3);
                    t.Check(pausable && node, "pausable timers resume");
                }

                [GodotTest]
                public static void LoadSaveFreeAndDefer(TestContext t)
                {
                    var instancer = new Instancer();
                    t.Scratch.AddChild(instancer);
                    instancer.SpawnBoth("res://levels/level_2.tscn");
                    t.Equal(2, instancer.GetChildCount(), "fixed and runtime paths instanced");
                    t.Equal("Level2", (string)instancer.GetChild(1).Name, "runtime path");

                    var saver = new SceneSaver();
                    saver.SaveBuiltScene();
                    Node saved = ResourceLoader.Load<PackedScene>("res://generated.tscn", "", ResourceLoader.CacheMode.Ignore).Instantiate();
                    t.Check(saved.GetChildCount() == 1 && saved.GetChild(0) is Sprite2D, "the owned child was saved");
                    saved.Free();
                    saver.Free();

                    var remover = new Remover();
                    t.Scratch.AddChild(remover);
                    var later = new Node2D();
                    remover.AddChild(later);
                    remover.Remove(later);
                    t.Check(GodotObject.IsInstanceValid(later) && !later.Visible, "queued node still valid this frame");
                    var now = new Node();
                    remover.AddChild(now);
                    remover.RemoveNow(now);
                    t.Check(!GodotObject.IsInstanceValid(now), "Free() is immediate");
                }

                [GodotTest]
                public static async Task QueuedAndDeferredWorkLandsNextFrame(TestContext t)
                {
                    var remover = new Remover();
                    t.Scratch.AddChild(remover);
                    var later = new Node2D();
                    remover.AddChild(later);
                    remover.Remove(later);
                    var deferrer = new Deferrer();
                    t.Scratch.AddChild(deferrer);
                    deferrer.SpawnDeferred(new Node());
                    deferrer.SpawnDeferredLambda(new Node());
                    t.Equal(0, deferrer.GetChildCount(), "nothing added yet");
                    await t.ProcessFrames(1);
                    t.Check(!GodotObject.IsInstanceValid(later), "QueueFree() ran at the end of the frame");
                    t.Equal(2, deferrer.GetChildCount(), "both deferred AddChild calls ran");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=7, project_settings=autoload)

    def test_scene_changer_fades_loads_in_background_and_unpauses(self):
        files = {
            "autoload/SceneChanger.cs": csharp_snippet(NODES_CS, "## Scene changer with"),
            "level_b.tscn": scene("LevelB"),
        }
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class SceneChangerTests
            {
                [GodotTest]
                public static async Task FadesLoadsAndUnpauses(TestContext t)
                {
                    var changer = t.Tree.Root.GetNode<SceneChanger>("SceneChanger");
                    var ratios = new List<double>();
                    SceneChanger.ProgressChangedEventHandler record = ratio => ratios.Add(ratio);
                    changer.ProgressChanged += record;
                    t.Tree.Paused = true;
                    await changer.ChangeTo("res://level_b.tscn");
                    changer.ProgressChanged -= record;
                    var fade = changer.GetChild<ColorRect>(0);
                    t.Equal("LevelB", (string)t.Tree.CurrentScene?.Name, "new current scene");
                    t.Check(!t.Tree.Paused, "unpaused");
                    t.Check(ratios.Count > 0 && Mathf.IsEqualApprox(ratios[^1], 1.0), "progress ends at 1");
                    t.Check(Mathf.IsZeroApprox(fade.Modulate.A), "faded back in");
                    t.Equal(Control.MouseFilterEnum.Ignore, fade.MouseFilter, "clicks pass through again");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1,
                        project_settings='[autoload]\nSceneChanger="*res://autoload/SceneChanger.cs"\n')


SIGNALS_CS = "skills/godot/godot-signals-groups/references/csharp.md"
GAME_STATE = csharp_snippet(NODES_CS, "## 3. An autoload singleton")
GAME_STATE_AUTOLOAD = '[autoload]\nGameState="*res://autoload/GameState.cs"\n'
LEVEL_TSCN = """\
[gd_scene format=3]
[ext_resource type="Script" path="res://Level.cs" id="level"]
[ext_resource type="Script" path="res://Coin.cs" id="coin"]
[sub_resource type="CircleShape2D" id="coin_shape"]
radius = 8.0
[node name="Level" type="Node2D"]
script = ExtResource("level")
[node name="Coin" type="Area2D" parent="." groups=["coins"]]
script = ExtResource("coin")
[node name="Shape" type="CollisionShape2D" parent="Coin"]
shape = SubResource("coin_shape")
"""


class SignalsCSharpExamples(DotnetExampleCase):
    def test_skill_patterns(self):
        pattern = "## 1. Emit upward"
        connection = csharp_snippet(SIGNALS_CS, "## Editor connections to C# methods", language="ini")
        menu_scene = ('[gd_scene format=3]\n[ext_resource type="Script" path="res://tests/{script}" id="1"]\n'
                      '[node name="Menu" type="Control"]\nscript = ExtResource("1")\n'
                      '[node name="UI" type="Control" parent="."]\n'
                      '[node name="StartButton" type="Button" parent="UI"]\n')
        files = {
            "Coin.cs": csharp_snippet(SIGNALS_CS, pattern, 0),
            "Level.cs": csharp_snippet(SIGNALS_CS, pattern, 1),
            "autoload/GameState.cs": GAME_STATE,
            "level.tscn": LEVEL_TSCN,
            "DoorPanel.cs": wrap("DoorPanel", csharp_snippet(SIGNALS_CS, "## 2. One-shot and bound")
                                 + "\n    public int Opened;\n    private void OnDoorOpened() => Opened++;\n"),
            "EnemyCommander.cs": wrap("EnemyCommander", csharp_snippet(SIGNALS_CS, "## 3. Groups: broadcast")),
            "tests/SignalTests.cs": csharp_snippet(SIGNALS_CS, "## 4. Headless test"),
            "Health.cs": csharp_snippet(SIGNALS_CS, "## 5. A value that announces", 0),
            "HealthBar.cs": csharp_snippet(SIGNALS_CS, "## 5. A value that announces", 1),
            "tests/Door.cs": "using Godot;\n\npublic partial class Door : Node\n{\n"
                             "    [Signal] public delegate void OpenedEventHandler();\n}\n",
            "tests/Enemy.cs": "using Godot;\n\npublic partial class Enemy : Node\n{\n    public bool Paused;\n"
                              "    public void SetPaused(bool value) => Paused = value;\n}\n",
            "tests/StartMenu.cs": "using Godot;\n\npublic partial class StartMenu : Control\n{\n    public int Starts;\n"
                                  "    public void OnStartPressed() => Starts++;\n}\n",
            "tests/start_menu.tscn": menu_scene.format(script="StartMenu.cs") + connection,
            "tests/snake_menu.tscn": menu_scene.format(script="StartMenu.cs")
                                     + connection.replace('"OnStartPressed"', '"_on_start_pressed"'),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class SignalPatternTests
            {
                [GodotTest]
                public static async Task PlayerPicksUpTheCoinOnce(TestContext t)
                {
                    var state = t.Tree.Root.GetNode<GameState>("GameState");
                    int before = state.Score;
                    Node level = t.Load<PackedScene>("res://level.tscn").Instantiate();
                    t.Scratch.AddChild(level);
                    var coin = level.GetNode<Coin>("Coin");
                    t.Check(coin.HasSignal("Collected") && !coin.HasSignal("collected"), "C# signals keep their C# name");
                    await t.PhysicsFrames(2);
                    var player = new CharacterBody2D();
                    player.AddChild(new CollisionShape2D { Shape = new CircleShape2D { Radius = 8 } });
                    player.AddToGroup("player");
                    level.AddChild(player);
                    await t.PhysicsFrames(5);
                    t.Equal(before + 10, state.Score, "collected once");
                    t.Check(!GodotObject.IsInstanceValid(coin), "the coin freed itself");
                }

                [GodotTest]
                public static void OneShotDoorAndBoundButton(TestContext t)
                {
                    var panel = new DoorPanel();
                    var door = new Door { Name = "Door" };
                    var button = new Button { Name = "RedButton" };
                    panel.AddChild(door);
                    panel.AddChild(button);
                    t.Scratch.AddChild(panel);
                    door.EmitSignal(Door.SignalName.Opened);
                    door.EmitSignal(Door.SignalName.Opened);
                    t.Equal(1, panel.Opened, "one-shot fires once");
                    button.EmitSignal(BaseButton.SignalName.Pressed);
                    button.Reparent(t.Scratch);
                    panel.Free();
                    t.Equal(0, button.GetSignalConnectionList(BaseButton.SignalName.Pressed).Count, "a lambda that captures only this is removed with its node");
                    button.EmitSignal(BaseButton.SignalName.Pressed);
                }

                [GodotTest]
                public static void CallGroupReachesCSharpEnemiesByTheirCSharpName(TestContext t)
                {
                    var a = new Enemy();
                    var b = new Enemy();
                    var plain = new Node();
                    foreach (Node n in new[] { a, b, plain })
                    {
                        t.Scratch.AddChild(n);
                        n.AddToGroup("enemies");
                    }
                    var commander = new EnemyCommander();
                    t.Scratch.AddChild(commander);
                    commander.PauseAllEnemies();
                    t.Check(a.Paused && b.Paused, "both enemies paused; the plain node is skipped");
                    t.Tree.CallGroup("enemies", "set_paused", false);
                    t.Check(a.Paused && b.Paused, "a snake_case name reaches no C# method");
                }

                [GodotTest]
                public static void HealthAnnouncesAndTheBarReadsTheFirstValue(TestContext t)
                {
                    var parent = new Node();
                    var health = new Health { Maximum = 4 };
                    var bar = new HealthBar { Health = health };
                    parent.AddChild(health);
                    parent.AddChild(bar);
                    int changed = 0, depleted = 0, valueChanged = 0;
                    health.Changed += (current, maximum) => changed++;
                    health.Depleted += () => depleted++;
                    bar.ValueChanged += value => valueChanged++;
                    t.Scratch.AddChild(parent);
                    t.Check(bar.MaxValue == 4.0 && bar.Value == 4.0, "bar shows the first value");
                    health.Current -= 1;
                    t.Equal(3.0, bar.Value, "bar follows");
                    health.Current = 3;
                    health.Current = -10;
                    t.Check(health.Current == 0 && bar.Value == 0.0, "clamped to 0");
                    t.Check(changed == 3 && depleted == 1 && valueChanged == 0, $"changed {changed}, depleted {depleted}, value_changed {valueChanged}");
                    parent.RemoveChild(bar);
                    health.Current = 2;
                    t.Equal(0.0, bar.Value, "a bar out of the tree stops listening");
                    parent.AddChild(bar);
                    t.Equal(2.0, bar.Value, "re-entering reads the current value");
                    bar.Free();
                    health.Current = 1;   // would throw ObjectDisposedException without the -=
                }

                [GodotTest]
                public static void EditorConnectionCallsTheCSharpMethodByName(TestContext t)
                {
                    var menu = t.Load<PackedScene>("res://tests/start_menu.tscn").Instantiate<StartMenu>();
                    var snake = t.Load<PackedScene>("res://tests/snake_menu.tscn").Instantiate<StartMenu>();
                    t.Scratch.AddChild(menu);
                    t.Scratch.AddChild(snake);
                    menu.GetNode("UI/StartButton").EmitSignal(BaseButton.SignalName.Pressed);
                    snake.GetNode("UI/StartButton").EmitSignal(BaseButton.SignalName.Pressed);
                    t.Equal(1, menu.Starts, "method=\\"OnStartPressed\\" runs");
                    t.Equal(0, snake.Starts, "method=\\"_on_start_pressed\\" does not");
                }
            }
        """
        # The snake_case connection fails without a single error line, which run_csharp checks.
        log = self.run_csharp(files, tests, expect_passed=6, project_settings=GAME_STATE_AUTOLOAD)
        self.assertEqual(log.count("Pressed the red button"), 1, log)

    def reference_files(self):
        disconnecting = "## Disconnecting safely"
        notification = csharp_snippet(SIGNALS_CS, "## Events with no signal")
        return {
            "WaveSpawner.cs": csharp_snippet(SIGNALS_CS, "## Catalog signals from C#"),
            "CloseGuard.cs": wrap("CloseGuard", notification + "\n    public int Saves;\n"
                                  "    private void SaveGame() { Saves++; GD.Print(\"SAVED\"); }\n"),
            "FlagExamples.cs": csharp_snippet(SIGNALS_CS, "## Connection flags"),
            "Stats.cs": csharp_snippet(SIGNALS_CS, "## Custom signals with typed arguments"),
            "SignalRace.cs": csharp_snippet(SIGNALS_CS, "## Awaiting a signal with a timeout"),
            "Unhooker.cs": wrap("Unhooker", csharp_snippet(SIGNALS_CS, disconnecting, 0)),
            "TimerWatcher.cs": csharp_snippet(SIGNALS_CS, disconnecting, 1),
            "GroupTour.cs": wrap("GroupTour", csharp_snippet(SIGNALS_CS, "## Groups: full API")),
            "autoload/Events.cs": csharp_snippet(SIGNALS_CS, "## Global event bus"),
            "tests/Door.cs": "using Godot;\n\npublic partial class Door : Node\n{\n"
                             "    [Signal] public delegate void OpenedEventHandler();\n}\n",
            "tests/Listener.cs": """\
                using Godot;

                public partial class Listener : Node
                {
                    public int Hits;
                    public int LastLevel = -1;
                    public void OnHit() => Hits++;
                    public void OnPressed() => GetParent();   // touches the engine, like most handlers
                    public void OnOpened() => GetParent();

                    public override void _EnterTree() => GetNode<Events>("/root/Events").LevelCompleted += OnLevelCompleted;
                    public override void _ExitTree() => GetNode<Events>("/root/Events").LevelCompleted -= OnLevelCompleted;
                    private void OnLevelCompleted(int levelId) => LastLevel = levelId + GetChildCount();

                    public void WatchWithLocal(BaseButton button)
                    {
                        string label = "x";
                        button.Pressed += () => GD.Print(label, Name);
                    }
                }
            """,
        }

    def test_reference_patterns(self):
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class SignalReferenceTests
            {
                [GodotTest]
                public static async Task CatalogExamplesTrackWaitAndPause(TestContext t)
                {
                    var spawner = new WaveSpawner();
                    t.Scratch.AddChild(spawner);
                    var a = new Node();
                    var b = new Node();
                    t.Scratch.AddChild(a);
                    t.Scratch.AddChild(b);
                    spawner.Track(a);
                    spawner.Track(b);
                    a.QueueFree();
                    await t.ProcessFrames(1);
                    t.Equal(1, spawner.Alive, "TreeExited fires on QueueFree");
                    var late = new Node();
                    Task wait = spawner.WaitUntilReady(late);
                    t.Check(!wait.IsCompleted, "waits for a node that is not ready");
                    t.Scratch.AddChild(late);
                    await wait;
                    t.Check(late.IsNodeReady(), "resumes on Ready");
                    await spawner.WaitUntilReady(late);
                    spawner.GetWindow().EmitSignal(Window.SignalName.FocusExited);
                    bool paused = t.Tree.Paused;
                    t.Tree.Paused = false;
                    t.Check(paused, "losing focus pauses");
                    StringName finished = AnimationPlayer.SignalName.AnimationFinished;   // inherited constant
                    t.Equal("animation_finished", (string)finished, "engine SignalName constants keep snake_case");
                }

                [GodotTest]
                public static void CloseGuardTakesOverQuitting(TestContext t)
                {
                    var guard = new CloseGuard();
                    t.Scratch.AddChild(guard);
                    t.Check(!t.Tree.AutoAcceptQuit, "AutoAcceptQuit off");
                    guard.Notification((int)Node.NotificationApplicationPaused);
                    t.Equal(0, guard.Saves, "other notifications are ignored");
                    t.Tree.AutoAcceptQuit = true;
                }

                [GodotTest]
                public static async Task FlagsDeferOneShotAndAppendTheSource(TestContext t)
                {
                    var flags = new FlagExamples();
                    var timer = new Timer();
                    var button = new Button();
                    foreach (Node n in new Node[] { flags, timer, button })
                        t.Scratch.AddChild(n);
                    flags.Wire(timer, button);
                    timer.EmitSignal(Timer.SignalName.Timeout);
                    t.Equal(0, flags.Timeouts, "deferred: not yet");
                    timer.EmitSignal(Timer.SignalName.Timeout);
                    await t.ProcessFrames(1);
                    t.Equal(1, flags.Timeouts, "one-shot: once");
                    button.EmitSignal(BaseButton.SignalName.Pressed);
                    t.Check(flags.LastPressed == button, "the emitter is appended");
                }

                [GodotTest]
                public static void StatChangedCarriesOldAndNewValues(TestContext t)
                {
                    var stats = new Stats();
                    t.Scratch.AddChild(stats);
                    var seen = new List<string>();
                    stats.StatChanged += (name, oldValue, newValue) => seen.Add($"{name}:{oldValue}>{newValue}");
                    stats.SetStat("hp", 5);
                    stats.SetStat("hp", 3);
                    stats.EmitSignal(Stats.SignalName.StatChanged, "hp", "oops", 1);
                    t.Equal("hp:0>5|hp:5>3|hp:0>1", string.Join("|", seen), "typed values; a wrong type arrives as 0");
                }

                [GodotTest]
                public static async Task RaceReportsSignalOrTimeout(TestContext t)
                {
                    var race = new SignalRace();
                    var door = new Door();
                    t.Scratch.AddChild(race);
                    t.Scratch.AddChild(door);
                    Task<bool> won = race.AwaitSignalOrTimeout(door, Door.SignalName.Opened, 0.5);
                    Task<bool> overlapping = race.AwaitSignalOrTimeout(door, Door.SignalName.Opened, 0.5);
                    await t.ProcessFrames(2);
                    door.EmitSignal(Door.SignalName.Opened);
                    t.Check(await won && await overlapping, "the signal wins both overlapping races");
                    Task<bool> lost = race.AwaitSignalOrTimeout(door, Door.SignalName.Opened, 0.2);
                    t.Check(!await lost, "the timer wins when nothing fires");
                    door.EmitSignal(Door.SignalName.Opened);   // the loser fires late, harmlessly
                    await t.Seconds(0.6);                       // so do the earlier timers
                }

                [GodotTest]
                public static void DisconnectingByCallableAndByDelegate(TestContext t)
                {
                    var timer = new Timer();
                    var listener = new Listener();
                    var unhooker = new Unhooker();
                    foreach (Node n in new Node[] { timer, listener, unhooker })
                        t.Scratch.AddChild(n);
                    var callable = Callable.From(listener.OnHit);
                    timer.Connect(Timer.SignalName.Timeout, callable);
                    unhooker.StopListening(timer, callable);
                    unhooker.StopListening(timer, callable);   // a second call finds nothing and logs nothing
                    timer.EmitSignal(Timer.SignalName.Timeout);
                    t.Equal(0, listener.Hits, "disconnected");
                    var watcher = new TimerWatcher { Timer = timer };
                    t.Scratch.AddChild(watcher);
                    timer.EmitSignal(Timer.SignalName.Timeout);
                    t.Equal(1, watcher.Ticks, "the stored lambda runs");
                    watcher.Free();
                    timer.EmitSignal(Timer.SignalName.Timeout);
                    t.Equal(1, watcher.Ticks, "the -= in _ExitTree removed the lambda");   // a C# field stays readable
                }

                [GodotTest]
                public static void GroupApiTourActsOnTheWholeGroup(TestContext t)
                {
                    var tour = new GroupTour();
                    var a = new Node2D();
                    var b = new Node2D();
                    t.Scratch.AddChild(tour);
                    foreach (Node2D n in new[] { a, b })
                    {
                        t.Scratch.AddChild(n);
                        n.AddToGroup("enemies");
                    }
                    tour.GroupApiTour();
                    t.Check(!a.Visible && !b.Visible, "CallGroup with an engine method");
                    t.Check(a.Modulate == Colors.Red && b.Modulate == Colors.Red, "SetGroup");
                    t.Check(!tour.IsInGroup("saveable"), "left the group again");
                }

                [GodotTest]
                public static void EventBusListenerUnsubscribesOnExit(TestContext t)
                {
                    var events = t.Tree.Root.GetNode<Events>("Events");
                    var listener = new Listener();
                    t.Scratch.AddChild(listener);
                    events.EmitSignal(Events.SignalName.LevelCompleted, 3);
                    t.Equal(3, listener.LastLevel, "received");
                    listener.Free();
                    events.EmitSignal(Events.SignalName.LevelCompleted, 4);   // no handler left to throw
                }

                [GodotTest]
                public static void PlusEqualsOnScriptAndEngineSignals(TestContext t)
                {
                    var door = new Door();
                    var listener = new Listener();
                    t.Scratch.AddChild(door);
                    t.Scratch.AddChild(listener);
                    int calls = 0;
                    Door.OpenedEventHandler count = () => calls++;
                    door.Opened += count;
                    door.Opened += count;
                    door.Opened += listener.OnOpened;
                    t.Equal(1, door.GetSignalConnectionList(Door.SignalName.Opened).Count, "one Godot connection for three handlers");
                    door.EmitSignal(Door.SignalName.Opened);
                    t.Equal(2, calls, "a second += runs twice");
                    door.Opened -= count;
                    door.Opened -= count;
                    door.Opened -= count;   // silent no-op on a [Signal] event
                    door.Opened -= listener.OnOpened;
                    var button = new Button();
                    t.Scratch.AddChild(button);
                    var other = new Listener();
                    t.Scratch.AddChild(other);
                    button.Pressed += other.OnPressed;
                    t.Check(button.IsConnected(BaseButton.SignalName.Pressed, Callable.From(other.OnPressed)), "engine += is a Godot connection");
                    other.Free();
                    t.Equal(0, button.GetSignalConnectionList(BaseButton.SignalName.Pressed).Count, "removed with the freed listener");
                }
            }
        """
        files = self.reference_files()
        self.run_csharp(files, tests, expect_passed=9,
                        project_settings='[autoload]\nEvents="*res://autoload/Events.cs"\n')

    def test_handler_lifetime_traps_log_errors(self):
        """The C# gotchas that print errors: duplicate and missing engine connections, freed handlers."""
        tests = """\
            using Godot;

            public class LifetimeTrapTests
            {
                [GodotTest]
                public static void TrapsLogTheDocumentedErrors(TestContext t)
                {
                    var button = new Button();
                    var door = new Door();
                    var keep = new Listener();
                    t.Scratch.AddChild(button);
                    t.Scratch.AddChild(door);
                    t.Scratch.AddChild(keep);
                    button.Pressed += keep.OnHit;
                    button.Pressed += keep.OnHit;
                    button.EmitSignal(BaseButton.SignalName.Pressed);
                    t.Equal(1, keep.Hits, "the duplicate engine connection is refused");
                    button.Pressed -= keep.OnHit;
                    button.Pressed -= keep.OnHit;
                    var scripted = new Listener();
                    var local = new Listener();
                    t.Scratch.AddChild(scripted);
                    t.Scratch.AddChild(local);
                    door.Opened += scripted.OnOpened;
                    local.WatchWithLocal(button);
                    scripted.Free();
                    local.Free();
                    door.EmitSignal(Door.SignalName.Opened);
                    button.EmitSignal(BaseButton.SignalName.Pressed);
                    t.Check(true, "emitted after freeing both listeners");
                }
            }
        """
        files = self.reference_files()
        log = self.run_csharp(files, tests, expect_passed=1, project_settings='[autoload]\nEvents="*res://autoload/Events.cs"\n',
                              allowed_errors=r"already connected|nonexistent connection|ObjectDisposedException")
        # stdout and stderr arrive one after the other, so count the messages instead of placing them.
        self.assertEqual(log.count("Signal 'pressed' is already connected to given callable 'Delegate::Invoke'"), 1, log)
        self.assertEqual(log.count("Attempt to disconnect a nonexistent connection"), 1, log)
        self.assertEqual(log.count("ERROR: System.ObjectDisposedException"), 2, log)

    def test_close_request_saves_then_quits(self):
        files = self.reference_files()
        files["main.tscn"] = ('[gd_scene format=3]\n[ext_resource type="Script" path="res://CloseGuard.cs" id="1"]\n'
                              '[ext_resource type="Script" path="res://tests/CloseDriver.cs" id="2"]\n'
                              '[node name="Main" type="Node"]\nscript = ExtResource("1")\n'
                              '[node name="Driver" type="Node" parent="."]\nscript = ExtResource("2")\n')
        files["tests/CloseDriver.cs"] = """\
            using Godot;

            public partial class CloseDriver : Node
            {
                private int _frames;

                public override void _Process(double delta)
                {
                    _frames++;
                    if (_frames == 3)
                        GetTree().Root.PropagateNotification((int)NotificationWMCloseRequest);
                    if (_frames == 30)
                        GD.Print("STILL RUNNING");
                }
            }
        """
        settings = '[application]\nrun/main_scene="res://main.tscn"\n[autoload]\nEvents="*res://autoload/Events.cs"\n'
        with self.dotnet_project(files, settings) as project:
            code, log = project.godot("--quit-after", "600")
        self.assertEqual(code, 0, log)
        self.assert_clean(log)
        self.assertIn("SAVED", log)
        self.assertNotIn("STILL RUNNING", log)

    def test_built_in_signal_catalog_claims_through_csharp_events(self):
        """The ordering and "never emitted" claims of built-in-signals.md, using the C# event names."""
        files = {"tests/CoinPurse.cs": "using Godot;\n\npublic partial class CoinPurse : Resource\n{\n"
                                       "    [Export] public int Coins { get; set; }\n}\n"}
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class CatalogClaimTests
            {
                [GodotTest]
                public static async Task CatalogClaimsHold(TestContext t)
                {
                    var order = new List<string>();
                    var parent = new Node();
                    var child = new Node();
                    parent.AddChild(child);
                    parent.TreeEntered += () => order.Add("parent_entered");
                    child.TreeEntered += () => order.Add("child_entered");
                    child.Ready += () => order.Add("child_ready");
                    parent.Ready += () => order.Add("parent_ready");
                    t.Scratch.AddChild(parent);
                    t.Equal("parent_entered,child_entered,child_ready,parent_ready", string.Join(",", order), "first entry");
                    var exits = new List<bool>();
                    parent.TreeExiting += () => exits.Add(parent.IsInsideTree());
                    parent.TreeExited += () => exits.Add(parent.IsInsideTree());
                    parent.QueueFree();
                    await t.ProcessFrames(1);
                    t.Equal("True,False", string.Join(",", exits), "TreeExiting still inside, TreeExited outside");

                    var count = new Dictionary<string, int>();
                    void Hit(string key) => count[key] = count.GetValueOrDefault(key) + 1;
                    int Seen(string key) => count.GetValueOrDefault(key);
                    var outer = new Node2D();
                    var inner = new Node2D();
                    outer.AddChild(inner);
                    t.Scratch.AddChild(outer);
                    inner.VisibilityChanged += () => Hit("visibility");
                    outer.Visible = false;
                    t.Equal(1, Seen("visibility"), "inherited visibility change");

                    var purse = new CoinPurse();
                    purse.Changed += () => Hit("custom");
                    purse.Coins = 5;
                    var curve = new Curve();
                    curve.Changed += () => Hit("curve");
                    curve.AddPoint(new Vector2(0.5f, 0.5f));
                    t.Check(Seen("custom") == 0 && Seen("curve") > 0, "exported fields stay silent, a Curve announces edits");

                    var frames = new SpriteFrames();
                    var texture = ImageTexture.CreateFromImage(Image.CreateEmpty(2, 2, false, Image.Format.Rgba8));
                    frames.AddAnimation("once");
                    foreach (string clip in new[] { "default", "once" })
                    {
                        frames.AddFrame(clip, texture);
                        frames.AddFrame(clip, texture);
                        frames.SetAnimationSpeed(clip, 20.0);
                    }
                    frames.SetAnimationLoop("default", true);
                    frames.SetAnimationLoop("once", false);
                    var sprite = new AnimatedSprite2D { SpriteFrames = frames };
                    t.Scratch.AddChild(sprite);
                    sprite.AnimationFinished += () => Hit("sprite_finished");
                    sprite.AnimationLooped += () => Hit("sprite_looped");
                    sprite.Play("default");
                    Tween tween = sprite.CreateTween().SetLoops();
                    tween.TweenInterval(0.05);
                    tween.Finished += () => Hit("tween_finished");
                    tween.LoopFinished += loop => Hit("tween_loops");
                    await t.Seconds(0.4);
                    tween.Kill();
                    t.Check(Seen("sprite_finished") == 0 && Seen("sprite_looped") > 0, "a looping sprite never finishes");
                    t.Check(Seen("tween_finished") == 0 && Seen("tween_loops") > 0, "an endless tween never finishes");
                    sprite.Play("once");
                    await t.Seconds(0.4);
                    t.Equal(1, Seen("sprite_finished"), "a one-shot animation finishes");

                    var wav = new AudioStreamWav { Format = AudioStreamWav.FormatEnum.Format16Bits, MixRate = 22050, Data = new byte[22050] };
                    var player = new AudioStreamPlayer { Stream = wav };
                    t.Scratch.AddChild(player);
                    player.Finished += () => Hit("audio");
                    player.Play();
                    await t.Seconds(0.05);
                    player.Stop();
                    await t.Seconds(0.6);
                    t.Equal(0, Seen("audio"), "Stop() does not emit Finished");

                    var slider = new HSlider();
                    t.Scratch.AddChild(slider);
                    slider.ValueChanged += value => Hit("value");
                    slider.Value = 30;
                    slider.SetValueNoSignal(40);
                    var button = new Button { ToggleMode = true };
                    t.Scratch.AddChild(button);
                    button.Pressed += () => Hit("pressed");
                    button.Toggled += on => Hit("toggled");
                    button.ButtonPressed = true;
                    button.SetPressedNoSignal(false);
                    t.Check(Seen("value") == 1 && Seen("pressed") == 0 && Seen("toggled") == 1, "code changes emit only ValueChanged and Toggled");
                    var sub = new SubViewport();
                    t.Check(t.Tree.Root.PhysicsObjectPicking && !sub.PhysicsObjectPicking, "picking is on for the root only");
                    sub.Free();
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1)


TESTING_CS = "skills/godot/godot-gdscript-headless-testing/references/csharp.md"


class HeadlessTestingCSharpExamples(DotnetExampleCase):
    def test_patterns_pass_and_the_ci_greps_accept_the_log(self):
        files = {
            "tests/BasicTests.cs": csharp_snippet(TESTING_CS, "## 1. Minimal SceneTree test runner"),
            "tests/TimerTests.cs": csharp_snippet(TESTING_CS, "## 2. Tests that need a frame"),
            "icon.svg": ICON,
        }
        log = self.run_csharp(files, expect_passed=3)
        ci = csharp_snippet(TESTING_CS, "## 3. CI step", language="yaml")
        self.assertLess(ci.index("dotnet build"), ci.index("--import"), "build before import")
        error_scan = re.search(r"grep -E '([^']+)' import\.log test\.log", ci).group(1)
        completion = re.search(r"grep -Eq '([^']+)' test\.log", ci).group(1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.log"
            path.write_text(log, encoding="utf-8")
            self.assertEqual(subprocess.run(["grep", "-Eq", completion, str(path)]).returncode, 0, log)
            self.assertEqual(subprocess.run(["grep", "-Eq", error_scan, str(path)]).returncode, 1, log)
            path.write_text(log.replace("Results: 3 passed, 0 failed", "Results: 2 passed, 1 failed")
                            + "ERROR: System.NullReferenceException\n", encoding="utf-8")
            self.assertEqual(subprocess.run(["grep", "-Eq", completion, str(path)]).returncode, 1)
            self.assertEqual(subprocess.run(["grep", "-Eq", error_scan, str(path)]).returncode, 0)


class ResourcesCSharpExamples(DotnetExampleCase):
    def files(self):
        settings = "## 3. Settings in the resource"
        loader_hooks = ("\n    public float LastRatio = -1f;\n    public Resource Loaded;\n"
                        "    private void UpdateBar(float ratio) => LastRatio = ratio;\n"
                        "    private void OnLoaded(Resource resource) => Loaded = resource;\n")
        return {
            "items/ItemResource.cs": csharp_snippet(RESOURCES_CS, "## 1. A custom data resource"),
            "items/sword.tres": csharp_snippet(RESOURCES_CS, "## 2. The same item", language="ini"),
            "enemies/EnemyStats.cs": csharp_snippet(RESOURCES_CS, settings, 0),
            "enemies/Enemy.cs": csharp_snippet(RESOURCES_CS, settings, 1),
            "ItemShop.cs": wrap("ItemShop", csharp_snippet(RESOURCES_CS, "## 4. Duplicate before mutating")),
            "tests/ItemTests.cs": csharp_snippet(RESOURCES_CS, "## 5. Headless check"),
            "LevelLoader.cs": wrap("LevelLoader", csharp_snippet(RESOURCES_CS, "## Threaded (background) loading")
                                   + loader_hooks),
            "levels/big_level.tscn": scene("BigLevel"),
            "ApiTour.cs": wrap("ApiTour", csharp_snippet(RESOURCES_CS, "## Common API")),
        }

    def test_patterns(self):
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class ResourcePatternTests
            {
                [GodotTest]
                public static void SwordTresUsesTheCSharpNames(TestContext t)
                {
                    var sword = t.Load<ItemResource>("res://items/sword.tres");
                    t.Equal("sword", (string)sword.Id, "Id");
                    t.Equal("Sword", sword.DisplayName, "DisplayName");
                    t.Check(sword.MaxStack == 1 && sword.Value == 50, "MaxStack and Value");
                    t.Check(sword.Description == "" && sword.Icon == null, "fields left out keep their defaults");
                    t.Check(FileAccess.FileExists("res://items/ItemResource.cs.uid"), "C# scripts get a .uid sidecar");
                    var stored = new System.Collections.Generic.HashSet<string>();
                    foreach (var p in sword.GetPropertyList())
                        if ((((PropertyUsageFlags)(long)p["usage"]) & PropertyUsageFlags.Storage) != 0)
                            stored.Add((string)p["name"]);
                    foreach (string name in new[] { "Id", "DisplayName", "Description", "Icon", "MaxStack", "Value" })
                        t.Check(stored.Contains(name), $"{name} is exported, so saving keeps it");
                }

                [GodotTest]
                public static void SharedStatsKeepHealthOnEachNode(TestContext t)
                {
                    var stats = new EnemyStats { MaxHealth = 3, Tint = Colors.Green };
                    var a = new Enemy { Stats = stats };
                    var b = new Enemy { Stats = stats };
                    t.Scratch.AddChild(a);
                    t.Scratch.AddChild(b);
                    a.TakeDamage(2);
                    t.Check(a.Health == 1 && b.Health == 3 && stats.MaxHealth == 3, "health lives on each node");
                    a.TakeDamage(5);
                    t.Equal(0, a.Health, "never below zero");
                    t.Check(a.Modulate == Colors.Green, "tint from the shared settings");
                }

                [GodotTest]
                public static void UniqueCopyAndDeepDuplicates(TestContext t)
                {
                    var shop = new ItemShop();
                    var sword = t.Load<ItemResource>("res://items/sword.tres");
                    ItemResource copy = shop.GiveUniqueCopy(sword);
                    t.Check(copy != sword && copy.Value == 55 && sword.Value == 50, "the template keeps its value");
                    var icon = new PlaceholderTexture2D();
                    icon.TakeOverPath("res://tests/icon_saved_elsewhere.tres");   // as if saved in its own file
                    var item = new ItemResource { Icon = icon };
                    t.Check(((ItemResource)item.Duplicate(true)).Icon == icon, "Duplicate(true) shares a saved sub-resource");
                    t.Check(((ItemResource)item.DuplicateDeep(Resource.DeepDuplicateMode.All)).Icon != icon, "DuplicateDeep(All) copies it");
                    shop.Free();
                }

                [GodotTest]
                public static async Task ThreadedLoadReportsAndHandsOverTheScene(TestContext t)
                {
                    var loader = new LevelLoader();
                    loader.BeginLoad();
                    t.Scratch.AddChild(loader);
                    for (int i = 0; i < 120 && loader.Loaded == null; i++)
                        await t.ProcessFrames(1);
                    t.Check(loader.Loaded is PackedScene, "the loaded scene arrives");
                    t.Check(!loader.IsProcessing(), "polling stops");
                    t.Equal(ResourceLoader.ThreadLoadStatus.InvalidResource,
                        ResourceLoader.LoadThreadedGetStatus("res://levels/big_level.tscn"), "the request is over");
                }
            }
        """
        self.run_csharp(self.files(), tests, expect_passed=5)

    def test_csharp_gotchas(self):
        files = self.files()
        del files["tests/ItemTests.cs"]   # covered by test_patterns
        files.update({
            "tests/snake.tres": ('[gd_resource type="Resource" format=3]\n'
                                 '[ext_resource type="Script" path="res://items/ItemResource.cs" id="1"]\n'
                                 '[resource]\nscript = ExtResource("1")\ndisplay_name = "Snake"\nvalue = 7\n'),
            "tests/item.gd": "extends Resource\n@export var value := 0\n",
            "tests/gd_item.tres": ('[gd_resource type="Resource" format=3]\n'
                                   '[ext_resource type="Script" path="res://tests/item.gd" id="1"]\n'
                                   '[resource]\nscript = ExtResource("1")\nvalue = 3\n'),
            "tests/Stubborn.cs": ("using Godot;\n\npublic partial class Stubborn : Resource\n{\n"
                                  "    public Stubborn(int value) { }\n}\n"),
            "tests/stubborn.tres": ('[gd_resource type="Resource" format=3]\n'
                                    '[ext_resource type="Script" path="res://tests/Stubborn.cs" id="1"]\n'
                                    '[resource]\nscript = ExtResource("1")\n'),
            "tests/Loose.cs": "using Godot;\n\npublic partial class Loose : Resource\n{\n}\n",
            "tests/Unsaved.cs": ("using Godot;\n\npublic partial class Unsaved : Resource\n{\n"
                                 "    [Export] public int Kept { get; set; }\n    public int Dropped { get; set; }\n}\n"),
            "tests/unsaved.tres": ('[gd_resource type="Resource" format=3]\n'
                                   '[ext_resource type="Script" path="res://tests/Unsaved.cs" id="1"]\n'
                                   '[resource]\nscript = ExtResource("1")\nKept = 4\nDropped = 5\n'),
            "tests/LooseHolder.cs": ("using Godot;\n\npublic partial class LooseHolder : Node\n{\n"
                                     "    [Export] public Loose Data { get; set; }\n    [Export] public ItemResource Item { get; set; }\n}\n"),
        })
        tests = """\
            using System;
            using System.Linq;
            using System.Threading.Tasks;
            using Godot;

            public class ResourceGotchaTests
            {
                [GodotTest]
                public static async Task CSharpTrapsBehaveAsDocumented(TestContext t)
                {
                    var snake = (ItemResource)GD.Load("res://tests/snake.tres");
                    t.Check(snake.DisplayName == "Item" && snake.Value == 0, "GDScript spellings are ignored");
                    Exception cast = null;
                    try { GD.Load<ItemResource>("res://tests/gd_item.tres"); } catch (InvalidCastException e) { cast = e; }
                    t.Check(cast != null, "GD.Load<T> throws for another class");
                    t.Check(GD.Load("res://tests/gd_item.tres") as ItemResource == null, "as gives null");
                    Resource stubborn = GD.Load("res://tests/stubborn.tres");
                    t.Check(stubborn != null && stubborn is not Stubborn, "no parameterless constructor: a plain Resource");
                    var holder = new LooseHolder();
                    string Hint(string name) => (string)holder.GetPropertyList().First(p => (string)p["name"] == name)["hint_string"];
                    t.Equal("Resource", Hint("Data"), "without [GlobalClass] the export takes any Resource");
                    t.Equal("ItemResource", Hint("Item"), "with [GlobalClass] it takes the class");
                    holder.Free();
                    var unsaved = (Unsaved)GD.Load("res://tests/unsaved.tres");
                    t.Check(unsaved.Kept == 4 && unsaved.Dropped == 5, "a public property without [Export] still loads");
                    ResourceSaver.Save(unsaved, "user://unsaved_copy.tres");
                    string saved = FileAccess.GetFileAsString("user://unsaved_copy.tres");
                    t.Check(saved.Contains("Kept = 4") && !saved.Contains("Dropped"), "but saving drops it");
                    var idle = new LevelLoader();
                    t.Scratch.AddChild(idle);
                    await t.ProcessFrames(2);
                    t.Check(!idle.IsProcessing() && idle.Loaded == null, "no request before the first frame: polling stops");
                }
            }
        """
        log = self.run_csharp(files, tests, expect_passed=1,
                              allowed_errors=r"parameterless constructor|Load failed")
        self.assertIn("MissingMemberException: Cannot create script instance. The class 'Stubborn' does not define "
                      "a parameterless constructor", log)
        self.assertIn("Load failed", log)
