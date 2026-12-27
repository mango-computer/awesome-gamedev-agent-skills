using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Xunit;

namespace Dialogue.Tests;

/// <summary>
/// The whole text: each tag counts what Godot 4.8 counts (measured against GetTotalCharacterCount),
/// with two texts apart: Counted (aligned with VisibleCharacters, for pauses) and Plain (the readable
/// one, for the backlog); registered custom effects; the validator's warning for a tag that will show
/// as text; and the inline conditional `c ? a : b`.
/// </summary>
public class TextTagTests
{
    [Theory]
    [InlineData("Image: [img]res://a.png[/img] end.", 13, "Image: ￼ end.", "Image:  end.")]
    [InlineData("Image: [img=32x32]res://a.png[/img] end.", 13, "Image: ￼ end.", "Image:  end.")]
    [InlineData("Image: [img width=32 color=#ff0000]res://a.png[/img] end.", 13, "Image: ￼ end.", "Image:  end.")]
    [InlineData("Break[br]here.", 11, "Break\nhere.", "Break\nhere.")]
    [InlineData("Two[br][br]breaks.", 12, "Two\n\nbreaks.", "Two\n\nbreaks.")]
    [InlineData("Before[hr]after.", 13, "Before\nafter.", "Before\nafter.")]
    [InlineData("Heart [char=2665] here.", 13, "Heart ♥ here.", "Heart ♥ here.")]
    [InlineData("Face [char=1F600].", 7, "Face 😀.", "Face 😀.")]
    [InlineData("a[lrm]b[zwj]c[shy]d[wj]e", 9, "a‎b‍c­d⁠e", "a‎b‍c­d⁠e")]
    [InlineData("[dropcap]G[/dropcap]reat.", 5, "reat.", "Great.")]
    [InlineData("a[ul]x\ny[/ul]b", 6, "ax\ny\nb", "ax\ny\nb")]
    [InlineData("a[ol type=1]x[/ol]b", 4, "ax\nb", "ax\nb")]
    [InlineData("[ul]a[ul]b[/ul][/ul]", 3, "ab\n", "ab\n")]               // a break unless it already ends with one (measured)
    [InlineData("[ul]a[ul]b[/ul]c[/ul]", 5, "ab\nc\n", "ab\nc\n")]
    [InlineData("[ul]a\n[/ul]x", 3, "a\nx", "a\nx")]
    [InlineData("x[ul][/ul]y", 3, "x\ny", "x\ny")]
    public void EachTagCountsWhatGodotCounts(string text, int length, string counted, string plain)
    {
        LineText line = Markup.Parse(text);
        Assert.Equal(text, line.Display);
        Assert.Equal(length, line.Length);
        Assert.Equal(counted, line.Counted);
        Assert.Equal(plain, line.Plain);
        Assert.Equal(length, line.Counted.EnumerateRunes().Count());
    }

    [Theory]
    [InlineData("Look [img]res://a.png", 6, "Look \uFFFC")]          // unclosed, the rest is the path (measured in Godot)
    [InlineData("Look [dropcap]G", 5, "Look ")]
    [InlineData("x[char=ZZ]y", 3, "x\uFFFDy")]                        // an invalid code is a replacement character
    [InlineData("x[char=D800]y", 3, "x\uFFFDy")]
    public void UnclosedAndInvalidTagsCountLikeGodot(string text, int length, string counted)
    {
        LineText line = Markup.Parse(text);
        Assert.Equal(length, line.Length);
        Assert.Equal(counted, line.Counted);
    }

    [Fact]
    public void APauseAfterAnImageIsCountedAfterIt()
    {
        LineText line = Markup.Parse("[img]res://a.png[/img][pause=0.5]Hi");
        Assert.Equal(new TextPause(1, 0.5), line.Pauses.Single());
        Assert.Equal(3, line.Length);
    }

    [Fact]
    public void ARegisteredEffectTagIsMarkupAndAnUnknownOneIsText()
    {
        const string text = "A [ghost amp=2]spooky[/ghost] word.";
        Assert.Equal("A spooky word.".Length, Markup.Parse(text, new HashSet<string> { "ghost" }).Length);
        Assert.Equal(text.Length, Markup.Parse(text).Length);
        Assert.Equal(new[] { "ghost" }, Markup.UnknownTags(text));
        Assert.Empty(Markup.UnknownTags(text, new HashSet<string> { "ghost" }));
        Assert.Empty(Markup.UnknownTags("[b]x[/b] [img]res://a.png[/img] [pause=1] [speed=2]y[/speed] [lb]z[rb] [char=41]"));
    }

