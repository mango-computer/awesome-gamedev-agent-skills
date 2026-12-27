using System.Threading.Tasks;
using Dialogue;
using Fsm;
using Godot;

namespace Dialogue.Tests;

/// <summary>
/// `$` values in a scene: a machine registered from code with its context, exported sources (a
/// StateMachineNode and any node, with a StringName that arrives as text), the dialogue's own machine
/// as `$dialogue`, and a typo caught when the dialogue opens.
/// </summary>
public partial class MachineValuesNodeTests
{
    public sealed class Lamp
    {
        public float Charge { get; set; } = 0.75f;
    }

    public readonly record struct Toggle;

    public sealed class OffState : State<Lamp>
    {
        protected override void Entries(StateEntries<Lamp> enter) => enter.From("on").On<Toggle>().Because("toggle");
    }

    public sealed class OnState : State<Lamp>
    {
        public int Watts { get; set; } = 40;

        protected override void Entries(StateEntries<Lamp> enter) => enter.From("off").On<Toggle>().Because("toggle");
    }

    public partial class Scoreboard : Node
    {
        public int Score { get; set; } = 12;
    }

    private static StateMachine<Lamp> LampMachine(Lamp lamp)
    {
        var machine = new StateMachine<Lamp>("lamp", lamp);
        machine.Add("off", new OffState(), initial: true);
        machine.Add("on", new OnState());
        machine.Start();
        return machine;
    }

    private static DialogueGraph Say(string id, string line) =>
        new GraphBuilder(id, "a").Node("a", n => n.Says("cargo", line).End()).Build();

    private static DialogueController Controller(TestContext t, Godot.Collections.Dictionary<string, Node> sources = null)
    {
        var controller = new DialogueController { Tuning = new DialogueTuningResource { CharsPerSecond = 400, Grace = 0 } };
        if (sources != null)
            controller.ValueSources = sources;
        t.Scratch.AddChild(controller);
        return controller;
    }

    [GodotTest]
    public static async Task AMachineRegisteredInCodeIsReadWithItsContext(TestContext t)
    {
        var lamp = new Lamp();
        StateMachine<Lamp> machine = LampMachine(lamp);
        DialogueController c = Controller(t);
        c.Values.Add("lamp", machine, lamp);
        string said = null;
        c.LineStarted += (speaker, mood, text, length) => said = text;
        machine.Send(new Toggle());
        t.Check(c.StartGraph(Say("lamp_talk", "The lamp is $lamp.state at {$lamp.Charge + 0.25} using $lamp.on.Watts W, node $dialogue.NodeId.")), "it opens");
        await t.ProcessFrames(1);
        t.Equal("The lamp is on at 1 using 40 W, node a.", said, "the line");
    }

    [GodotTest]
    public static async Task ExportedSourcesAreAStateMachineNodeAndAnyNode(TestContext t)
    {
        var brainNode = new StateMachineNode { Name = "LampBrain" };
        var board = new Scoreboard { Name = "Board" };
        t.Scratch.AddChild(brainNode);
        t.Scratch.AddChild(board);
        brainNode.Run(LampMachine(new Lamp()));
        DialogueController c = Controller(t, new Godot.Collections.Dictionary<string, Node> { ["brain"] = brainNode, ["board"] = board });
        string said = null;
        c.LineStarted += (speaker, mood, text, length) => said = text;
        t.Check(c.StartGraph(Say("board_talk", "$board.Name has $board.Score; the lamp is $brain.state.")), "it opens");
        await t.ProcessFrames(1);
        t.Equal("Board has 12; the lamp is off.", said, "a node's StringName arrives as text");
    }

    [GodotTest]
    public static async Task ATypoIsRefusedWhenTheDialogueOpens(TestContext t)
    {
        var lamp = new Lamp();
        DialogueController c = Controller(t);
        c.Values.Add("lamp", LampMachine(lamp), lamp);
        t.Check(!c.StartGraph(Say("broken", "Charge $lamp.Charg.")), "refused");
        t.Check(c.LastIssues.Count == 1 && c.LastIssues[0].Message.Contains("'$lamp.Charg'"), $"the issue names it: {string.Join("; ", c.LastIssues)}");
        t.Check(!c.IsOpen, "closed");
        await t.ProcessFrames(1);
    }
}
