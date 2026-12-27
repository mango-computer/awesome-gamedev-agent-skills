using System.Collections.Generic;
using System.Threading.Tasks;
using Dialogue;
using Fsm;
using Godot;

namespace Dialogue.Tests;

/// <summary>
/// The component in the scene: its signals in order, the commands that reach the listeners, the
/// input that is only marked handled if the dialogue took it, the game paused, two at once and the
/// validation on open.
/// </summary>
public class ControllerTests
{
    private static DialogueResource Shop() => DialogueResource.FromFile("res://data/dialogues/shop.json");

    private static DialogueController Controller(TestContext t, string name = "Dialogue")
    {
        var controller = new DialogueController
        {
            Name = name,
            Tuning = new DialogueTuningResource { CharsPerSecond = 120, Grace = 0 },
            StoryVariables = new Godot.Collections.Dictionary { ["met"] = false, ["trust"] = 0 },
            GameVariableNames = new Godot.Collections.Array<string> { "scrap" },
            KnownCommands = new Godot.Collections.Array<string> { "buy", "open_door" },
        };
        controller.SetGameVariable("scrap", 25);
        t.Scratch.AddChild(controller);
        return controller;
    }

    private static async Task Until(TestContext t, DialogueController c, string state, double seconds = 3.0)
    {
        for (double s = 0; s < seconds && c.State != state; s += 1.0 / 60.0)
            await t.ProcessFrames(1);
        t.Equal(state, c.State, "state");
    }

    [GodotTest]
    public static async Task TheSignalsTellTheWholeConversationInOrder(TestContext t)
    {
        DialogueController c = Controller(t);
        var log = new List<string>();
        c.DialogueStarted += id => log.Add($"started:{id}");
        c.LineStarted += (speaker, mood, text, length) => log.Add($"line:{speaker}:{mood}:{length}");
        c.LineCompleted += () => log.Add("completed");
        c.ChoicesOffered += choices => log.Add($"choices:{choices.Count}:{choices[0].AsGodotDictionary()["id"]}");
        c.ChoiceMade += (index, id) => log.Add($"chose:{index}:{id}");
        c.CommandIssued += (command, argument) =>
        {
            log.Add($"command:{command}:{argument}");
            if (command == "buy")
                c.SetGameVariable("scrap", 15);           // the game handles the purchase
        };
        c.VariableChanged += (name, value) => log.Add($"var:{name}:{value}");
        c.DialogueEnded += (id, reason) => log.Add($"ended:{id}:{reason}");
        int revealed = 0;
        c.TextRevealed += visible => revealed = visible;
        t.Check(c.StartDialogue(Shop()), "it opens");
        t.Equal("typing", c.State, "typing at once");
        await Until(t, c, "shown");
        t.Check(revealed > 40, $"the text was revealed with time: {revealed}");
        c.Advance();
        await Until(t, c, "choosing");
        c.Choose(0);
        await Until(t, c, "shown");
        t.Check(c.Model.Line.Display.Contains("15"), $"the next line saw the purchase: {c.Model.Line.Display}");
        c.Advance();
        await Until(t, c, "choosing");
        c.Choose(3);
        await Until(t, c, "shown");
        c.Advance();
        await t.ProcessFrames(1);
        t.Equal("closed", c.State, "closed at the end");
        string all = string.Join(" ", log);
        t.Check(all.StartsWith("started:shop var:met:true line:cargo:happy:"), all);
        t.Check(all.Contains("choices:4:buy chose:0:buy command:buy:10 line:cargo:happy:"), all);
        t.Check(all.EndsWith("completed ended:shop:end"), all);
    }

