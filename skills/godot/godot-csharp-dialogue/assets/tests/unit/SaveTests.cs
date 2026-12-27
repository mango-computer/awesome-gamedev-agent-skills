using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Xunit;

namespace Dialogue.Tests;

/// <summary>Saving in the middle of a conversation and carrying on: the same as if it had never stopped.</summary>
public class SaveTests
{
    private static DialogueGraph Story() => DialogueJson.Parse("""
        { "start": "a", "nodes": {
          "a": { "speaker": "chispa", "line": "Hello[pause=0.3], are you coming?", "choices": [
            { "id": "yes", "text": "Yes", "to": "b", "set": { "trust": "trust + 1" } },
            { "id": "no", "text": "No", "to": "c" } ] },
          "b": { "wait": 0.4, "next": "d" },
          "c": { "await": "door", "next": "d" },
          "d": { "speaker": "chispa", "line": "[speed=0.5]Let's go[/speed], trust level {trust}.", "end": true } } }
        """, "story");

    // What is done at each step: advance, pick the first choice, resume the door or wait a little.
    private static void Step(FlowSim sim, int i)
    {
        switch (i % 4)
        {
            case 0: sim.Flow.Advance(); break;
            case 1: sim.Flow.Choose(i / 4 % 2); break;
            case 2: sim.Flow.Resume("door"); break;
            default: sim.Run(0.1); break;
        }
    }

    private static string Trace(FlowSim sim) =>
        $"{sim.State}|{sim.Model.Visible}|{string.Join(",", sim.Model.Choices.Select(c => c.Id))}|{sim.Story["trust"]}|" +
        string.Join(" ", sim.Log.Select(e => e.ToString()));

    [Fact]
    public void AtEveryStepASavedCopyGoesOnTheSame()
    {
        for (int stop = 0; stop < 40; stop++)
        {
            var original = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 20, Grace = 0.05 });
            original.Flow.Open(Story());
            for (int i = 0; i < stop; i++)
                Step(original, i);
            string json = original.Flow.Snapshot().ToJson();
            var copy = new FlowSim(story: new VariableStore(original.Story.ToDictionary()),
                tuning: new DialogueTuning { CharsPerSecond = 20, Grace = 0.05 });
            copy.Flow.Restore(DialogueSave.FromJson(json), id => id == "story" ? Story() : null);
            Assert.Equal(original.State, copy.State);
            original.Log.Clear();
            copy.Log.Clear();                                   // what was told again on loading
            for (int i = stop; i < 60; i++)
            {
                Step(original, i);
                Step(copy, i);
                Assert.Equal(Trace(original), Trace(copy));
            }
        }
    }

    [Fact]
    public void LoadingRetellsWhereItIsAndEndsTheOneThatWasOpen()
    {
        var original = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 20, Grace = 0 });
        original.Flow.Open(Story());
        original.Flow.Advance();
        original.Run(0.1);
        Assert.Equal("choosing", original.State);
        string json = original.Flow.Snapshot().ToJson();
        var copy = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 20, Grace = 0 });
        copy.Flow.Open(new GraphBuilder("other", "a").Node("a", n => n.Says("x", "Other.").End()).Build());
        copy.Log.Clear();
        copy.Flow.Restore(DialogueSave.FromJson(json), id => Story());
        Assert.Equal("Ended Started LineStarted LineCompleted ChoicesOffered", copy.Kinds());
        Assert.Equal("restored", copy.Of<DialogueEnded>().Single().Reason);
        Assert.Equal(copy.Model.Line.Length, copy.Of<TextRevealed>().Single().Visible);
        Assert.Equal(new[] { "yes", "no" }, copy.Of<ChoicesOffered>().Single().Choices.Select(c => c.Id));
    }

    [Fact]
    public void ASaveFromAHandlerIsRefused()
    {
        var sim = new FlowSim();
        System.Exception error = null;
        sim.Flow.Emitted += _ =>
        {
            try { sim.Flow.Snapshot(); }
            catch (System.InvalidOperationException e) { error = e; }
        };
        sim.Flow.Open(new GraphBuilder("x", "a").Node("a", n => n.Says("x", "Hello.").End()).Build());
        Assert.NotNull(error);
    }
}
