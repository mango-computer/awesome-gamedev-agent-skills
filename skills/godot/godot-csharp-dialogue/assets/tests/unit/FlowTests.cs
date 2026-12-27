using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Fsm;
using Xunit;

namespace Dialogue.Tests;

/// <summary>The flow of a conversation: typing, advancing, choosing, commands, waits, closing.</summary>
public class FlowTests
{
    private static DialogueGraph TwoLines() => new GraphBuilder("two", "a")
        .Node("a", n => n.Says("chispa", "Hello.").Mood("happy").Next("b"))
        .Node("b", n => n.Says("chispa", "Goodbye.").End())
        .Build();

    [Fact]
    public void ALineTypesOverTimeThenWaitsForTheReader()
    {
        var sim = new FlowSim();
        Assert.Equal(SendResult.Transitioned, sim.Flow.Open(TwoLines()));
        Assert.Equal("typing", sim.State);
        LineStarted line = sim.Of<LineStarted>().Single();
        Assert.Equal(("a", "chispa", "happy", "Hello.", 6), (line.Node, line.Speaker, line.Mood, line.Text.Display, line.Text.Length));
        sim.Run(2 * FlowSim.Frame);
        Assert.InRange(sim.Model.Visible, 1, 4);                   // 60 runes/s: only a few so far
        sim.RunUntil("shown");
        Assert.Equal(6, sim.Model.Visible);
        Assert.Single(sim.Of<LineCompleted>());
        var revealed = sim.Of<TextRevealed>().Select(r => r.Visible).ToList();
        Assert.Equal(revealed.OrderBy(v => v), revealed);         // never goes down
        Assert.Equal(6, revealed[^1]);
    }

    [Fact]
    public void AdvanceShowsTheWholeLineFirstAndGoesOnOnlyWithAnotherPress()
    {
        var sim = new FlowSim();
        sim.Flow.Open(TwoLines());
        Assert.Equal(SendResult.Handled, sim.Flow.Advance());
        Assert.Equal((6, "typing"), (sim.Model.Visible, sim.State));   // whole, but the step to shown is the next tick
        sim.Flow.Tick(FlowSim.Frame);
        Assert.Equal("shown", sim.State);
        sim.Flow.Advance();
        Assert.Equal(new[] { "Hello.", "Goodbye." }, sim.Lines());
        sim.RunUntil("shown");
        sim.Flow.Advance();
        Assert.Equal("closed", sim.State);
        Assert.Equal("Started LineStarted LineCompleted LineStarted LineCompleted Ended", sim.Kinds());
        Assert.Equal("end", sim.Of<DialogueEnded>().Single().Reason);
    }

    private static DialogueGraph Shop() => DialogueJson.Parse("""
        { "start": "shop", "nodes": {
          "shop": { "speaker": "cargo", "line": "You have {scrap}.", "choices": [
            { "id": "buy", "text": "Buy (10)", "if": "scrap >= 10", "to": "bought", "do": ["buy:blaster"], "set": { "trust": "trust + 1" } },
            { "id": "rich", "text": "Everything", "if": "scrap >= 1000", "to": "bought" },
            { "id": "bye", "text": "Bye", "to": "bye" } ] },
          "bought": { "speaker": "cargo", "line": "You have {scrap} left.", "next": "shop" },
          "bye": { "speaker": "cargo", "line": "Come back!", "end": true } } }
        """, "shop");

    private static (FlowSim Sim, Dictionary<string, object> Game) ShopSim()
    {
        var game = new Dictionary<string, object> { ["scrap"] = 25 };
        var sim = new FlowSim(game: new FuncVariables(name => game.TryGetValue(name, out object v) ? v : null));
        // The game handles the command: the purchase deducts the scrap.
        sim.Flow.Emitted += e =>
        {
            if (e is CommandIssued { Name: "buy" })
                game["scrap"] = (int)game["scrap"] - 10;
        };
        return (sim, game);
    }

