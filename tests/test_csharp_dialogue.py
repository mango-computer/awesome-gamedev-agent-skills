"""godot-csharp-dialogue: the engine-free core and its suite (explorer included) under xUnit with
no Godot package, the controller, listeners and view under GodotTestRunner on the Godot 4.8 .NET
editor, and the SKILL.md patterns compiled and run."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet

SKILL = ROOT / "skills/godot/godot-csharp-dialogue"
ASSETS = SKILL / "assets"
FSM = ROOT / "skills/godot/godot-csharp-state-machines/assets"
MD = "skills/godot/godot-csharp-dialogue/SKILL.md"
DATA = "skills/godot/godot-csharp-dialogue/references/data-and-markup.md"
NUGET_ORG = ('<configuration><packageSources><clear/>'
             '<add key="nuget.org" value="https://api.nuget.org/v3/index.json"/>'
             '</packageSources></configuration>\n')


def folder(source, target):
    return {target + path.name: path.read_text(encoding="utf-8") for path in sorted(source.glob("*.cs"))}


def fsm_core():
    return folder(FSM / "core", "fsm/core/")


def dialogue_core():
    return folder(ASSETS / "core", "dialogue/core/")


def unit_suite():
    files = folder(ASSETS / "tests/unit", "tests/Unit/")
    files["tests/Unit/FsmCoreTests.cs"] = (FSM / "tests/FsmCoreTests.cs").read_text(encoding="utf-8")
    return files


def data_files():
    """assets/data as res://data: conversations, speakers and styles as text, portraits as bytes."""
    files = {}
    for path in sorted((ASSETS / "data").rglob("*")):
        if path.is_file():
            name = "data/" + path.relative_to(ASSETS / "data").as_posix()
            files[name] = path.read_bytes() if path.suffix == ".png" else path.read_text(encoding="utf-8")
    return files


def cases(*sources):
    """Test cases xUnit runs: each [Fact], and each [InlineData] row of a [Theory]."""
    return sum(len(re.findall(r"^\s*\[(?:Fact|InlineData)\b", source, re.M)) for source in sources)


def godot_tests(*sources):
    return sum(len(re.findall(r"^\s*\[GodotTest\]", source, re.M)) for source in sources)


SKILL_USINGS = "using Dialogue;\nusing Fsm;\n"

HAGGLE_TESTS = """\
using Dialogue;
using Fsm;
using Xunit;

public class HaggleTests
{
    // The await comes first, so the press that opened the conversation lands in the grace.
    private static DialogueGraph Market() => new GraphBuilder("market", "haggle")
        .Node("haggle", n => n.Await("haggle").Next("deal"))
        .Node("deal", n => n.Says("cargo", "Deal.").End())
        .Build();

    [Fact]
    public void TheThirdPressAcceptsAndTheGraceComesFromTheBase()
    {
        var flow = new ShopFlow(new DialogueModel(new DialogueTuning { Grace = 0.2 }, new VariableStore()));
        Assert.Empty(flow.Machine.Describe().Ties);
        flow.Open(Market());
        Assert.Equal("haggling", flow.State);
        Assert.Equal(SendResult.Handled, flow.Advance());    // in the grace: handled, not counted
        for (int i = 0; i < 30; i++)
            flow.Tick(1.0 / 60.0);
        flow.Advance();
        flow.Advance();
        Assert.Equal("haggling", flow.State);
        flow.Advance();
        for (int i = 0; i < 600 && flow.State == DialogueIds.Typing; i++)
            flow.Tick(1.0 / 60.0);
        Assert.Equal(DialogueIds.Shown, flow.State);
        Assert.Equal("deal", flow.Model.NodeId);
    }
}
"""

