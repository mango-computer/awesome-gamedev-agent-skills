"""C# versions of interactive-drama (references/csharp.md and the C# assets)."""
from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet

SKILL = "skills/genres/interactive-drama"
CS = SKILL + "/references/csharp.md"

SCENE = """\
[gd_scene format=3]
[ext_resource type="Script" path="res://DramaScene.cs" id="1"]
[ext_resource type="Script" path="res://TimedChoice.cs" id="2"]
[ext_resource type="Script" path="res://QuickTimeEvent.cs" id="3"]
[node name="Drama" type="Control"]
script = ExtResource("1")
[node name="Lines" type="Label" parent="."]
unique_name_in_owner = true
[node name="Choices" type="VBoxContainer" parent="."]
unique_name_in_owner = true
[node name="TimedChoice" type="Node" parent="."]
unique_name_in_owner = true
script = ExtResource("2")
[node name="QuickTimeEvent" type="Node" parent="."]
unique_name_in_owner = true
script = ExtResource("3")
"""

# The same behaviour tests/test_interactive_drama.py checks in GDScript, plus the C# gotchas.
TESTS = """\
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Godot;
using Godot.Collections;

public class DramaTests
{
    const string Story = "res://story/night_ferry.beats.json";

    static StoryDirector Director() => new StoryDirector(StoryDirector.LoadGraph(Story));

    static string Ids(Array<Dictionary> choices) => string.Join(",", choices.Select(c => c["id"].AsString()));

    static string Joined(Array<string> path) => string.Join("|", path);

    // Takes choices in order; beats with "next" advance by themselves.
    static void Play(StoryDirector d, params string[] choices)
    {
        foreach (string choice in choices)
        {
            while (d.Beat().ContainsKey("next"))
                d.Advance();
            d.Choose(choice);
        }
    }

    static InputEventAction Press() => new InputEventAction { Action = "ui_accept", Pressed = true };

    static double Var(StoryDirector d, string name) => d.Vars[name].AsDouble();

    [GodotTest]
    public static void StartEntersTheFirstBeatWithFreshState(TestContext t)
    {
        var d = Director();
        var entered = new List<string>();
        d.BeatEntered += (id, _) => entered.Add(id);
        d.Start();
        d.Vars["trust"] = 5.0;
        d.Start();
        t.Equal("pier,pier", string.Join(",", entered), "entered");
        t.Equal(0.0, Var(d, "trust"), "trust starts again from the graph");
        t.Equal(Variant.Type.Float, d.Vars["trust"].VariantType, "JSON numbers are doubles");
        t.Equal(0, d.Path.Count, "path cleared");
    }

    [GodotTest]
    public static void AChoiceAppliesItsConsequenceOnTheEdge(TestContext t)
    {
        var d = Director();
        d.Start();
        d.Advance();
        t.Check(d.Choose("truth"), "truth is on offer");
        t.Equal(1.0, Var(d, "trust"), "trust");
        t.Equal("dock", d.BeatId, "beat");
        t.Equal("pier>next|radio>truth", Joined(d.Path), "path");
    }

    [GodotTest]
    public static void AGatedChoiceIsHiddenAndRefused(TestContext t)
    {
        var d = Director();
        d.Start();
        Play(d, "truth", "leave");
        t.Equal("guess", Ids(d.AvailableChoices()), "no clues: only guess");
        t.Check(!d.Choose("deduce"), "deduce refused");
        t.Equal("boathouse", d.BeatId, "still at the boathouse");
        t.Equal(3, d.Path.Count, "nothing recorded");
    }

    [GodotTest]
    public static void AnInvestigationClueIsOfferedOnce(TestContext t)
    {
        var d = Director();
        d.Start();
        Play(d, "truth", "rope");
        t.Equal("dock", d.BeatId, "back at the hub");
        t.Equal(1.0, Var(d, "clues"), "one clue");
        t.Equal("prints,lantern,leave", Ids(d.AvailableChoices()), "rope is gone");
    }

    [GodotTest]
    public static void ATimeoutTakesTheDefault(TestContext t)
    {
        var d = Director();
        d.Start();
        d.Advance();
        t.Check(d.TimeOut(), "default taken");
        t.Equal("radio>hesitate", d.Path[^1], "edge");
        t.Equal(-1.0, Var(d, "trust"), "trust");
    }

    [GodotTest]
    public static void AFailedQteMovesTheStoryOn(TestContext t)
    {
        var d = Director();
        d.Start();
        Play(d, "lie", "leave", "guess");
        t.Equal("jump", d.BeatId, "at the QTE");
        d.ResolveQte(false);
        t.Equal("open_water", d.BeatId, "the story continues");
        t.Check(d.Vars["pilot_hurt"].AsBool(), "failure has a cost");
        t.Equal(-1.0, Var(d, "trust"), "trust");
    }

    [GodotTest]
    public static void TheFirstMatchingBranchWins(TestContext t)
    {
        var d = Director();
        d.Start();
        Play(d, "truth", "rope", "prints", "leave", "deduce");
        d.ResolveQte(true);
        d.Advance();
        t.Equal("together", d.BeatId, "help_comes is listed before own_search");
        t.Equal("dawn_together", d.Beat()["ending"].AsString(), "ending");
    }

    [GodotTest]
    public static void AnEndingFiresOnceWhenAListenerAdvancesAtOnce(TestContext t)
    {
        var d = Director();
        var endings = new List<string>();
        d.EndingReached += id => endings.Add(id);
        d.BeatEntered += (_, beat) =>
        {
            if (beat.ContainsKey("next") || beat.ContainsKey("branch"))
                d.Advance();
        };
        d.Start();
        Play(d, "lie", "leave", "guess");
        d.ResolveQte(true);
        t.Equal("lost", d.BeatId, "a lie and no clues");
        t.Equal("lost_at_sea", string.Join(",", endings), "one ending signal");
    }

    [GodotTest]
    public static void ASaveInTheMiddleOfABranchResumesTheSameStory(TestContext t)
    {
        var first = Director();
        first.Start();
        Play(first, "lie", "rope");
        t.Equal(Error.Ok, StorySave.Write(first, "user://drama_slot_cs.json"), "saved");
        var second = Director();
        var entered = new List<string>();
        second.BeatEntered += (id, _) => entered.Add(id);
        t.Check(StorySave.Read(second, "user://drama_slot_cs.json"), "loaded");
        t.Equal("dock", string.Join(",", entered), "the beat is entered again");
        t.Equal(1.0, Var(second, "clues"), "clues");
        t.Check(second.Vars["lied"].AsBool(), "the lie is remembered");
        t.Equal("prints,lantern,leave", Ids(second.AvailableChoices()), "the rope stays searched");
        foreach (StoryDirector d in new[] { first, second })
        {
            Play(d, "prints", "leave", "deduce");
            d.ResolveQte(true);
            d.Advance();
        }
        t.Equal(Joined(first.Path), Joined(second.Path), "same path");
        t.Equal("found_alone", second.Beat()["ending"].AsString(), "same ending");
    }

    [GodotTest]
    public static void AForeignOrStaleSaveIsRefusedAndChangesNothing(TestContext t)
    {
        var d = Director();
        d.Start();
        Dictionary data = d.ToSave();
        data["beat"] = "removed_in_a_patch";
        t.Check(!d.LoadSave(data), "missing beat refused");
        data["beat"] = "radio";
        data["story"] = "another_story";
        t.Check(!d.LoadSave(data), "other story refused");
        data["story"] = "night_ferry";
        data["format"] = 2;
        t.Check(!d.LoadSave(data), "newer format refused");
        t.Equal("pier", d.BeatId, "unchanged");
        t.Check(!StorySave.Read(d, "user://no_such_slot_cs.json"), "missing file refused");
        data["format"] = 1;
        data["vars"] = new Dictionary { ["lied"] = true, ["flag_removed_since"] = true };
        t.Check(d.LoadSave(data), "an old save loads");
        t.Equal("radio", d.BeatId, "at the saved beat");
        t.Check(!d.Vars.ContainsKey("flag_removed_since"), "removed variable dropped");
        t.Equal(0.0, Var(d, "clues"), "missing variable keeps its start value");
        t.Check(d.Vars["lied"].AsBool(), "saved value kept");
    }

    [GodotTest]
    public static void ATimedChoicePicksTheDefaultWhenTimeRunsOut(TestContext t)
    {
        var timed = new TimedChoice();
        var results = new List<string>();
        timed.Resolved += (id, timedOut) => results.Add($"{id}:{timedOut}");
        timed.Open(6.0, "hesitate");
        timed.Tick(5.9);
        t.Equal(0, results.Count, "still open at 5.9 s");
        timed.Tick(0.2);
        timed.Pick("truth");
        t.Equal("hesitate:True", string.Join(",", results), "default once, late pick ignored");
        timed.Free();
    }

    [GodotTest]
    public static void APickWinsAndAZeroScaleTurnsTheTimerOff(TestContext t)
    {
        var timed = new TimedChoice();
        var results = new List<string>();
        timed.Resolved += (id, timedOut) => results.Add($"{id}:{timedOut}");
        timed.Open(6.0, "hesitate");
        timed.Pick("truth");
        timed.Tick(10.0);
        timed.TimerScale = 0.0;
        timed.Open(6.0, "hesitate");
        timed.Tick(100.0);
        timed.Pick("lie");
        timed.TimerScale = 2.0;
        timed.Open(6.0, "hesitate");
        t.Equal("truth:False,lie:False", string.Join(",", results), "picks only");
        t.Equal(12.0, timed.Duration, "a scale of 2 doubles the timer");
        timed.Free();
    }

    [GodotTest]
    public static async Task PausingTheTreePausesTheCountdown(TestContext t)
    {
        var timed = new TimedChoice();
        t.Scratch.AddChild(timed);
        var results = new List<string>();
        timed.Resolved += (id, timedOut) => results.Add($"{id}:{timedOut}");
        timed.Open(0.2, "hesitate");
        t.Tree.Paused = true;
        await t.Seconds(0.4);
        int whilePaused = results.Count;
        t.Tree.Paused = false;
        await t.Seconds(0.4);
        t.Equal(0, whilePaused, "no timeout while paused");
        t.Equal("hesitate:True", string.Join(",", results), "times out after unpausing");
    }

    [GodotTest]
    public static void AQtePressSucceedsAndATimeoutFails(TestContext t)
    {
        var qte = new QuickTimeEvent();
        t.Scratch.AddChild(qte);
        qte.SetProcess(false);
        var results = new List<bool>();
        qte.Resolved += success => results.Add(success);
        qte.Open("ui_accept", 1.5);
        qte._UnhandledInput(Press());
        qte._UnhandledInput(Press());
        qte.Open("ui_accept", 1.5);
        qte.Tick(1.6);
        t.Equal("True,False", string.Join(",", results), "one result per open");
    }

    [GodotTest]
    public static void AMashQteIgnoresKeyRepeat(TestContext t)
    {
        var qte = new QuickTimeEvent();
        t.Scratch.AddChild(qte);
        qte.SetProcess(false);
        var results = new List<bool>();
        qte.Resolved += success => results.Add(success);
        qte.Open("ui_accept", 2.0, 3);
        var held = new InputEventKey { Keycode = Key.Enter, Pressed = true, Echo = true };
        for (int i = 0; i < 5; i++)
            qte._UnhandledInput(held);
        t.Equal(0, qte.Presses, "repeats are not presses");
        for (int i = 0; i < 3; i++)
            qte._UnhandledInput(Press());
        t.Equal("True", string.Join(",", results), "three presses win");
    }

    [GodotTest]
    public static async Task AutoSucceedResolvesOnTheNextFrame(TestContext t)
    {
        var qte = new QuickTimeEvent { AutoSucceed = true, WindowScale = 2.0 };
        t.Scratch.AddChild(qte);
        var results = new List<bool>();
        qte.Resolved += success => results.Add(success);
        qte.Open("ui_accept", 1.0);
        int atOnce = results.Count;
        t.Equal(2.0, qte.TimeLeft, "a scale of 2 doubles the window");
        await t.ProcessFrames(1);
        t.Equal(0, atOnce, "not inside Open()");
        t.Equal("True", string.Join(",", results), "succeeds by itself");
    }

    static string Status(Array<Dictionary> rows, string beat, string edge) =>
        rows.FirstOrDefault(r => r["beat"].AsString() == beat && r["edge"].AsString() == edge)?["status"].AsString()
        ?? "(missing)";

    [GodotTest]
    public static void TheFlowchartMarksThisRunEarlierRunsAndLockedEdges(TestContext t)
    {
        Dictionary graph = StoryDirector.LoadGraph(Story);
        var record = new FlowchartRecord();
        var first = Director();
        first.Start();
        Play(first, "truth", "leave", "guess");
        record.Record(first.Path);
        var second = Director();
        second.Start();
        Play(second, "lie", "rope");
        Array<Dictionary> rows = record.ChapterRows(graph, "storm", second.Path);
        t.Equal("before", Status(rows, "radio", "truth"), "an earlier run");
        t.Equal("this_run", Status(rows, "radio", "lie"), "this run");
        t.Equal("locked", Status(rows, "radio", "hesitate"), "never taken");
        t.Equal("(missing)", Status(rows, "open_water", "help_comes"), "other chapters left out");
        t.Equal(12, rows.Count, "every storm edge");
        record.Record(second.Path);
        t.Equal(6.0 / 15.0, record.Completion(graph), "6 of 15 edges uncovered");
        record.Save("user://drama_flowchart_cs.json");
        var reloaded = new FlowchartRecord();
        reloaded.LoadFrom("user://drama_flowchart_cs.json");
        t.Equal(record.Completion(graph), reloaded.Completion(graph), "survives a restart");
    }

    static Button ButtonWith(DramaScene scene, string text) =>
        scene.ChoiceBox.GetChildren().OfType<Button>().FirstOrDefault(b => b.Text == text && !b.IsQueuedForDeletion());

    [GodotTest]
    public static async Task TheScenePlaysBeatsFromClicksAndAQte(TestContext t)
    {
        var scene = t.Load<PackedScene>("res://drama.tscn").Instantiate<DramaScene>();
        t.Scratch.AddChild(scene);
        await t.ProcessFrames(2);
        t.Equal("radio", scene.Director.BeatId, "pier advanced by itself");
        t.Equal(3, scene.ChoiceBox.GetChildCount(), "three choices");
        ButtonWith(scene, "FERRY_RADIO_TRUTH").EmitSignal(BaseButton.SignalName.Pressed);
        await t.ProcessFrames(1);
        t.Equal(4, scene.ChoiceBox.GetChildCount(), "the dock hub");
        ButtonWith(scene, "FERRY_DOCK_LEAVE").EmitSignal(BaseButton.SignalName.Pressed);
        await t.ProcessFrames(1);
        t.Equal(1, scene.ChoiceBox.GetChildCount(), "no clues: one choice");
        ButtonWith(scene, "FERRY_BOATHOUSE_GUESS").EmitSignal(BaseButton.SignalName.Pressed);
        t.Equal("jump", scene.Director.BeatId, "at the QTE");
        scene.Qte._UnhandledInput(Press());
        await t.ProcessFrames(2);
        t.Equal("dawn_together", scene.Director.Beat()["ending"].AsString(), "ending");
        t.Equal("FERRY_END_TOGETHER", scene.Lines.Text, "ending line shown");
    }

    [GodotTest]
    public static async Task TheSceneTakesTheDefaultWhenTheTimerRunsOut(TestContext t)
    {
        var scene = t.Load<PackedScene>("res://drama.tscn").Instantiate<DramaScene>();
        t.Scratch.AddChild(scene);
        await t.ProcessFrames(2);
        scene.TimedChoice.Tick(6.5);
        t.Equal("dock", scene.Director.BeatId, "moved on");
        t.Equal("radio>hesitate", scene.Director.Path[^1], "the default");
    }

    [GodotTest]
    public static void AMissingKeyThrowsInsteadOfReturningADefault(TestContext t)
    {
        Dictionary beat = StoryDirector.LoadGraph(Story)["beats"].AsGodotDictionary()["pier"].AsGodotDictionary();
        bool threw = false;
        try
        {
            _ = beat["timer"];
        }
        catch (KeyNotFoundException)
        {
            threw = true;
        }
        t.Check(threw, "the indexer throws KeyNotFoundException");
        t.Check(!beat.TryGetValue("timer", out _), "TryGetValue reports the missing key");
    }
}
"""


def project_files():
    files = {name: (ROOT / SKILL / "assets" / name).read_text(encoding="utf-8")
             for name in ("StoryDirector.cs", "TimedChoice.cs", "QuickTimeEvent.cs", "FlowchartRecord.cs")}
    files["story/night_ferry.beats.json"] = (ROOT / SKILL / "assets/night_ferry.beats.json").read_text(encoding="utf-8")
    files["DramaScene.cs"] = csharp_snippet(CS, "## 2. Play beats in a scene")
    files["StorySave.cs"] = csharp_snippet(CS, "## 3. Save and load in the middle of a branch")
    files["tests/RouteTests.cs"] = csharp_snippet(CS, "## 4. Route tests from the checker")
    files["drama.tscn"] = SCENE
    return files


class InteractiveDramaCSharpExamples(DotnetExampleCase):
    def test_assets_and_patterns(self):
        self.run_csharp(project_files(), TESTS, expect_passed=23)


if __name__ == "__main__":
    import unittest
    unittest.main()