    [Fact]
    public void ChoicesOfferOnlyWhatHoldsAndACommandRunsBeforeTheNextLineReads()
    {
        var (sim, game) = ShopSim();
        sim.Flow.Open(Shop());
        sim.RunUntil("choosing");
        Assert.Equal(new[] { "buy", "bye" }, sim.Model.Choices.Select(c => c.Id));
        Assert.Equal("Buy (10)", sim.Of<ChoicesOffered>().Single().Choices[0].Text);
        Assert.Equal(SendResult.Unhandled, sim.Flow.Choose(5));    // there is no fifth choice
        Assert.Equal(SendResult.Handled, sim.Flow.Choose(0));
        Assert.Equal(("buy", 0), (sim.Of<ChoiceMade>().Single().Id, sim.Of<ChoiceMade>().Single().Index));
        Assert.Equal("You have 15 left.", sim.Lines()[^1]);          // the command was handled before reading
        Assert.Equal(1.0, sim.Story["trust"]);
        int command = sim.Log.FindIndex(e => e is CommandIssued);
        Assert.True(command < sim.Log.FindLastIndex(e => e is LineStarted), "the command comes before the next line");
        sim.RunUntil("shown");
        sim.Flow.Advance();
        sim.RunUntil("choosing");
        sim.Flow.Choose(0);
        Assert.Equal("You have 5 left.", sim.Lines()[^1]);
        sim.RunUntil("shown");
        sim.Flow.Advance();
        sim.RunUntil("choosing");
        Assert.Equal(new[] { "bye" }, sim.Model.Choices.Select(c => c.Id));   // not enough scrap for it any more
    }

    [Fact]
    public void TwoChoiceNodesInARowEachOfferTheirOwnChoices()
    {
        var graph = new GraphBuilder("menus", "first")
            .Node("first", n => n.Choice("A", "second").Choice("B", "second"))
            .Node("second", n => n.Choice("C", "last").Choice("D", "last").Choice("E", "last"))
            .Node("last", n => n.Says("x", "The end.").End())
            .Build();
        var sim = new FlowSim();
        sim.Flow.Open(graph);
        Assert.Equal(("choosing", 2), (sim.State, sim.Model.Choices.Count));
        sim.Flow.Choose(1);
        Assert.Equal(("choosing", 3), (sim.State, sim.Model.Choices.Count));   // restarts with its own
        Assert.Equal(new[] { "C", "D", "E" }, sim.Of<ChoicesOffered>().Last().Choices.Select(c => c.Text));
        Assert.Equal(new[] { "choosing>choosing" }, sim.Flow.Machine.Log.Records
            .Where(r => r.Kind == TransitionKind.Restart).Select(r => $"{r.From}>{r.To}"));
    }

    [Fact]
    public void TwoWaitsInARowEachLastTheirTime()
    {
        var graph = new GraphBuilder("waits", "w1")
            .Node("w1", n => n.Wait(0.5).Next("w2"))
            .Node("w2", n => n.Wait(0.5).Next("done"))
            .Node("done", n => n.Says("x", "Done.").End())
            .Build();
        var sim = new FlowSim();
        sim.Flow.Open(graph);
        Assert.Equal("holding", sim.State);
        sim.Run(0.6);
        Assert.Equal(("holding", 2), (sim.State, sim.Of<WaitStarted>().Count()));   // the second one started from zero
        Assert.Empty(sim.Lines());
        sim.Run(0.5);
        Assert.Equal(new[] { "Done." }, sim.Lines());
    }

    [Fact]
    public void AnAwaitHoldsUntilTheGameResumesItsName()
    {
        var graph = new GraphBuilder("cut", "a")
            .Node("a", n => n.Await("door_open").Next("b"))
            .Node("b", n => n.Says("x", "Come in.").End())
            .Build();
        var sim = new FlowSim();
        sim.Flow.Open(graph);
        sim.Run(5.0);
        Assert.Equal("holding", sim.State);
        Assert.Equal("door_open", sim.Of<WaitStarted>().Single().Await);
        Assert.Equal(SendResult.Unhandled, sim.Flow.Resume("other"));
        Assert.Equal(SendResult.Handled, sim.Flow.Resume("door_open"));
        Assert.Equal("typing", sim.State);
    }

