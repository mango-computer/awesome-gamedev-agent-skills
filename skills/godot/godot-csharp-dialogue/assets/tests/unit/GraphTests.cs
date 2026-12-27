using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Xunit;

namespace Dialogue.Tests;

/// <summary>Conversations: in JSON or in code, and what the validator finds before playing.</summary>
public class GraphTests
{
    private const string Shop = """
        {
          // A small shop.
          "start": "entrance",
          "nodes": {
            "entrance": { "branch": [ { "if": "met", "to": "greeting" }, { "to": "intro" } ] },
            "intro": { "speaker": "cargo", "mood": "happy", "line": "I'm Cargo.", "set": { "met": true }, "next": "shop" },
            "greeting": { "speaker": "cargo", "line": "You carry {scrap}.", "next": "shop" },
            "shop": { "speaker": "cargo", "line": "What'll it be?", "choices": [
              { "id": "buy", "text": "Upgrade ({cost})", "if": "scrap >= cost", "to": "bought", "do": ["buy:blaster"] },
              { "text": "Bye", "to": "bye", "set": { "trust": "trust + 1" } }
            ] },
            "bought": { "do": ["sound:coin"], "wait": 0.5, "next": "thanks" },
            "thanks": { "speaker": "cargo", "line": "You have {scrap} left.", "await": "anim_done", "next": "shop" },
            "bye": { "speaker": "cargo", "line": "Come back soon!", "end": true }
          }
        }
        """;

    private static ValidationOptions Options() => new()
    {
        StoryVariables = new HashSet<string> { "met", "trust" },
        GameVariables = new HashSet<string> { "scrap", "cost" },
        Commands = new HashSet<string> { "buy", "sound" },
        Speakers = new HashSet<string> { "cargo" },
    };

    [Fact]
    public void JsonLoadsEveryField()
    {
        DialogueGraph g = DialogueJson.Parse(Shop, "shop");
        Assert.Equal(("shop", "entrance", 7), (g.Id, g.Start, g.Nodes.Count));
        DialogueNode intro = g.Nodes["intro"];
        Assert.Equal(("cargo", "happy", "I'm Cargo.", "shop"), (intro.Speaker, intro.Mood, intro.Line, intro.Next));
        Assert.Equal("true", intro.Set["met"]);                 // a JSON literal becomes an expression
        DialogueChoice buy = g.Nodes["shop"].Choices[0];
        Assert.Equal(("buy", "scrap >= cost", "bought"), (buy.Id, buy.If, buy.To));
        Assert.Equal(new[] { "buy:blaster" }, buy.Do);
        Assert.Equal((0.5, "thanks"), (g.Nodes["bought"].Wait, g.Nodes["bought"].Next));
        Assert.Equal("anim_done", g.Nodes["thanks"].Await);
        Assert.True(g.Nodes["bye"].End);
        Assert.Null(g.Nodes["entrance"].Branch[1].If);
    }

    [Fact]
    public void BrokenJsonSaysWhere()
    {
        var error = Assert.Throws<DialogueFormatException>(() => DialogueJson.Parse("{ \"start\": 3 }", "bad"));
        Assert.Contains("bad", error.Message);
    }

    [Fact]
    public void TheShopIsValid() => Assert.Empty(GraphValidator.Validate(DialogueJson.Parse(Shop, "shop"), Options()));

    [Fact]
    public void TheBuilderWritesTheSameGraphInCode()
    {
        DialogueGraph g = new GraphBuilder("demo", "hello")
            .Node("hello", n => n.Says("chispa", "Hello, {name}.").Mood("happy").Next("question"))
            .Node("question", n => n.Says("chispa", "Coming along?")
                .Choice("Yes", "go", @if: "trust > 0", set: new() { ["trust"] = "trust + 1" }, @do: new[] { "door:open" }, id: "yes")
                .Choice("No", "stay"))
            .Node("go", n => n.Says("chispa", "Let's go!").End())
            .Node("stay", n => n.Wait(1.0).Next("hello"))
            .Build();
        Assert.Equal(("demo", "hello", 4), (g.Id, g.Start, g.Nodes.Count));
        DialogueChoice yes = g.Nodes["question"].Choices[0];
        Assert.Equal(("yes", "go", "trust > 0", "trust + 1", "door:open"), (yes.Id, yes.To, yes.If, yes.Set["trust"], yes.Do[0]));
        Assert.Equal("happy", g.Nodes["hello"].Mood);
        Assert.Equal(1.0, g.Nodes["stay"].Wait);
    }

