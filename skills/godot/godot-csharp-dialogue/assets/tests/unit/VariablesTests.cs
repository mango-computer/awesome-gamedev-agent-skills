using System.Collections.Generic;
using Dialogue;
using Xunit;

namespace Dialogue.Tests;

/// <summary>The story's variables (the dialogue writes them) and the game's (it only reads them).</summary>
public class VariablesTests
{
    [Fact]
    public void TheStoryHasOnlyWhatItDeclaresAndNumbersAreDoubles()
    {
        var story = new VariableStore(new Dictionary<string, object> { ["trust"] = 0, ["met"] = false, ["choice"] = "" });
        Assert.Equal(0.0, story["trust"]);
        story.Set("trust", 3);
        Assert.Equal(3.0, story["trust"]);
        Assert.Throws<DialogueRuntimeException>(() => story.Set("typo", 1));
        Assert.Throws<DialogueRuntimeException>(() => story.Set("met", 1));   // changes type
    }

    [Fact]
    public void TheStoryWinsOverTheGameAndTheGameIsReadOnly()
    {
        var story = new VariableStore(new Dictionary<string, object> { ["scrap"] = 1 });
        int scrap = 50;
        var game = new FuncVariables(name => name == "scrap" || name == "health" ? (name == "scrap" ? scrap : 3) : null);
        var all = new LayeredVariables(story, game);
        Assert.True(all.TryGet("scrap", out object value) && (double)value == 1.0);
        Assert.True(all.TryGet("health", out value) && (double)value == 3.0);
        Assert.False(all.TryGet("nope", out _));
        scrap = 7;                                   // the game is read on every query
        Assert.True(game.TryGet("scrap", out value) && (double)value == 7.0);
    }

    [Fact]
    public void ASetIsAtomicTheValuesAreComputedFirst()
    {
        var story = new VariableStore(new Dictionary<string, object> { ["a"] = 1, ["b"] = 2 });
        story.Apply(new Dictionary<string, string> { ["a"] = "b", ["b"] = "a" }, story);
        Assert.Equal((2.0, 1.0), ((double)story["a"], (double)story["b"]));
    }

    [Fact]
    public void ChangesAreReportedOncePerVariable()
    {
        var story = new VariableStore(new Dictionary<string, object> { ["a"] = 1, ["b"] = 2 });
        var changed = new List<(string, object)>();
        story.Changed += (name, value) => changed.Add((name, value));
        story.Apply(new Dictionary<string, string> { ["a"] = "5", ["b"] = "2" }, story);
        Assert.Equal(new[] { ("a", (object)5.0) }, changed);       // b was already 2: no notice
    }
}