    [Fact]
    public void AResumeThatComesBeforeItsAwaitIsRemembered()
    {
        // The game opens the door when it receives the command, before the cursor reaches the await that waits for it.
        var graph = new GraphBuilder("door", "a")
            .Node("a", n => n.Do("open_door").Next("b"))
            .Node("b", n => n.Await("door_open").Next("c"))
            .Node("c", n => n.Says("x", "Come in.").End())
            .Build();
        var sim = new FlowSim();
        sim.Flow.Emitted += e =>
        {
            if (e is CommandIssued { Name: "open_door" })
                Assert.Equal(SendResult.Queued, sim.Flow.Resume("door_open"));
        };
        sim.Flow.Open(graph);
        Assert.Equal(("typing", "Come in."), (sim.State, sim.Lines().Single()));
        Assert.Empty(sim.Model.Latched);
        // Remembered only within this conversation.
        sim.Flow.Close();
        sim.Flow.Open(new GraphBuilder("x", "a").Node("a", n => n.Says("x", "Hello.").Next("b")).Node("b", n => n.Await("bell").Next("c")).Node("c", n => n.End()).Build());
        sim.Flow.Resume("bell");
        sim.Flow.Close();
        sim.Flow.Open(new GraphBuilder("y", "a").Node("a", n => n.Await("bell").Next("b")).Node("b", n => n.End()).Build());
        Assert.Equal("holding", sim.State);
    }