    private static List<string> Problems(string json, ValidationOptions options = null) =>
        GraphValidator.Validate(DialogueJson.Parse(json, "t"), options).Select(i => $"{i.Severity}:{i.Node}:{i.Message}").ToList();

    [Fact]
    public void TheValidatorFindsBrokenGraphs()
    {
        Assert.Contains(Problems("""{ "start": "x", "nodes": { "a": { "end": true } } }"""), p => p.StartsWith("Error::") && p.Contains("start"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi", "next": "nope" } } }"""), p => p.StartsWith("Error:a:") && p.Contains("nope"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi" } } }"""), p => p.StartsWith("Error:a:") && p.Contains("exit"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi", "next": "a", "end": true } } }"""), p => p.StartsWith("Error:a:") && p.Contains("exit"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi", "choices": [] } } }"""), p => p.Contains("no choices"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi", "choices": [ { "id": "x", "text": "1", "to": "a" }, { "id": "x", "text": "2", "to": "a" } ] } } }"""), p => p.Contains("twice"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi {scrap", "end": true } } }"""), p => p.StartsWith("Error:a:") && p.Contains("brace"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi", "choices": [ { "text": "x", "if": "scrap >", "to": "a" } ] } } }"""), p => p.Contains("scrap >"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "line": "hi [pause=x]", "end": true } } }"""), p => p.Contains("pause"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "wait": 1, "end": true } } }"""), p => p.Contains("wait"));
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "end": true }, "lost": { "end": true } } }"""), p => p.StartsWith("Warning:lost:"));
    }

    [Fact]
    public void ASilentCycleWouldNeverStop()
    {
        var problems = Problems("""
            { "start": "a", "nodes": {
              "a": { "set": { "n": "n + 1" }, "next": "b" },
              "b": { "branch": [ { "if": "n > 3", "to": "c" }, { "to": "a" } ] },
              "c": { "line": "the end", "end": true } } }
            """);
        Assert.Contains(problems, p => p.StartsWith("Error:") && p.Contains("silent cycle"));
        Assert.DoesNotContain(Problems("""
            { "start": "a", "nodes": { "a": { "line": "again", "next": "b" }, "b": { "next": "a" } } }
            """), p => p.Contains("silent cycle"));                     // one line per lap: the player advances
    }

    [Fact]
    public void WithOptionsItChecksNamesCommandsAndSpeakers()
    {
        var problems = Problems("""
            { "start": "a", "nodes": { "a": {
              "speaker": "nobody", "line": "{typo}", "set": { "scrap": "1", "ghost": "2" }, "do": ["explode:now"],
              "choices": [ { "text": "x", "if": "unknown > 1", "to": "b" } ] },
              "b": { "end": true } } }
            """, Options());
        Assert.Contains(problems, p => p.Contains("nobody"));
        Assert.Contains(problems, p => p.Contains("typo"));
        Assert.Contains(problems, p => p.Contains("scrap") && p.Contains("read-only"));
        Assert.Contains(problems, p => p.Contains("ghost"));
        Assert.Contains(problems, p => p.Contains("explode"));
        Assert.Contains(problems, p => p.Contains("unknown"));
    }

    [Fact]
    public void ABranchWithoutADefaultIsAWarning() =>
        Assert.Contains(Problems("""{ "start": "a", "nodes": { "a": { "branch": [ { "if": "true", "to": "b" } ] }, "b": { "end": true } } }"""),
            p => p.StartsWith("Warning:a:") && p.Contains("default"));
}