REFERENCE_TESTS = """\
using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Fsm;
using Xunit;

public class ReferenceExampleTests
{
    private static List<DialogueEvent> Play(DialogueFlow flow, double seconds)
    {
        var log = new List<DialogueEvent>();
        flow.Emitted += log.Add;
        for (int i = 0; i < seconds * 60; i++)
            flow.Tick(1.0 / 60.0);
        return log;
    }

    private static void Show(DialogueFlow flow)
    {
        for (int i = 0; i < 600 && flow.State == DialogueIds.Typing; i++)
            flow.Tick(1.0 / 60.0);
    }

    [Fact]
    public void TheShopConversationValidatesAndPlays()
    {
        DialogueGraph graph = DialogueJson.Parse(Examples.ShopJson, "shop");
        var options = new ValidationOptions
        {
            StoryVariables = new HashSet<string> { "trust" }, GameVariables = new HashSet<string> { "scrap", "cost" },
            Commands = new HashSet<string> { "buy", "open_door" }, Speakers = new HashSet<string> { "cargo" },
        };
        Assert.DoesNotContain(GraphValidator.Validate(graph, options), i => i.Severity == Severity.Error);
        var story = new VariableStore(new Dictionary<string, object> { ["trust"] = 0 });
        var game = new DictionaryVariables(new Dictionary<string, object> { ["scrap"] = 12, ["cost"] = 10 });
        var flow = new DialogueFlow(new DialogueModel(new DialogueTuning { Grace = 0 }, story, game));
        var log = new List<DialogueEvent>();
        flow.Emitted += log.Add;
        flow.Open(graph);
        Show(flow);
        Assert.Equal(DialogueIds.Choosing, flow.State);
        Assert.Equal("You have 12. What can I get you?", flow.Model.Line.Display);
        Assert.Equal(new[] { "Upgrade (10)", "Open the warehouse", "Bye" }, flow.Model.Choices.Select(c => c.Text));
        flow.Choose(0);
        Assert.Contains(log, e => e is CommandIssued { Name: "buy", Argument: "10" });
        Show(flow);
        Assert.Equal("You have 12 left.", flow.Model.Line.Display);
        flow.Advance();
        Show(flow);
        flow.Choose(2);
        Assert.Equal(1.0, story["trust"]);
        Show(flow);
        flow.Advance();
        Assert.Equal(DialogueIds.Closed, flow.State);
        Assert.Equal("end", log.OfType<DialogueEnded>().Single().Reason);
    }

    [Fact]
    public void TheBuiltConversationValidatesAndPlays()
    {
        DialogueGraph graph = Examples.Built();
        var options = new ValidationOptions
        {
            StoryVariables = new HashSet<string> { "trust" }, GameVariables = new HashSet<string> { "name" },
            Commands = new HashSet<string> { "door" }, Speakers = new HashSet<string> { "chispa" },
        };
        Assert.DoesNotContain(GraphValidator.Validate(graph, options), i => i.Severity == Severity.Error);
        var story = new VariableStore(new Dictionary<string, object> { ["trust"] = 0 });
        var game = new DictionaryVariables(new Dictionary<string, object> { ["name"] = "Ana" });
        var flow = new DialogueFlow(new DialogueModel(new DialogueTuning { Grace = 0 }, story, game));
        flow.Open(graph);
        Show(flow);
        Assert.Equal("Hello, Ana.", flow.Model.Line.Display);
        flow.Advance();
        Show(flow);
        Assert.Equal(new[] { "No" }, flow.Model.Choices.Select(c => c.Text));    // "Yes" needs trust > 0
        flow.Choose(0);
        Assert.Equal(DialogueIds.Holding, flow.State);
        Play(flow, 1.1);
        Assert.Equal("hello", flow.Model.NodeId);
    }

    [Fact]
    public void TheLampLinesReadTheMachineAndItsModel()
    {
        var values = new MachineValues();
        StateMachine<Lamp> machine = LampValues.Register(values);
        DialogueGraph graph = DialogueJson.Parse(Examples.LampJson, "lamp_talk");
        var options = new ValidationOptions { StoryVariables = new HashSet<string>(), MachineValues = values.Knows };
        Assert.DoesNotContain(GraphValidator.Validate(graph, options), i => i.Severity == Severity.Error);
        var flow = new DialogueFlow(new DialogueModel(new DialogueTuning { Grace = 0, CharsPerSecond = 1000 }, new VariableStore(), values));
        flow.Open(graph);
        Assert.Equal("The lamp is on at 0.75, using 40 W.", flow.Model.Line.Display);
        values.Add("lamp", machine, new Lamp { Charge = 0.1f });     // the same machine, a drained model
        Show(flow);
        flow.Advance();
        Show(flow);
        Assert.Equal("Charge it, it is at 0.1.", flow.Model.Line.Display);
    }
}
"""


