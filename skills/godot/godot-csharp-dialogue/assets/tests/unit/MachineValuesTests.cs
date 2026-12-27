using System;
using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Fsm;
using Xunit;

namespace Dialogue.Tests;

/// <summary>
/// `$` in text, expressions and conditions: values of a game machine (its states and its context) or
/// of an object, read through their getters, read-only and validated when a conversation opens.
/// </summary>
public class MachineValuesTests
{
    public enum Gear { Eco, Turbo }

    public sealed class Arm
    {
        public int Grip { get; set; } = 3;
    }

    public sealed class Robot
    {
        public float Battery { get; set; } = 72.5f;
        public Gear Gear { get; set; } = Gear.Eco;
        public Arm Arm { get; } = new();
        public Arm Spare { get; set; }
        public int Trips = 4;
        public string Sensor => throw new InvalidOperationException("sensor offline");
        public string time => "the context's";                 // a built-in name wins over it
    }

    public readonly record struct Plug;

    public sealed class WorkingState : State<Robot>
    {
        public int Boxes { get; set; } = 2;
    }

    public sealed class ChargingState : State<Robot>
    {
        public double Rate { get; set; } = 1.5;

        protected override void Entries(StateEntries<Robot> enter) => enter.From("working").On<Plug>().Because("plug");
    }

    private static (StateMachine<Robot> Machine, Robot Robot) Machine()
    {
        var robot = new Robot();
        var machine = new StateMachine<Robot>("robot", robot);
        machine.Add("active", new EmptyState());
        machine.Add("working", new WorkingState(), parent: "active", initial: true);
        machine.Add("charging", new ChargingState(), parent: "active");
        machine.Start();
        return (machine, robot);
    }

    private sealed class EmptyState : State<Robot>
    {
    }

    private static FlowSim Sim(MachineValues values) =>
        new(game: values, tuning: new DialogueTuning { CharsPerSecond = 1000, Grace = 0 });

    private static MachineValues Values(StateMachine<Robot> machine, Robot robot)
    {
        var values = new MachineValues();
        values.Add("robot", machine, robot);
        return values;
    }

    private static DialogueGraph Say(string line) =>
        new GraphBuilder("t", "a").Node("a", n => n.Says("cargo", line).End()).Build();

    private static string Shown(FlowSim sim, DialogueGraph graph)
    {
        sim.Flow.Open(graph);
        Assert.Null(sim.Model.LastError);
        return sim.Model.Line.Display;
    }

    [Fact]
    public void TheTextReadsTheContextTheStatesAndTheBuiltIns()
    {
        var (machine, robot) = Machine();
        var sim = Sim(Values(machine, robot));
        string line = Shown(sim, Say("Battery $robot.Battery% in $robot.state ($robot.path), $robot.working.Boxes boxes, gear $robot.Gear, grip $robot.Arm.Grip, $robot.Trips trips."));
        Assert.Equal($"Battery 72.5% in working ({machine.CurrentPath}), 2 boxes, gear Eco, grip 3, 4 trips.", line);
    }

    [Fact]
    public void ADollarNotFollowedByALetterIsTextAndTwoAreOne()
    {
        var (machine, robot) = Machine();
        var sim = Sim(Values(machine, robot));
        Assert.Equal("It costs $5, $robot is a name, and the grip is 3. Done.",
            Shown(sim, Say("It costs $5, $$robot is a name, and the grip is $robot.Arm.Grip. Done.")));
    }

    [Fact]
    public void ExpressionsAndConditionsReadThemToo()
    {
        var (machine, robot) = Machine();
        robot.Gear = Gear.Turbo;
        machine.Send(new Plug());
        var graph = new GraphBuilder("t", "a")
            .Node("a", n => n.Branch("charging", "$robot.charging and $robot.Gear == 'Turbo'").Branch("other"))
            .Node("charging", n => n.Says("cargo", "{ $robot.Battery + 10 } at {$robot.charging.Rate}/s").End())
            .Node("other", n => n.Says("cargo", "no").End())
            .Build();
        var sim = Sim(Values(machine, robot));
        Assert.Equal("82.5 at 1.5/s", Shown(sim, graph));
    }

    [Fact]
    public void TimeIsTheSecondsInTheCurrentStateAndABuiltInWinsOverTheContext()
    {
        var (machine, robot) = Machine();
        machine.Tick(1.25);
        var sim = Sim(Values(machine, robot));
        Assert.Equal("1.25 s", Shown(sim, Say("$robot.time s")));
    }

    [Fact]
    public void TheValueIsReadWhenTheLineStartsWithItsChoices()
    {
        var (machine, robot) = Machine();
        var graph = new GraphBuilder("t", "a")
            .Node("a", n => n.Says("cargo", "Now $robot.Battery.").Next("b"))
            .Node("b", n => n.Says("cargo", "Then $robot.Battery.").Choice("Charge to $robot.Battery", "c"))
            .Node("c", n => n.Says("cargo", "Bye.").End())
            .Build();
        var sim = new FlowSim(game: Values(machine, robot), tuning: new DialogueTuning { CharsPerSecond = 10, Grace = 0 });
        sim.Flow.Open(graph);
        robot.Battery = 50f;                                       // while the line is being typed
        sim.RunUntil(DialogueIds.Shown);
        Assert.Equal("Now 72.5.", sim.Model.Line.Display);
        robot.Battery = 40f;
        sim.Flow.Advance();
        Assert.Equal("Then 40.", sim.Model.Line.Display);
        robot.Battery = 30f;                                       // the choices were read with their line
        sim.RunUntil(DialogueIds.Choosing);
        Assert.Equal("Charge to 40", sim.Model.Choices.Single().Text);
    }

