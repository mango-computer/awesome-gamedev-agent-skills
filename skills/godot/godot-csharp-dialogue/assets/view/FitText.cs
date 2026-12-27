using Godot;

namespace Dialogue;

/// <summary>
/// The largest font size (between a minimum and a maximum) at which a whole text fits in a
/// box, measured with a RichTextLabel identical to the one that shows it: same width, same line
/// wrapping and the same markup (what is drawn is what is measured, [b] included). It sets the five
/// sizes (normal, bold, italic, bold italic, mono) in case the theme tells them apart.
/// Binary search: about 5 measurements. The whole text is measured, not what has been typed out so
/// far, so that the font size does not change while it is being typed out.
/// </summary>
public static class FitText
{
    private static readonly StringName[] Sizes =
    {
        "normal_font_size", "bold_font_size", "italics_font_size", "bold_italics_font_size", "mono_font_size",
    };

    /// <summary>Sets the five sizes of a RichTextLabel.</summary>
    public static void SetSize(RichTextLabel label, int size)
    {
        foreach (StringName name in Sizes)
            label.AddThemeFontSizeOverride(name, size);
    }

    /// <summary>Height of the text at that size and width.</summary>
    public static float Measure(RichTextLabel measure, string bbcode, float width, int size)
    {
        measure.Size = new Vector2(width, measure.Size.Y);
        SetSize(measure, size);
        measure.Text = "";                         // the same text again is not parsed again, and a [b] would keep its size
        measure.Text = bbcode;
        return measure.GetContentHeight();
    }

    /// <summary>
    /// The size that fits (Fits: false if not even the minimum fits). `measure` is a separate
    /// RichTextLabel (outside containers), with the same theme and line wrapping as the one that
    /// shows the text.
    /// </summary>
    public static (int Size, bool Fits) Find(RichTextLabel measure, string bbcode, Vector2 box, int min, int max)
    {
        if (Measure(measure, bbcode, box.X, min) > box.Y)
            return (min, false);
        int low = min, high = max;
        while (low < high)
        {
            int mid = (low + high + 1) / 2;
            if (Measure(measure, bbcode, box.X, mid) <= box.Y)
                low = mid;
            else
                high = mid - 1;
        }
        return (low, true);
    }
}
