// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace Dialogue;

/// <summary>A pause while typing: on reaching the visible rune `At`, it waits `Seconds`.</summary>
public readonly record struct TextPause(int At, double Seconds);

/// <summary>From the visible rune `At`, typing goes at `Factor` times the normal speed.</summary>
public readonly record struct TextSpeed(int At, double Factor);

/// <summary>
/// A line ready to type: the text for RichTextLabel (with its BBCode), how many visible runes
/// it has and where the pauses and speed changes take effect.
/// </summary>
public sealed record LineText(string Display, int Length, IReadOnlyList<TextPause> Pauses, IReadOnlyList<TextSpeed> Speeds)
{
    public static readonly LineText Empty = new("", 0, new TextPause[0], new TextSpeed[0]);

    /// <summary>Only what is visible, without tags (one rune per position): for punctuation pauses and the log.</summary>
    public string Plain { get; init; } = "";
}

/// <summary>
/// The markup of lines. Godot's BBCode passes through as is and does not count as visible text;
/// `[lb]` and `[rb]` are one bracket each; a tag Godot does not know is text. The
/// markup's own tags are removed from the text: `[pause=0.4]` (seconds) and `[speed=0.5]…[/speed]` (factor).
/// Counting is in runes, like RichTextLabel.VisibleCharacters: an emoji is one, not two.
/// </summary>
public static class Markup
{
    private static readonly HashSet<string> Bbcode = new()
    {
        "b", "i", "u", "s", "code", "p", "center", "left", "right", "fill", "indent", "url", "hint",
        "color", "bgcolor", "fgcolor", "font", "font_size", "outline_size", "outline_color", "opentype_features",
        "lang", "table", "cell", "ul", "ol", "dropcap", "wave", "tornado", "shake", "fade", "rainbow", "pulse",
        "char", "img", "br", "hr", "lrm", "rlm", "lre", "rle", "lro", "rlo", "pdf", "alm", "lri", "rli", "fsi",
        "pdi", "zwj", "zwnj", "wj", "shy",
    };

    public static LineText Parse(string text)
    {
        text ??= "";
        var display = new StringBuilder(text.Length);
        var plain = new StringBuilder(text.Length);
        var pauses = new List<TextPause>();
        var speeds = new List<TextSpeed>();
        int visible = 0;
        int i = 0;
        while (i < text.Length)
        {
            int close = text[i] == '[' ? text.IndexOf(']', i + 1) : -1;
            if (close > i)
            {
                string tag = text[(i + 1)..close];
                string name = Name(tag);
                if (name == "pause" && !tag.StartsWith('/'))
                {
                    pauses.Add(new TextPause(visible, Value(tag, "pause", min: 0.0, allowZero: true)));
                    i = close + 1;
                    continue;
                }
                if (name == "speed")
                {
                    speeds.Add(new TextSpeed(visible, tag.StartsWith('/') ? 1.0 : Value(tag, "speed", min: 0.0, allowZero: false)));
                    i = close + 1;
                    continue;
                }
                if (tag is "lb" or "rb")
                {
                    display.Append(text, i, close - i + 1);
                    plain.Append(tag == "lb" ? '[' : ']');
                    visible++;
                    i = close + 1;
                    continue;
                }
                if (Bbcode.Contains(name))
                {
                    display.Append(text, i, close - i + 1);
                    i = close + 1;
                    continue;
                }
            }
            // One text rune (a whole surrogate pair, if it is one).
            int width = char.IsHighSurrogate(text[i]) && i + 1 < text.Length && char.IsLowSurrogate(text[i + 1]) ? 2 : 1;
            display.Append(text, i, width);
            plain.Append(text, i, width);
            visible++;
            i += width;
        }
        return new LineText(display.ToString(), visible, pauses, speeds) { Plain = plain.ToString() };
    }

    /// <summary>The name of a tag: "color" in "color=#fff" or "/color", "img" in "img width=8".</summary>
    private static string Name(string tag)
    {
        string body = tag.StartsWith('/') ? tag[1..] : tag;
        int end = body.IndexOfAny(new[] { '=', ' ' });
        return end < 0 ? body : body[..end];
    }

    private static double Value(string tag, string name, double min, bool allowZero)
    {
        string raw = tag.Length > name.Length + 1 && tag[name.Length] == '=' ? tag[(name.Length + 1)..] : "";
        if (!double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out double value)
            || value < min || (!allowZero && value == 0.0))
            throw new DialogueFormatException($"bad [{name}] value '{raw}' in [{tag}]");
        return value;
    }
}