    [Fact]
    public void AnObjectAndADefaultSourceWork()
    {
        var (machine, robot) = Machine();
        var values = new MachineValues();
        values.Add("", machine, robot);
        values.Add("hud", (object)new Arm { Grip = 9 });
        var sim = Sim(values);
        Assert.Equal("72.5 in working, hud 9", Shown(sim, Say("$Battery in $state, hud $hud.Grip")));
    }

    [Fact]
    public void ALazySourceIsReadEachTimeAndAConverterMakesValuesPlain()
    {
        var (machine, robot) = Machine();
        Robot current = robot;
        var values = new MachineValues { Convert = v => v is Gear g ? "gear " + g.ToString().ToLowerInvariant() : v };
        values.Add("robot", () => machine, () => current);
        var sim = Sim(values);
        Assert.Equal("gear eco", Shown(sim, Say("$robot.Gear")));
        current = new Robot { Gear = Gear.Turbo };
        Assert.Equal("gear turbo", Shown(sim, Say("$robot.Gear")));
    }

    [Theory]
    [InlineData("$robot.Batery", "$robot.Batery")]
    [InlineData("$robot.Sensor", "sensor offline")]
    [InlineData("$robot.Spare.Grip", "null")]
    [InlineData("$nobody.Grip", "$nobody.Grip")]
    public void AnUnreadableValueEndsTheConversationWithTheReason(string name, string reason)
    {
        var (machine, robot) = Machine();
        var sim = Sim(Values(machine, robot));
        sim.Flow.Open(Say("Value: " + name));
        Assert.Equal(DialogueIds.Closed, sim.State);
        Assert.Equal("error", sim.Log.OfType<DialogueEnded>().Single().Reason);
        Assert.Contains(reason, sim.Model.LastError);
    }

    [Fact]
    public void TheValidatorChecksEveryNameAgainstTheSources()
    {
        var (machine, robot) = Machine();
        var values = Values(machine, robot);
        var options = new ValidationOptions { StoryVariables = new HashSet<string> { "trust" }, MachineValues = values.Knows };
        var good = new GraphBuilder("t", "a")
            .Node("a", n => n.Says("cargo", "$robot.Battery $robot.charging.Rate $robot.Arm.Grip $robot.state").Next("c"))
            .Node("c", n => n.Branch("b", "$robot.charging").Branch("b"))
            .Node("b", n => n.Says("cargo", "{$robot.Spare.Grip} $robot.time").End())
            .Build();
        Assert.Equal(Array.Empty<string>(), GraphValidator.Validate(good, options).Where(i => i.Severity == Severity.Error).Select(i => i.Message));

        var bad = new GraphBuilder("t", "a")
            .Node("a", n => n.Says("cargo", "$robot.Batery and $nobody.X").Set("$robot.Battery", "1").End())
            .Build();
        string[] errors = GraphValidator.Validate(bad, options).Where(i => i.Severity == Severity.Error).Select(i => i.Message).ToArray();
        Assert.Contains(errors, e => e.Contains("'$robot.Batery'"));
        Assert.Contains(errors, e => e.Contains("'$nobody.X'"));
        Assert.Contains(errors, e => e.Contains("'$robot.Battery'") && e.Contains("read-only"));
    }

    [Fact]
    public void WithoutSourcesADollarNameIsAnErrorWhenNamesAreChecked()
    {
        var options = new ValidationOptions { StoryVariables = new HashSet<string>() };
        Assert.Contains(GraphValidator.Validate(Say("$robot.Battery"), options), i => i.Severity == Severity.Error && i.Message.Contains("$robot.Battery"));
        Assert.DoesNotContain(GraphValidator.Validate(Say("$robot.Battery")), i => i.Severity == Severity.Error);
    }

    [Fact]
    public void ALoadedLineKeepsTheValueItWasSaidWith()
    {
        var (machine, robot) = Machine();
        var values = Values(machine, robot);
        var sim = new FlowSim(game: values, tuning: new DialogueTuning { CharsPerSecond = 10, Grace = 0 });
        DialogueGraph graph = Say("Battery $robot.Battery now.");
        sim.Flow.Open(graph);
        sim.Run(0.3);
        DialogueSave save = sim.Flow.Snapshot();
        robot.Battery = 1f;
        var other = new FlowSim(game: values, tuning: new DialogueTuning { CharsPerSecond = 10, Grace = 0 });
        other.Flow.Restore(DialogueSave.FromJson(save.ToJson()), _ => graph);
        Assert.Equal("Battery 72.5 now.", other.Model.Line.Display);
    }

    [Fact]
    public void TheNamesOfAnExpressionIncludeTheDollarNames()
    {
        Assert.Equal(new[] { "$robot.Arm.Grip", "trust" }, Expr.Parse("$robot.Arm.Grip + trust").Names.OrderBy(n => n, StringComparer.Ordinal));
    }
}
