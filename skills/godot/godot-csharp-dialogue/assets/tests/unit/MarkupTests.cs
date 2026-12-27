using Dialogue;
using Xunit;

namespace Dialogue.Tests;

/// <summary>
/// The text of a line: Godot's BBCode passes through as is and does not count; the component's own
/// tags ([pause], [speed]) leave the text and mark where they act; it is counted in runes (an emoji
/// is one, as in RichTextLabel.VisibleCharacters), not in UTF-16 units.
/// </summary>
public class MarkupTests
{
    [Fact]
    public void PlainTextCountsItsRunes()
    {
        LineText line = Markup.Parse("Hello, T-7.");
        Assert.Equal("Hello, T-7.", line.Display);
        Assert.Equal(11, line.Length);
    }

    [Fact]
    public void BbcodePassesThroughAndDoesNotCount()
    {
        LineText line = Markup.Parse("Use [b]WASD[/b] to walk to the [color=#ff0000]café[/color].");
        Assert.Equal("Use [b]WASD[/b] to walk to the [color=#ff0000]café[/color].", line.Display);
        Assert.Equal("Use WASD to walk to the café.".Length, line.Length);
    }

    [Fact]
    public void AnEmojiIsOneRune()
    {
        LineText line = Markup.Parse("Ok 👍🏽!");
        Assert.Equal(6, line.Length);                  // O k space 👍 🏽 !  (the skin tone is another rune)
        Assert.Equal(8, "Ok 👍🏽!".Length);             // in UTF-16, each emoji takes two
    }

    [Fact]
    public void EscapedBracketsCountAsOneEach()
    {
        LineText line = Markup.Parse("Press [lb]E[rb]");
        Assert.Equal("Press [lb]E[rb]", line.Display);
        Assert.Equal("Press [E]".Length, line.Length);
    }

    [Fact]
    public void AnUnknownTagIsText()
    {
        LineText line = Markup.Parse("An [unknown] tag stays as text");
        Assert.Equal("An [unknown] tag stays as text", line.Display);
        Assert.Equal("An [unknown] tag stays as text".Length, line.Length);
    }

    [Fact]
    public void PausesAndSpeedsLeaveTheTextAndMarkWhereTheyAct()
    {
        LineText line = Markup.Parse("Wait...[pause=0.6] ¡[speed=0.5]NOW[/speed]!");
        Assert.Equal("Wait... ¡NOW!", line.Display);
        Assert.Equal(13, line.Length);
        Assert.Equal(new[] { new TextPause(7, 0.6) }, line.Pauses);
        Assert.Equal(new[] { new TextSpeed(9, 0.5), new TextSpeed(12, 1.0) }, line.Speeds);
    }

    [Theory]
    [InlineData("[pause=abc]")]
    [InlineData("[pause=-1]")]
    [InlineData("[speed=0]")]
    public void ABadOwnTagIsAFormatError(string text) => Assert.Throws<DialogueFormatException>(() => Markup.Parse(text));
}
