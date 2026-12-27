// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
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

    /// <summary>
    /// What Godot counts, one rune per VisibleCharacters position: for punctuation pauses. An image is
    /// U+FFFC; `[br]`, `[hr]` and the end of a list, a line break; the drop cap is not in it.
    /// </summary>
    public string Counted { get; init; } = "";

    /// <summary>The readable text, without tags or images and with the drop cap: for the backlog.</summary>
    public string Plain { get; init; } = "";
}

/// <summary>
/// The markup of lines. Godot's BBCode passes through as is and counts what Godot 4.8 counts in
/// RichTextLabel.VisibleCharacters (measured with GetTotalCharacterCount): formatting tags, nothing;
/// `[lb]` and `[rb]`, one bracket; `[img]path[/img]`, one (the image, not the path); `[br]`, `[hr]`,
/// `[char=hex]` and the invisible-character tags (`[lrm]`, `[zwj]`, `[shy]`…), one; the end of a list,
/// a line break unless the text already ends with one; the text of `[dropcap]`, nothing (always
/// shown). A tag Godot does not know is text, except custom effect tags given in `effects`. The
/// markup's own tags are removed from the text: `[pause=0.4]` (seconds) and `[speed=0.5]…[/speed]`
/// (factor). Counting is in runes: an emoji is one, not two.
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

    // The tags that insert an invisible character (Godot 4.8): one each.
    private static readonly Dictionary<string, int> Invisible = new()
    {
        ["lrm"] = 0x200E, ["rlm"] = 0x200F, ["lre"] = 0x202A, ["rle"] = 0x202B, ["lro"] = 0x202D, ["rlo"] = 0x202E,
        ["pdf"] = 0x202C, ["alm"] = 0x061C, ["lri"] = 0x2066, ["rli"] = 0x2067, ["fsi"] = 0x2068, ["pdi"] = 0x2069,
        ["zwj"] = 0x200D, ["zwnj"] = 0x200C, ["wj"] = 0x2060, ["shy"] = 0x00AD,
    };

    public static LineText Parse(string text, ICollection<string> effects = null)
    {
        text ??= "";
        var display = new StringBuilder(text.Length);
        var counted = new StringBuilder(text.Length);
        var plain = new StringBuilder(text.Length);
        var pauses = new List<TextPause>();
        var speeds = new List<TextSpeed>();
        int visible = 0;
        int i = 0;

        void Insert(string shown)
        {
            counted.Append(shown);
            plain.Append(shown);
            visible++;
        }

        while (i < text.Length)
        {
            int close = text[i] == '[' ? text.IndexOf(']', i + 1) : -1;
            if (close > i)
            {
                string tag = text[(i + 1)..close];
                string name = Name(tag);
                bool closing = tag.StartsWith('/');
                int after = close + 1;
                if (name == "pause" && !closing)
                {
                    pauses.Add(new TextPause(visible, Value(tag, "pause", min: 0.0, allowZero: true)));
                    i = after;
                    continue;
                }
                if (name == "speed")
                {
                    speeds.Add(new TextSpeed(visible, closing ? 1.0 : Value(tag, "speed", min: 0.0, allowZero: false)));
                    i = after;
                    continue;
                }
                if (tag is "lb" or "rb")
                {
                    display.Append(text, i, after - i);
                    Insert(tag == "lb" ? "[" : "]");
                    i = after;
                    continue;
                }
                if (!closing && name is "img" or "dropcap")
                {
                    // Without its closing tag, Godot takes the rest of the text as its content.
                    int end = text.IndexOf($"[/{name}]", after, StringComparison.Ordinal);
                    int stop = end < 0 ? text.Length : end + name.Length + 3;
                    if (end < 0)
                        end = text.Length;
                    display.Append(text, i, stop - i);
                    if (name == "img")
                    {
                        counted.Append('\uFFFC');                // the image is one character; the path is not shown
                        visible++;
                    }
                    else
                    {
                        plain.Append(text, after, end - after);   // the drop cap is always shown: it does not count
                    }
                    i = stop;
                    continue;
                }
                if (Bbcode.Contains(name) || effects?.Contains(name) == true)
                {
                    display.Append(text, i, after - i);
                    if (!closing && name is "br" or "hr")
                        Insert("\n");
                    else if (closing && name is "ul" or "ol" && (counted.Length == 0 || counted[^1] != '\n'))
                        Insert("\n");                          // a list ends with a line break, unless there is one already
                    else if (!closing && Invisible.TryGetValue(name, out int code))
                        Insert(char.ConvertFromUtf32(code));
                    else if (!closing && name == "char")
                        Insert(char.ConvertFromUtf32(CharCode(tag) ?? 0xFFFD));
                    i = after;
                    continue;
                }
            }
            // One rune of text (a whole surrogate pair, if it is one).
            int width = char.IsHighSurrogate(text[i]) && i + 1 < text.Length && char.IsLowSurrogate(text[i + 1]) ? 2 : 1;
            display.Append(text, i, width);
            counted.Append(text, i, width);
            plain.Append(text, i, width);
            visible++;
            i += width;
        }
        return new LineText(display.ToString(), visible, pauses, speeds) { Counted = counted.ToString(), Plain = plain.ToString() };
    }

    /// <summary>
    /// The tags in a text that Godot will show as text: not BBCode, not the markup's own, not a
    /// registered effect. For a validation warning (an effect not installed, a typo such as `[colr]`).
    /// </summary>
    public static IReadOnlyList<string> UnknownTags(string text, ICollection<string> effects = null)
    {
        var found = new List<string>();
        text ??= "";
        for (int i = text.IndexOf('['); i >= 0 && i < text.Length; i = text.IndexOf('[', i + 1))
        {
            int close = text.IndexOf(']', i + 1);
            if (close < 0)
                break;
            string tag = text[(i + 1)..close];
            string name = Name(tag);
            if (name == "img" && !tag.StartsWith('/') && text.IndexOf("[/img]", close, StringComparison.Ordinal) is int end and >= 0)
            {
                i = end;                                    // an image path holds no tags
                continue;
            }
            bool looksLikeTag = name.Length > 0 && (char.IsLetter(name[0]) || name[0] == '_') && name.All(c => char.IsLetterOrDigit(c) || c == '_');
            if (looksLikeTag && !(name is "pause" or "speed" or "lb" or "rb") && !Bbcode.Contains(name)
                && effects?.Contains(name) != true && !found.Contains(name))
                found.Add(name);
        }
        return found;
    }

    /// <summary>The `[char=…]` tags whose code is not a hexadecimal code point (Godot shows � and logs an error).</summary>
    public static IReadOnlyList<string> InvalidCharTags(string text)
    {
        var found = new List<string>();
        text ??= "";
        for (int i = text.IndexOf("[char=", StringComparison.Ordinal); i >= 0; i = text.IndexOf("[char=", i + 1, StringComparison.Ordinal))
        {
            int close = text.IndexOf(']', i);
            if (close > i && CharCode(text[(i + 1)..close]) == null)
                found.Add(text[(i + 1)..close]);
        }
        return found;
    }

    // `[char=2665]`: the hexadecimal code point, or null if it is not one (Godot shows U+FFFD).
    private static int? CharCode(string tag) =>
        tag.Length > 5 && tag[4] == '=' && int.TryParse(tag[5..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out int code)
        && code is > 0 and <= 0x10FFFF and not (>= 0xD800 and <= 0xDFFF) ? code : null;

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