    [GodotTest]
    public static async Task ACommandReachesItsListenersOnly(TestContext t)
    {
        DialogueController c = Controller(t);
        var door = new DialogueListener { Command = "open_door" };
        var buy = new DialogueListener { Command = "buy" };
        var other = new DialogueListener { Command = "open_door", Controller = Controller(t, "Other") };
        t.Scratch.AddChild(door);
        t.Scratch.AddChild(buy);
        t.Scratch.AddChild(other);
        string opened = null;
        door.Triggered += argument =>
        {
            opened = argument;
            c.Resume("door_open");                     // the door opens and the conversation goes on
        };
        c.StartDialogue(Shop());
        c.Advance();
        await Until(t, c, "shown");
        c.Advance();
        await Until(t, c, "choosing");
        c.Choose(1);
        t.Equal("warehouse", opened, "the door listener got its argument");
        t.Equal((1, 0, 0), (door.Count, buy.Count, other.Count), "only the listener of that command and controller");
        await Until(t, c, "typing");
        t.Check(c.Model.Line.Display.StartsWith("It's open now"), "resumed by the listener");
    }

    [GodotTest]
    public static async Task InputIsHandledOnlyWhenTheDialogueTookIt(TestContext t)
    {
        DialogueController c = Controller(t);
        var input = new DialogueInput { Controller = c };
        t.Scratch.AddChild(input);
        t.Check(InputMap.HasAction("dialogue_advance") && InputMap.HasAction("dialogue_choice_3"), "the actions exist");
        static InputEventAction Press(string action) => new() { Action = action, Pressed = true };
        input._UnhandledInput(Press("dialogue_advance"));
        t.Equal("closed", c.State, "closed: nothing to do");
        c.StartDialogue(Shop());
        input._UnhandledInput(Press("dialogue_advance"));
        t.Equal(c.Model.Line.Length, c.Model.Visible, "advance shows the whole line");
        await Until(t, c, "shown");
        input._UnhandledInput(Press("dialogue_advance"));
        await Until(t, c, "choosing");
        input._UnhandledInput(Press("dialogue_choice_9"));
        t.Equal(Fsm.SendResult.Unhandled, c.LastResult, "a ninth choice that does not exist is not handled");
        input._UnhandledInput(Press("dialogue_choice_4"));
        t.Equal("typing", c.State, "4 picks the fourth");
    }

    [GodotTest]
    public static async Task ItGoesOnWithTheGamePaused(TestContext t)
    {
        DialogueController c = Controller(t);
        c.StartDialogue(Shop());
        t.Scratch.GetTree().Paused = true;
        try
        {
            await Until(t, c, "shown");
        }
        finally
        {
            t.Scratch.GetTree().Paused = false;
        }
    }

    [GodotTest]
    public static async Task TwoControllersDoNotShareAnything(TestContext t)
    {
        DialogueController a = Controller(t, "A"), b = Controller(t, "B");
        a.StartDialogue(Shop());
        await Until(t, a, "shown");
        t.Equal(("shown", "closed"), (a.State, b.State), "one open, one closed");
        t.Equal(true, a.Story["met"], "A met Cargo");
        t.Equal(false, b.Story["met"], "B did not");
    }

    [GodotTest]
    public static async Task ABrokenDialogueIsRefusedWithItsProblems(TestContext t)
    {
        DialogueController c = Controller(t);
        var broken = new DialogueResource
        {
            Id = "broken",
            Json = """{ "start": "a", "nodes": { "a": { "speaker": "x", "line": "{ghost}", "do": ["explode"], "next": "nope" } } }""",
        };
        t.Check(!c.StartDialogue(broken), "refused");
        t.Equal("closed", c.State, "nothing opened");
        string all = string.Join("; ", c.LastIssues);
        t.Check(all.Contains("ghost") && all.Contains("explode") && all.Contains("nope"), all);
        await t.ProcessFrames(1);
    }

    [GodotTest]
    public static async Task TheMachineNodeShowsTheDialogueStates(TestContext t)
    {
        DialogueController c = Controller(t);
        var changes = new List<string>();
        c.MachineNode.StateChanged += (from, to, cause) => changes.Add($"{from}>{to}");
        c.StartDialogue(Shop());
        await Until(t, c, "shown");
        t.Equal("closed>holding holding>typing typing>shown", string.Join(" ", changes), "the node's signals");
        t.Equal(Fsm.TickMode.Manual, c.MachineNode.Mode, "manual: the controller ticks it once");
    }
}