    [Fact]
    public void ThePressThatOpenedItIsSwallowedDuringTheGrace()
    {
        var sim = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 10, Grace = 0.2 });
        sim.Flow.Open(TwoLines());
        Assert.Equal(SendResult.Handled, sim.Flow.Advance());       // handled (does not reach the world)…
        Assert.Equal(0, sim.Model.Visible);                          // …but did nothing
        sim.Run(0.25);
        Assert.InRange(sim.Model.Visible, 1, 3);
        sim.Flow.Advance();                                          // once the grace is over, it does
        Assert.Equal(6, sim.Model.Visible);
    }

    [Fact]
    public void ACloseFromACommandStopsBeforeTheNextNodeChangesAnything()
    {
        var graph = new GraphBuilder("halt", "a")
            .Node("a", n => n.Do("stop").Next("b"))
            .Node("b", n => n.Set("met", "true").Do("never").Next("c"))
            .Node("c", n => n.Says("x", "Never reached.").End())
            .Build();
        var sim = new FlowSim();
        sim.Flow.Emitted += e =>
        {
            if (e is CommandIssued { Name: "stop" })
                Assert.Equal(SendResult.Queued, sim.Flow.Close("cutscene"));
        };
        sim.Flow.Open(graph);
        Assert.Equal("closed", sim.State);
        Assert.Equal(false, sim.Story["met"]);
        Assert.DoesNotContain(sim.Of<CommandIssued>(), c => c.Name == "never");
        Assert.Equal("cutscene", sim.Of<DialogueEnded>().Single().Reason);
    }

    [Fact]
    public void OpeningAnotherFromTheEndedSignalStartsItCleanly()
    {
        var sim = new FlowSim();
        bool chained = false;
        sim.Flow.Emitted += e =>
        {
            if (e is DialogueEnded && !chained)
            {
                chained = true;
                sim.Flow.Open(TwoLines());
            }
        };
        sim.Flow.Open(new GraphBuilder("short", "a").Node("a", n => n.Says("x", "One.").End()).Build());
        sim.Flow.Advance();
        sim.Flow.Tick(FlowSim.Frame);
        sim.Flow.Advance();
        Assert.Equal("typing", sim.State);
        Assert.Equal("Started LineStarted LineCompleted Ended Started LineStarted", sim.Kinds());
        var serials = sim.Log.Select(e => e.Serial).Distinct().ToList();
        Assert.Equal(new[] { 1, 2 }, serials);
    }

    [Fact]
    public void OpeningWhileOpenReplacesOrRefusesByPolicy()
    {
        var sim = new FlowSim();
        DialogueGraph other = new GraphBuilder("other", "a").Node("a", n => n.Says("x", "Another.").End()).Build();
        sim.Flow.Open(TwoLines());
        Assert.Equal(SendResult.Transitioned, sim.Flow.Open(other));     // Replace, by default
        Assert.Equal("replaced", sim.Of<DialogueEnded>().Single().Reason);
        Assert.Equal(("other", "Another."), (sim.Model.Graph.Id, sim.Lines()[^1]));

        var strict = new FlowSim(new DialogueFlow(new DialogueModel(new DialogueTuning { Grace = 0 }, new VariableStore()))
        {
            OpenPolicy = OpenPolicy.Refuse,
        });
        strict.Flow.Open(TwoLines());
        Assert.Equal(SendResult.Unhandled, strict.Flow.Open(other));
        Assert.Equal(("two", 1), (strict.Model.Graph.Id, strict.Of<DialogueStarted>().Count()));
    }

    [Fact]
    public void NoChoiceLeftOrNoBranchCaseEndsWithAnError()
    {
        var sim = new FlowSim();
        sim.Flow.Open(new GraphBuilder("dead", "a").Node("a", n => n.Choice("Rich", "a", @if: "trust > 99")).Build());
        Assert.Equal(("closed", "error"), (sim.State, sim.Of<DialogueEnded>().Single().Reason));
        Assert.Contains("no choice", sim.Model.LastError);
        sim.Flow.Open(new GraphBuilder("lost", "a").Node("a", n => n.Branch("a", @if: "met")).Build());
        Assert.Equal("error", sim.Of<DialogueEnded>().Last().Reason);
    }

    [Fact]
    public void PausesHoldTheTypingAndSpeedChangesIt()
    {
        var sim = new FlowSim();                                     // 60 runes/s
        sim.Flow.Open(new GraphBuilder("p", "a").Node("a", n => n.Says("x", "Ab[pause=0.5]cd").End()).Build());
        sim.Run(0.1);
        Assert.Equal(2, sim.Model.Visible);                          // in the pause
        sim.Run(0.5);
        Assert.Equal(4, sim.Model.Visible);
        var slow = new FlowSim();
        slow.Flow.Open(new GraphBuilder("s", "a").Node("a", n => n.Says("x", "[speed=0.1]abcdef").End()).Build());
        slow.Run(0.5);
        Assert.InRange(slow.Model.Visible, 2, 4);                    // 6 runes/s
    }

    [Fact]
    public void InstantTextAndAutoModeAreThePlayersSettings()
    {
        var sim = new FlowSim();
        sim.Model.Settings.InstantText = true;
        sim.Model.Settings.Auto = true;
        sim.Model.Tuning.AutoDelay = 0.5;
        sim.Flow.Open(TwoLines());
        Assert.Equal(6, sim.Model.Visible);
        sim.Run(0.4);
        Assert.Equal(new[] { "Hello." }, sim.Lines());
        sim.Run(0.3);
        Assert.Equal(new[] { "Hello.", "Goodbye." }, sim.Lines());
        sim.Run(1.0);
        Assert.Equal("closed", sim.State);                            // auto mode also closes at the end
    }

    [Fact]
    public void TheTranslatorRunsBeforeTheInterpolation()
    {
        var sim = new FlowSim(game: new DictionaryVariables(new Dictionary<string, object> { ["scrap"] = 4 }));
        sim.Model.Translator = new DictionaryTranslator(new Dictionary<string, string> { ["shop:shop"] = "Your stash: {scrap}." });
        sim.Flow.Open(Shop());
        Assert.Equal("Your stash: 4.", sim.Lines()[0]);
    }

    [Fact]
    public void TheBacklogKeepsTheLastLines()
    {
        var sim = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 60, Grace = 0, Backlog = 2 });
        var graph = new GraphBuilder("many", "1")
            .Node("1", n => n.Says("a", "One.").Next("2"))
            .Node("2", n => n.Says("b", "Two.").Next("3"))
            .Node("3", n => n.Says("a", "Three.").End())
            .Build();
        sim.Flow.Open(graph);
        for (int i = 0; i < 2; i++)
        {
            sim.RunUntil("shown");
            sim.Flow.Advance();
        }
        Assert.Equal(new[] { ("b", "Two."), ("a", "Three.") }, sim.Model.Backlog.Select(l => (l.Speaker, l.Text)));
    }

    [Fact]
    public void VariableChangesAreReported()
    {
        var sim = new FlowSim();
        sim.Flow.Open(new GraphBuilder("v", "a").Node("a", n => n.Set("met", "true").Says("x", "Hello.").End()).Build());
        Assert.Equal(("met", (object)true), (sim.Of<VariableChanged>().Single().Name, sim.Of<VariableChanged>().Single().Value));
    }
}