def reference_examples():
    """references/data-and-markup.md: the JSON conversations and the builder, as one C# file."""
    json = csharp_snippet(DATA, "## A conversation", language="json")
    lamp = csharp_snippet(DATA, "## Values from the game's machines", language="json")
    built = csharp_snippet(DATA, "## In code")
    return ("using Dialogue;\n\npublic static class Examples\n{\n"
            '    public const string ShopJson = """\n' + json + '""";\n\n'
            '    public const string LampJson = """\n' + lamp + '""";\n\n'
            "    public static DialogueGraph Built()\n    {\n" + built + "        return graph;\n    }\n}\n")


STORE_DOOR_TESTS = """\
using System.Linq;
using System.Threading.Tasks;
using Dialogue;
using Godot;

public class StoreDoorTests
{
    [GodotTest]
    public static async Task TheDoorCommandResumesTheAwaitBeforeTheCursorGetsThere(TestContext t)
    {
        var controller = new DialogueController
        {
            Tuning = new DialogueTuningResource { CharsPerSecond = 400, Grace = 0 },
            StoryVariables = new Godot.Collections.Dictionary { ["met"] = false, ["trust"] = 0 },
            GameVariableNames = new Godot.Collections.Array<string> { "scrap" },
            KnownCommands = new Godot.Collections.Array<string> { "buy", "open_door" },
        };
        t.Scratch.AddChild(controller);
        var door = new StoreDoor { Dialogue = controller, Conversation = DialogueResource.FromFile("res://data/dialogues/shop.json") };
        t.Scratch.AddChild(door);
        var listener = new DialogueListener { Command = "open_door", Controller = controller };
        t.Scratch.AddChild(listener);
        listener.Triggered += door.OnOpenDoor;
        int waits = 0;
        controller.WaitStarted += (name, seconds) => waits++;

        door.Talk(5);
        t.Check(controller.IsOpen, "the door opened the conversation");
        for (int frame = 0; frame < 600 && controller.State != "choosing"; frame++)
        {
            if (controller.State == "shown")
                controller.Advance();
            await t.ProcessFrames(1);
        }
        t.Equal("choosing", controller.State, "the shop menu");
        t.Check(controller.Model.Choices.All(c => c.Id != "buy"), "5 scrap: no purchase on offer");
        int open = controller.Model.Choices.First(c => c.Id == "door").Index;
        t.Check(controller.Choose(open), "the door choice is taken");
        for (int frame = 0; frame < 120 && controller.State != "shown"; frame++)
            await t.ProcessFrames(1);
        t.Equal("shown", controller.State, "the line after the await, not stuck holding");
        t.Equal(1, listener.Count, "the listener got the command once");
        t.Equal(0, waits, "the early resume was latched: the await never waited");
    }
}
"""


