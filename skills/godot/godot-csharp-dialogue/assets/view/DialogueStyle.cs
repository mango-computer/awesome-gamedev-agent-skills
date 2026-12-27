using Godot;

namespace Dialogue;

/// <summary>
/// The look of the dialogue box, and nothing else: colors, font sizes (minimum and maximum: the
/// text is fitted between them so it does not overflow), panel, portrait and dimensions. The logic
/// does not see it; changing it does not change what happens in the conversation. `Theme`, if
/// given, is also applied (fonts, button styles).
/// </summary>
[GlobalClass]
public partial class DialogueStyle : Resource
{
    public enum Side { Left, Right, None }

    [ExportGroup("Text")]
    [Export(PropertyHint.Range, "6,64,1")] public int MinFontSize { get; set; } = 14;
    [Export(PropertyHint.Range, "6,96,1")] public int MaxFontSize { get; set; } = 30;
    [Export] public Color TextColor { get; set; } = new(0.94f, 0.95f, 0.98f);
    [Export(PropertyHint.Range, "8,64,1")] public int NameFontSize { get; set; } = 24;
    /// <summary>Outline of the name: each speaker's color stays readable on any panel.</summary>
    [Export] public Color NameOutlineColor { get; set; } = new(0f, 0f, 0f, 0.8f);
    [Export(PropertyHint.Range, "0,16,1")] public int NameOutlineSize { get; set; }
    /// <summary>The font of the text and the choices (empty: the theme's). Bold and italics come from it.</summary>
    [Export] public Font TextFont { get; set; }
    [Export] public Font NameFont { get; set; }
    [Export(PropertyHint.Range, "0,16,1")] public int TextOutlineSize { get; set; }
    [Export] public Color TextOutlineColor { get; set; } = new(0f, 0f, 0f, 0.8f);
    /// <summary>Extra space between the lines of the text, in pixels (line_separation).</summary>
    [Export(PropertyHint.Range, "-8,64,1")] public int LineSpacing { get; set; }
    [Export(PropertyHint.Range, "6,64,1")] public int ChoiceMinFontSize { get; set; } = 14;
    [Export(PropertyHint.Range, "6,64,1")] public int ChoiceMaxFontSize { get; set; } = 22;

    [ExportGroup("Panel")]
    [Export] public Color PanelColor { get; set; } = new(0.05f, 0.06f, 0.09f, 0.92f);
    [Export] public Color BorderColor { get; set; } = new(0.3f, 0.55f, 0.65f);
    [Export] public Color AccentColor { get; set; } = new(0.5f, 0.9f, 1f);
    [Export(PropertyHint.Range, "0,8,1")] public int BorderWidth { get; set; } = 2;
    [Export(PropertyHint.Range, "0,32,1")] public int CornerRadius { get; set; } = 6;
    [Export(PropertyHint.Range, "0,48,1")] public int Padding { get; set; } = 18;
    /// <summary>Height of the text box (without the name), in viewport pixels.</summary>
    [Export(PropertyHint.Range, "60,600,1")] public int TextHeight { get; set; } = 120;
    /// <summary>Margin from the panel to the screen edges.</summary>
    [Export(PropertyHint.Range, "0,200,1")] public int Margin { get; set; } = 40;

    [ExportGroup("Portrait")]
    [Export] public Side PortraitSide { get; set; } = Side.Left;
    [Export(PropertyHint.Range, "32,512,1")] public int PortraitSize { get; set; } = 180;

    [ExportGroup("Choices")]
    [Export] public Color ChoiceColor { get; set; } = new(0.1f, 0.13f, 0.18f, 0.95f);
    [Export] public Color ChoiceHoverColor { get; set; } = new(0.2f, 0.35f, 0.45f, 0.98f);
    [Export(PropertyHint.Range, "120,1200,1")] public int ChoiceWidth { get; set; } = 560;

    [Export] public Theme Theme { get; set; }

    public StyleBoxFlat PanelBox() => Box(PanelColor, BorderColor);

    public StyleBoxFlat ChoiceBox(bool hover) => Box(hover ? ChoiceHoverColor : ChoiceColor, hover ? AccentColor : BorderColor);

    private StyleBoxFlat Box(Color fill, Color border)
    {
        var box = new StyleBoxFlat { BgColor = fill, BorderColor = border };
        box.SetBorderWidthAll(BorderWidth);
        box.SetCornerRadiusAll(CornerRadius);
        box.SetContentMarginAll(Padding * 0.6f);
        return box;
    }
}
