"""C# version of godot-telemetry: the autoload (Telemetry.cs and its two helpers), the patterns in
references/csharp.md, and logs from a played C# session read by the analyzer."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet

SKILL = ROOT / "skills/godot/godot-telemetry"
CS = "skills/godot/godot-telemetry/references/csharp.md"
ANALYZER = SKILL / "scripts/analyze_telemetry.py"
SETTINGS = ('[autoload]\nTelemetry="*res://Telemetry.cs"\n'
            "[telemetry]\nrequire_consent.editor=false\nperf_window_s=0.5\nhesitation_s=0.2\n")


def autoload_files():
    return {name: (SKILL / "assets" / name).read_text(encoding="utf-8")
            for name in ("Telemetry.cs", "TelemetryFrameStats.cs", "TelemetryErrorLogger.cs")}


INTERNALS = """\
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

public class TelemetryInternalsTests
{
    private static Telemetry T => Telemetry.Instance;

    private static List<JsonElement> ReadEvents()
    {
        T.Flush();
        var events = new List<JsonElement>();
        foreach (string line in System.IO.File.ReadAllLines(ProjectSettings.GlobalizePath(T.FilePath)))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            events.Add(document.RootElement.Clone());
        }
        return events;
    }

    private static List<JsonElement> Named(string name, string level = null) => ReadEvents()
        .Where(e => e.GetProperty("event").GetString() == name
            && (level == null || e.GetProperty("level").ToString() == level)).ToList();

    private static JsonElement Last(string name) => Named(name).Last();

    private static string[] JsonlFiles() =>
        System.IO.Directory.GetFiles(ProjectSettings.GlobalizePath(T.Directory), "*.jsonl");

    private static void Restart(Action change = null)
    {
        T.EndSession("test");
        change?.Invoke();
        T.StartSession();
    }

    [GodotTest]
    public static void SessionStartAndEnvelope(TestContext t)
    {
        t.Check(T.IsRecording, "require_consent.editor=false lets editor runs record");
        JsonElement start = ReadEvents()[0];
        t.Equal("v,event,seq,session,run,build,ts,t_ms,game_ms,level,data",
            string.Join(",", start.EnumerateObject().Select(p => p.Name)), "envelope keys in order");
        t.Equal("session_start", start.GetProperty("event").GetString(), "first line");
        t.Equal(1, start.GetProperty("v").GetInt32(), "schema version");
        t.Equal(0, start.GetProperty("seq").GetInt32(), "seq starts at 0");
        t.Equal(T.SessionId, start.GetProperty("session").GetString(), "session id");
        t.Check(T.SessionId.Length == 32 && T.SessionId.All(Uri.IsHexDigit), "32 hex characters");
        t.Equal("dev", start.GetProperty("build").GetString(), "build without application/config/version");
        t.Equal("Telemetry.cs/1", start.GetProperty("data").GetProperty("writer").GetString(), "writer");
        t.Check(start.GetProperty("ts").GetString().EndsWith('Z'), "UTC timestamp");
        t.Check(T.FilePath.EndsWith($"_{T.SessionId[..8]}.jsonl"), "file named after the session");
    }

    [GodotTest]
    public static void ValuesBecomeJson(TestContext t)
    {
        T.Track("custom_values", new GodotDictionary
        {
            ["vec"] = new Vector2(1.5f, 2f), ["cell"] = new Vector3I(1, 2, 3), ["nan"] = double.NaN,
            ["inf"] = double.PositiveInfinity, ["name"] = new StringName("slime"),
            ["packed"] = new int[] { 1, 2 }, ["nested"] = new GodotDictionary { ["v"] = new Vector2(0, 1) },
            ["text"] = "é\\"\\n",
        });
        JsonElement data = Last("custom_values").GetProperty("data");
        t.Equal("[1.5,2]", data.GetProperty("vec").GetRawText(), "Vector2 as an array");
        t.Equal("[1,2,3]", data.GetProperty("cell").GetRawText(), "Vector3I as an array");
        t.Equal(JsonValueKind.Null, data.GetProperty("nan").ValueKind, "NaN as null");
        t.Equal(JsonValueKind.Null, data.GetProperty("inf").ValueKind, "infinity as null");
        t.Equal("slime", data.GetProperty("name").GetString(), "StringName as a string");
        t.Equal("[1,2]", data.GetProperty("packed").GetRawText(), "packed array as an array");
        t.Equal("[0,1]", data.GetProperty("nested").GetProperty("v").GetRawText(), "nested values converted");
        t.Equal("é\\"\\n", data.GetProperty("text").GetString(), "text round-trips");
        string raw = System.IO.File.ReadAllText(ProjectSettings.GlobalizePath(T.FilePath));
        t.Check(raw.Contains("\\"text\\":\\"é"), "é written as is, like JSON.stringify");
    }

    [GodotTest]
    public static void DetailLevelFiltersEvents(TestContext t)
    {
        int before = Named("economy").Count;
        T.DetailLevel = Telemetry.Detail.Core;
        t.Check(!T.Track("economy_probe"), "standard event refused at core detail");
        T.Economy("coins", 1, 1, "probe");
        t.Check(T.Track("core_probe", null, Telemetry.Detail.Core), "core event recorded");
        T.DetailLevel = Telemetry.Detail.Standard;
        t.Equal(before, Named("economy").Count, "no economy line at core detail");
        t.Check(!T.Track("verbose_probe", null, Telemetry.Detail.Verbose), "verbose refused at standard");
    }

    [GodotTest]
    public static void SampledOutSessionsRecordNothing(TestContext t)
    {
        int files = JsonlFiles().Length;
        Restart(() => T.SampleRate = 0.0);
        t.Check(!T.IsRecording, "rate 0 keeps no session");
        t.Check(!T.Track("probe", null, Telemetry.Detail.Core), "Track refuses");
        t.Equal(files, JsonlFiles().Length, "no new file");
        Restart(() => T.SampleRate = 1.0);
        t.Check(T.IsRecording, "recording again");
    }

    [GodotTest]
    public static void ConsentToggleOptsOutAndBackIn(TestContext t)
    {
        var toggle = new ConsentToggle();
        t.Scratch.AddChild(toggle);
        t.Check(!toggle.ButtonPressed, "unknown consent shows unticked");
        toggle.ButtonPressed = true;
        t.Equal("granted", T.ConsentState, "ticking grants");
        toggle.ButtonPressed = false;
        t.Equal("denied", T.ConsentState, "unticking denies");
        t.Check(!T.IsRecording, "opting out stops at once");
        t.Equal(0, JsonlFiles().Length, "opting out deletes the logs");
        T.StartSession();
        t.Check(!T.IsRecording, "a refusal wins over require_consent=false");
        var config = new ConfigFile();
        config.Load(T.Directory.PathJoin("consent.cfg"));
        t.Equal("denied", config.GetValue("telemetry", "consent").AsString(), "choice is saved");
        toggle.ButtonPressed = true;
        t.Check(T.IsRecording, "opting back in starts a session");
        t.Equal("session_start", ReadEvents()[0].GetProperty("event").GetString(), "fresh file");
    }

    [GodotTest]
    public static void LevelsCountAttemptsRestartsAndQuits(TestContext t)
    {
        T.StartLevel("lv_a");
        T.StartLevel("lv_a");
        T.StartLevel("lv_b");
        T.EndLevel("complete", new GodotDictionary { ["score"] = 7, ["result"] = "hacked" });
        var ends = Named("level_end").Where(e => e.GetProperty("level").ToString() is "lv_a" or "lv_b").ToList();
        t.Equal("restart,quit,complete", string.Join(",", ends.Select(e => e.GetProperty("data").GetProperty("result").GetString())), "results");
        t.Equal("1,2,1", string.Join(",", ends.Select(e => e.GetProperty("data").GetProperty("attempt").GetInt32())), "attempts per level");
        t.Equal(7, ends[2].GetProperty("data").GetProperty("score").GetInt32(), "extra field kept");
        t.Equal("", T.LevelId, "no level after EndLevel");
        t.Equal("lv_b", ends[2].GetProperty("level").GetString(), "level_end carries the level it ends");
    }

    [GodotTest]
    public static async Task DeathHasCheckpointContext(TestContext t)
    {
        T.StartLevel("lv_death");
        T.Death("fall");
        await t.Seconds(0.1);
        T.Checkpoint("cp_1");
        T.Death("enemy:bat", new Vector3(1.04f, 2.06f, -3f), new GodotDictionary { ["cause"] = "overwritten?", ["enemy_hp"] = 3 });
        T.EndLevel("fail");
        List<JsonElement> deaths = Named("death", "lv_death");
        t.Equal(JsonValueKind.Null, deaths[0].GetProperty("data").GetProperty("checkpoint").ValueKind, "no checkpoint yet");
        t.Check(!deaths[0].GetProperty("data").TryGetProperty("pos", out _), "no position given");
        JsonElement bat = deaths[1].GetProperty("data");
        t.Equal("cp_1", bat.GetProperty("checkpoint").GetString(), "last checkpoint");
        t.Equal("enemy:bat", bat.GetProperty("cause").GetString(), "game extras never replace core fields");
        t.Equal("[1,2.1,-3]", bat.GetProperty("pos").GetRawText(), "Vector3 rounded to 0.1");
        t.Check(bat.GetProperty("since_checkpoint_ms").GetInt64() < bat.GetProperty("level_ms").GetInt64(), "time since checkpoint");
        t.Equal(2, Last("level_end").GetProperty("data").GetProperty("deaths").GetInt32(), "deaths counted in the attempt");
    }

    [GodotTest]
    public static void FrameStatsPercentilesHistogramAndHitches(TestContext t)
    {
        var stats = new TelemetryFrameStats();
        for (int ms = 1; ms <= 100; ms++)
            stats.Add(ms);
        GodotDictionary window = stats.Take();
        t.Equal(100, window["frames"].AsInt32(), "frames");
        t.Equal(50.0, window["ft_p50"].AsDouble(), "p50 nearest rank");
        t.Equal(95.0, window["ft_p95"].AsDouble(), "p95");
        t.Equal(99.0, window["ft_p99"].AsDouble(), "p99");
        t.Equal(100.0, window["ft_max"].AsDouble(), "max");
        t.Equal(100.0, window["ft_worst1"].AsDouble(), "worst 1% of 100 frames is one frame");
        t.Equal(51, window["hitches"].AsInt32(), "frames >= 50 ms");
        t.Equal("8,3,5,4,5,8,17,16,34,0,0,0", string.Join(",", window["hist"].AsGodotArray().Select(v => v.AsInt32())), "histogram on the fixed edges");
        t.Equal(0, stats.Count, "Take() resets");
    }

    [GodotTest]
    public static async Task PerfWindowsFollowTheLevel(TestContext t)
    {
        T.StartLevel("lv_perf");
        await t.Seconds(0.8);
        T.EndLevel("complete");
        List<JsonElement> perf = Named("perf", "lv_perf");
        t.Check(perf.Count >= 2, "a full window and the one closed by EndLevel");
        foreach (JsonElement e in perf)
        {
            JsonElement data = e.GetProperty("data");
            t.Equal(data.GetProperty("frames").GetInt32(), data.GetProperty("hist").EnumerateArray().Sum(v => v.GetInt32()), "hist counts every frame");
            t.Check(data.GetProperty("ft_p50").GetDouble() <= data.GetProperty("ft_p95").GetDouble()
                && data.GetProperty("ft_p95").GetDouble() <= data.GetProperty("ft_max").GetDouble(), "ordered percentiles");
        }
    }

    [GodotTest]
    public static async Task ErrorsAreScrubbedDeduplicatedAndLocated(TestContext t)
    {
        for (int i = 0; i < 4; i++)
            GD.PushError("save failed in " + OS.GetUserDataDir().PathJoin("slot1.cfg"));
        await t.ProcessFrames(2);
        List<JsonElement> errors = Named("error");
        t.Equal(3, errors.Count, "the same error is logged 3 times at most");
        JsonElement data = errors[0].GetProperty("data");
        t.Equal("save failed in user://slot1.cfg", data.GetProperty("message").GetString(), "absolute path rewritten");
        t.Check(data.GetProperty("source").GetString().StartsWith("res://tests/TelemetryInternalsTests.cs:"), "script location, never the build machine's path");
        t.Equal("error", data.GetProperty("kind").GetString(), "kind");
        T.EndSession("test");
        JsonElement end = Last("session_end").GetProperty("data");
        t.Equal(4, end.GetProperty("errors").GetInt32(), "every error counted");
        t.Equal("test", end.GetProperty("reason").GetString(), "reason");
        T.StartSession();
    }

    [GodotTest]
    public static async Task RotationKeepsTheNewestFiles(TestContext t)
    {
        Restart(() => T.KeepFiles = 2);
        await t.Seconds(1.1);                       // file names have one-second resolution
        Restart();
        string newest = System.IO.Path.GetFileName(T.FilePath);
        string[] files = JsonlFiles();
        t.Equal(2, files.Length, "older sessions deleted");
        t.Check(files.Any(f => System.IO.Path.GetFileName(f) == newest), "current file kept");
        Restart(() => T.KeepFiles = 30);
    }

    [GodotTest]
    public static void SizeCapDropsButEndsCleanly(TestContext t)
    {
        Restart(() => T.MaxSessionBytes = 1500);
        for (int i = 0; i < 40; i++)
            T.Track("spam", new GodotDictionary { ["i"] = i });
        T.Death("spikes");                               // core: the last quarter is kept for it
        T.EndSession("test");
        List<JsonElement> events = ReadEvents();
        JsonElement last = events.Last();
        t.Equal("session_end", last.GetProperty("event").GetString(), "session_end passes the cap");
        t.Check(last.GetProperty("data").GetProperty("dropped").GetInt32() > 0, "dropped lines counted");
        t.Check(events.Any(e => e.GetProperty("event").GetString() == "death"), "a death after the spam is kept");
        Restart(() => T.MaxSessionBytes = 4 * 1024 * 1024);
    }

    [GodotTest]
    public static async Task HesitationNeedsSilenceDuringPlay(TestContext t)
    {
        T.StartLevel("lv_think");
        await t.Seconds(0.45);
        Input.ParseInputEvent(new InputEventKey { Keycode = Key.Space, Pressed = true });
        await t.ProcessFrames(2);
        Input.ParseInputEvent(new InputEventKey { Keycode = Key.Space, Pressed = false });
        T.ExpectInput = false;                      // a cutscene
        await t.Seconds(0.45);
        T.ExpectInput = true;
        Input.ActionPress("ui_right");              // running down a long corridor
        await t.Seconds(0.45);
        Input.ActionRelease("ui_right");
        T.EndLevel("complete");
        List<JsonElement> pauses = Named("hesitation", "lv_think");
        t.Equal(1, pauses.Count, "one hesitation, none during the cutscene or while a key is held");
        t.Check(pauses[0].GetProperty("data").GetProperty("idle_ms").GetInt32() >= 400, "idle time measured");
    }

    [GodotTest]
    public static async Task MobileBackgroundIsRecordedAndFlushed(TestContext t)
    {
        T.Notification((int)Node.NotificationApplicationPaused);
        string onDisk = System.IO.File.ReadAllText(ProjectSettings.GlobalizePath(T.FilePath));
        t.Check(onDisk.Contains("\\"event\\":\\"app_background\\""), "written to disk at once");
        await t.Seconds(0.1);
        T.Notification((int)Node.NotificationApplicationResumed);
        t.Check(Last("app_foreground").GetProperty("data").GetProperty("background_ms").GetInt32() >= 90, "time away");
    }
}
"""

# The same scripted session as the GDScript test, then a real quit.
SCENARIO = """\
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

public partial class Main : Node
{
    public override async void _Ready()
    {
        bool close = System.Array.IndexOf(OS.GetCmdlineUserArgs(), "--close") >= 0;
        Telemetry telemetry = Telemetry.Instance;
        telemetry.StartRun(new GodotDictionary { ["mode"] = "story" });
        telemetry.StartLevel("forest_1");
        telemetry.Death("enemy:slime", new Vector2(100, 50));
        await ToSignal(GetTree().CreateTimer(0.3), SceneTreeTimer.SignalName.Timeout);
        telemetry.Economy("coins", 5, 5, "pickup");
        telemetry.EndLevel("complete");
        telemetry.Progress("forest_1_done");
        telemetry.StartLevel("forest_2");
        for (int i = 0; i < 3; i++)
            telemetry.Death("spikes", new Vector2(1400, 130));
        await ToSignal(GetTree().CreateTimer(0.2), SceneTreeTimer.SignalName.Timeout);
        if (close)
            GetTree().Root.PropagateNotification((int)NotificationWMCloseRequest);
        GetTree().Quit();                           // quits inside forest_2, right after dying
    }
}
"""
MAIN_SCENE = ('[gd_scene format=3]\n[ext_resource type="Script" path="res://Main.cs" id="1"]\n'
              '[node name="Main" type="Node"]\nscript = ExtResource("1")\n')


def analyze(folder):
    done = subprocess.run([sys.executable, str(ANALYZER), str(folder), "--json"], capture_output=True,
                          encoding="utf-8", timeout=60)
    return done.returncode, json.loads(done.stdout)


class TelemetryCSharpExamples(DotnetExampleCase):
    def test_patterns_and_autoload_behaviour(self):
        files = autoload_files()
        files["Level.cs"] = csharp_snippet(CS, "## 1. Instrument a level")
        files["ConsentToggle.cs"] = csharp_snippet(CS, "## 2. Consent and opt-out")
        files["tests/LevelTelemetryTests.cs"] = csharp_snippet(CS, "## 3. A test for the instrumentation")
        files["tests/TelemetryInternalsTests.cs"] = INTERNALS
        expected = 1 + INTERNALS.count("[GodotTest]")
        with tempfile.TemporaryDirectory() as logs, self.dotnet_project(files, SETTINGS) as project:
            code, log = project.godot("--script", "res://tests/GodotTestRunner.cs", "--", f"--telemetry-dir={logs}")
            status, report = analyze(logs)
        self.assertEqual(code, 0, log)
        self.assert_clean(log, allowed_errors="save failed in")
        self.assertIn(f"Results: {expected} passed, 0 failed", log, log)
        self.assertIn(status, (0, 1), report)
        self.assertEqual(0, report["malformed"] + report["invalid"] + report["unsupported"], report["findings"])

    def test_a_played_session_reaches_the_analyzer_and_consent_gates_it(self):
        files = autoload_files()
        files["Main.cs"] = SCENARIO
        files["main.tscn"] = MAIN_SCENE
        files["tests/.keep"] = ""                   # the harness copies its runner into tests/
        with tempfile.TemporaryDirectory() as logs, self.dotnet_project(files, SETTINGS) as project:
            for extra in ([], ["--close"]):
                code, log = project.godot("--scene", "res://main.tscn", "--", f"--telemetry-dir={logs}", *extra)
                self.assertEqual(code, 0, log)
                self.assertRegex(log, r"TELEMETRY session=[0-9a-f]{32} file=.*\.jsonl", log)
                self.assert_clean(log)
            status, report = analyze(logs)
            last_lines = [json.loads(p.read_text(encoding="utf-8").splitlines()[-1])
                          for p in sorted(Path(logs).glob("*.jsonl"))]
            # A public build: the same game without the editor override records nothing.
            settings = (project.path / "project.godot").read_text(encoding="utf-8")
            (project.path / "project.godot").write_text(settings.replace("require_consent.editor=false\n", ""),
                                                        encoding="utf-8")
            with tempfile.TemporaryDirectory() as quiet:
                code, log = project.godot("--scene", "res://main.tscn", "--", f"--telemetry-dir={quiet}")
                quiet_files = list(Path(quiet).glob("*.jsonl"))
        self.assertEqual(code, 0, log)
        self.assertNotIn("TELEMETRY", log)
        self.assertEqual([], quiet_files)
        self.assertEqual(0, status, report["findings"])
        self.assertEqual({"quit": 1, "window_closed": 1}, report["sessions"]["end_reasons"])
        self.assertEqual(["forest_2", "forest_2"], [line["level"] for line in last_lines])
        self.assertEqual(["forest_1", "forest_2"], [step["level"] for step in report["funnel"]])
        forest_1, forest_2 = report["levels"][:2]
        self.assertEqual((2, 2), (forest_1["sessions_started"], forest_1["sessions_completed"]))
        self.assertEqual((2, 0, 2, 2), (forest_2["sessions_started"], forest_2["sessions_completed"],
                                        forest_2["ended_inside"], forest_2["quits_after_death"]))
        self.assertEqual({"cause": "spikes", "count": 6, "share": 1.0}, forest_2["death_causes"][0])
        self.assertEqual([{"step": "forest_1_done", "sessions": 2}], report["progress"])
        self.assertEqual(10.0, report["economy"]["coins"]["sources"])
        self.assertGreater(report["perf"]["frames"], 0)
        self.assertEqual({"Telemetry.cs/1": 2}, report["sessions"]["writers"])