    [Fact]
    public void TheValidatorWarnsAboutABadCharacterCode()
    {
        DialogueGraph graph = new GraphBuilder("t", "a").Node("a", n => n.Says("cargo", "A [char=ZZ] and a [char=2665].").End()).Build();
        Issue warning = GraphValidator.Validate(graph).Single(i => i.Severity == Severity.Warning);
        Assert.Contains("[char=ZZ]", warning.Message);
    }

    [Fact]
    public void TheValidatorWarnsAboutATagThatWillShowAsText()
    {
        DialogueGraph graph = new GraphBuilder("t", "a")
            .Node("a", n => n.Says("cargo", "A [ghost]spooky[/ghost] [b]word[/b].").Choice("[shake]Run[/shake]", "b"))
            .Node("b", n => n.Says("cargo", "Bye.").End())
            .Build();
        Issue[] warnings = GraphValidator.Validate(graph).Where(i => i.Severity == Severity.Warning).ToArray();
        Assert.Contains(warnings, i => i.Message.Contains("[ghost]"));
        Assert.DoesNotContain(warnings, i => i.Message.Contains("[shake]") || i.Message.Contains("[b]"));
        Assert.DoesNotContain(GraphValidator.Validate(graph, new ValidationOptions { MarkupTags = new HashSet<string> { "ghost" } }),
            i => i.Message.Contains("[ghost]"));
    }

    [Fact]
    public void ThePunctuationPauseUsesTheCountedText()
    {
        // L o o k (image) , ...: the comma is the sixth counted rune (the fifth in the readable text).
        var sim = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 10, CommaPause = 1.0, Grace = 0 });
        sim.Flow.Open(new GraphBuilder("t", "a").Node("a", n => n.Says("cargo", "Look[img]res://a.png[/img], here.").End()).Build());
        sim.Run(1.0);
        Assert.Equal(6, sim.Model.Visible);
    }

    [Fact]
    public void TheBacklogKeepsTheReadableText()
    {
        var sim = new FlowSim(tuning: new DialogueTuning { CharsPerSecond = 1000, Grace = 0 });
        sim.Flow.Open(new GraphBuilder("t", "a").Node("a", n => n.Says("cargo", "[dropcap]W[/dropcap]ell, [img]res://a.png[/img]look.").End()).Build());
        Assert.Equal("Well, look.", sim.Model.Backlog.Last().Text);
    }

    private static readonly IVariables Vars = new DictionaryVariables(new Dictionary<string, object>
    {
        ["trust"] = 1, ["scrap"] = 20, ["met"] = true,
    });

    [Theory]
    [InlineData("trust == 1 ? 'time' : 'times'", "time")]
    [InlineData("trust == 2 ? 'time' : 'times'", "times")]
    [InlineData("met and scrap > 10 ? 'rich' : 'poor'", "rich")]
    [InlineData("scrap > 30 ? 'a' : scrap > 10 ? 'b' : 'c'", "b")]
    [InlineData("(trust == 1 ? 2 : 3) + 1", 3.0)]
    [InlineData("true ? 1 : ghost", 1.0)]
    [InlineData("false ? ghost : 2", 2.0)]
    public void TheInlineConditionalPicksOneBranch(string text, object expected) =>
        Assert.Equal(expected, Expr.Eval(text, Vars));

    [Theory]
    [InlineData("met ? 1")]
    [InlineData("met ? : 1")]
    [InlineData("? 1 : 2")]
    public void AnIncompleteConditionalIsASyntaxError(string text) =>
        Assert.Throws<ExprException>(() => Expr.Parse(text));

    [Fact]
    public void TheConditionalReadsTheNamesOfEveryBranchAndWorksInText()
    {
        Assert.Equal(new[] { "a", "b", "met" }, Expr.Parse("met ? a : b").Names.OrderBy(n => n));
        Assert.Equal("I trust you 1 time more.", TextTemplate.Interpolate("I trust you {trust} {trust == 1 ? 'time' : 'times'} more.", Vars));
    }
}