class CoreUnderXunit(DotnetExampleCase):
    def test_core_files_never_use_godot(self):
        for path in (ASSETS / "core").glob("*.cs"):
            source = path.read_text(encoding="utf-8")
            self.assertNotRegex(source, r"(?m)^\s*using Godot", path.name)
            self.assertTrue(source.startswith("// godot-csharp-dialogue core v1."), path.name)

    def test_reference_examples(self):
        files = fsm_core()
        files.update(dialogue_core())
        files["Examples.cs"] = reference_examples()
        files["LampValues.cs"] = "using Dialogue;\nusing Fsm;\n\n" + csharp_snippet(DATA, "## Values from the game's machines")
        files["ReferenceExampleTests.cs"] = REFERENCE_TESTS
        self.run_xunit(files, expect_passed=cases(REFERENCE_TESTS))

    def test_inheritance_pattern(self):
        files = fsm_core()
        files.update(dialogue_core())
        files["game/HaggleState.cs"] = SKILL_USINGS + csharp_snippet(MD, "### 2. A game state by inheritance")
        files["HaggleTests.cs"] = HAGGLE_TESTS
        self.run_xunit(files, expect_passed=cases(HAGGLE_TESTS))


class UnitProjectTemplate(DotnetExampleCase):
    """assets/tests/unit/Dialogue.Unit.csproj in the folder layout the skill describes."""

    def layout(self, directory, core_extra=""):
        files = fsm_core()
        files.update(dialogue_core())
        files["dialogue/core/Tuning.cs"] += core_extra
        files.update(unit_suite())
        files["tests/Unit/Dialogue.Unit.csproj"] = (ASSETS / "tests/unit/Dialogue.Unit.csproj").read_text(encoding="utf-8")
        files["tests/Unit/NuGet.Config"] = NUGET_ORG
        for name, content in files.items():
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return files

    def dotnet_test(self, directory):
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
        done = subprocess.run(["dotnet", "test", "tests/Unit", "--disable-build-servers", "-nologo"], cwd=directory,
                              capture_output=True, env=env, encoding="utf-8", errors="replace", timeout=600)
        return done.returncode, done.stdout + done.stderr

    def test_the_suite_runs_the_core_without_godot(self):
        with tempfile.TemporaryDirectory() as directory:
            files = self.layout(directory)
            code, log = self.dotnet_test(directory)
            self.assertEqual(code, 0, log)
            expected = cases(*(v for k, v in files.items() if k.endswith(".cs") and k.startswith("tests/Unit/")))
            self.assertRegex(log, rf"Failed:\s+0, Passed:\s+{expected}, Skipped:\s+0")

    def test_the_suite_rejects_godot_in_the_core(self):
        with tempfile.TemporaryDirectory() as directory:
            self.layout(directory, core_extra="\ninternal static class Leak { public static object Make() => new Godot.Node(); }\n")
            code, log = self.dotnet_test(directory)
            self.assertNotEqual(code, 0, log)
            self.assertIn("CS0246: The type or namespace name 'Godot' could not be found", log)


class GodotLayer(DotnetExampleCase):
    def component(self):
        files = fsm_core()
        files.update(folder(FSM / "godot", "fsm/godot/"))
        for name in ("FsmTelemetry.cs",):                 # needs the telemetry autoload, not part of the copy
            files.pop("fsm/godot/" + name, None)
        files.update(dialogue_core())
        files.update(folder(ASSETS / "godot", "dialogue/godot/"))
        files.update(folder(ASSETS / "view", "dialogue/view/"))
        files.update(data_files())
        return files

    def test_controller_view_and_data(self):
        files = self.component()
        engine = folder(ASSETS / "tests/engine", "tests/")
        files.update(engine)
        log = self.run_csharp(files, expect_passed=godot_tests(*engine.values()), godot_args=("--fixed-fps", "60"),
                              allowed_errors=r"dialogue 'broken'", timeout=300)
        self.assertRegex(log, r"(?m)^\s*ERROR:.*dialogue 'broken'")

    def test_opening_from_the_game_pattern(self):
        files = self.component()
        files["game/StoreDoor.cs"] = ("using Dialogue;\nusing Godot;\n\n"
                                      + csharp_snippet(MD, "### 1. Opening a conversation from the game"))
        self.run_csharp(files, STORE_DOOR_TESTS, expect_passed=1, godot_args=("--fixed-fps", "60"))
