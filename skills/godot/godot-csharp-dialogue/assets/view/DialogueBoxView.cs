using Fsm;
using Godot;

namespace Dialogue;

/// <summary>
/// The visual novel dialogue box: a passive view. It listens to the signals of a
/// DialogueController and draws (name, portrait per mood, text that is typed out, choices, continue
/// mark); when the player presses, it asks the controller (Advance, Choose) and reports with its
/// own signals. It decides nothing: neither when to advance nor what to choose. The look is a
/// DialogueStyle; ApplyStyle() changes it while running. The text font is fitted (FitText) so it
/// does not overflow.
/// </summary>
[GlobalClass]
public partial class DialogueBoxView : Control
{
    [Signal] public delegate void AdvancePressedEventHandler();
    [Signal] public delegate void ChoicePressedEventHandler(int index);

    private PanelContainer _panel;
    private HBoxContainer _row;
    private TextureRect _portrait;
    private Label _name;
    private Control _textBox;
    private RichTextLabel _text;
    private RichTextLabel _measure;
    private Control _mark;
    private VBoxContainer _choices;
    private Control _focusBefore;
    private string _speaker = "";
    private string _bbcode = "";
    private float _blink;

    [Export] public DialogueController Controller { get; set; }
    [Export] public DialogueStyle Style { get; set; }

    /// <summary>The font size chosen for the current line, and whether it fit (at the minimum it may not fit).</summary>
    public int FontSize { get; private set; }
    public bool TextFits { get; private set; } = true;
    public RichTextLabel TextLabel => _text;
    public Label NameLabel => _name;
    public TextureRect Portrait => _portrait;
    public Control ContinueMark => _mark;
    public VBoxContainer ChoicesBox => _choices;
    public PanelContainer Panel => _panel;

    public override void _Ready()
    {
        Style ??= new DialogueStyle();
        ProcessMode = ProcessModeEnum.Always;
        MouseFilter = MouseFilterEnum.Ignore;
        SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        Build();
        ApplyStyle(Style);
        Visible = false;
        if (Controller != null)
            Listen(Controller);
    }

    /// <summary>Listens to a controller (Connect: Godot disconnects by itself if this view is freed first).</summary>
    public void Listen(DialogueController controller)
    {
        Controller = controller;
        controller.Connect(DialogueController.SignalName.DialogueStarted, Callable.From<string>(_ => Open()));
        controller.Connect(DialogueController.SignalName.LineStarted, Callable.From<string, string, string, int>(ShowLine));
        controller.Connect(DialogueController.SignalName.TextRevealed, Callable.From<int>(v => _text.VisibleCharacters = v));
        // When a saved game is loaded the machine starts already in "shown", without entering it: the line-completed signal says so.
        controller.Connect(DialogueController.SignalName.LineCompleted, Callable.From(() => SetMark(Controller.State == DialogueIds.Shown, Controller.State)));
        controller.Connect(DialogueController.SignalName.ChoicesOffered, Callable.From<Godot.Collections.Array>(ShowChoices));
        controller.Connect(DialogueController.SignalName.ChoiceMade, Callable.From<int, string>((_, _) => ClearChoices()));
        controller.Connect(DialogueController.SignalName.DialogueEnded, Callable.From<string, string>((_, _) => Close()));
        // The continue mark: shown while the machine is in "shown" (the view does not decide it, it watches it).
        controller.MachineNode.Connect(StateMachineNode.SignalName.StateEntered, Callable.From<StringName>(s => SetMark(s == DialogueIds.Shown, s)));
        controller.MachineNode.Connect(StateMachineNode.SignalName.StateExited, Callable.From<StringName>(s =>
        {
            if (s == DialogueIds.Shown)
                _mark.Visible = false;
        }));
    }

    // --- The look --------------------------------------------------------------------------------

    /// <summary>Changes the look; the conversation stays the same.</summary>
    public void ApplyStyle(DialogueStyle style)
    {
        Style = style;
        Theme = style.Theme;
        _panel.AddThemeStyleboxOverride("panel", style.PanelBox());
        _panel.OffsetLeft = style.Margin;
        _panel.OffsetRight = -style.Margin;
        _panel.OffsetBottom = -style.Margin * 0.6f;
        _row.AddThemeConstantOverride("separation", style.Padding);
        _portrait.CustomMinimumSize = Vector2.One * style.PortraitSize;
        _row.MoveChild(_portrait, style.PortraitSide == DialogueStyle.Side.Right ? -1 : 0);
        _name.AddThemeFontSizeOverride("font_size", style.NameFontSize);
        _name.AddThemeColorOverride("font_outline_color", style.NameOutlineColor);
        _name.AddThemeConstantOverride("outline_size", style.NameOutlineSize);
        _textBox.CustomMinimumSize = new Vector2(0, style.TextHeight);
        foreach (RichTextLabel label in new[] { _text, _measure })
            label.AddThemeColorOverride("default_color", style.TextColor);
        _mark.Modulate = style.AccentColor;
        _choices.CustomMinimumSize = new Vector2(style.ChoiceWidth, 0);
        _choices.OffsetLeft = -style.ChoiceWidth / 2f;
        _choices.OffsetRight = style.ChoiceWidth / 2f;
        foreach (Node child in _choices.GetChildren())
            if (child is Button button)
                StyleButton(button);
        Refit();
        SetSpeaker(_speaker, Controller?.Model.Mood ?? "");
    }

    // --- What the controller reports ----------------------------------------------------------------

    private void Open()
    {
        _focusBefore = GetViewport().GuiGetFocusOwner();
        Visible = true;
        _text.Text = "";
        _name.Text = "";
        _mark.Visible = false;
        ClearChoices();
        Modulate = new Color(1, 1, 1, 0);
        CreateTween().TweenProperty(this, "modulate:a", 1.0f, 0.15);
    }

    private void Close()
    {
        ClearChoices();
        _mark.Visible = false;
        Visible = false;
        if (IsInstanceValid(_focusBefore) && _focusBefore.IsVisibleInTree())
            _focusBefore.GrabFocus();
        _focusBefore = null;
    }

    private void ShowLine(string speaker, string mood, string bbcode, int length)
    {
        ClearChoices();
        SetSpeaker(speaker, mood);
        _bbcode = bbcode;
        _text.Text = bbcode;
        _text.VisibleCharacters = 0;
        _mark.Visible = false;
        Refit();
    }

    private void ShowChoices(Godot.Collections.Array choices)
    {
        ClearChoices();
        int size = Style.ChoiceMaxFontSize;
        foreach (Variant item in choices)
        {
            string text = $"{item.AsGodotDictionary()["index"].AsInt32() + 1}.  {item.AsGodotDictionary()["text"].AsString()}";
            int fit = FitText.Find(_measure, text, ChoiceArea(), Style.ChoiceMinFontSize, Style.ChoiceMaxFontSize).Size;
            size = Mathf.Min(size, fit);                // all with the same font size: that of the one that fits least
        }
        foreach (Variant item in choices)
        {
            Godot.Collections.Dictionary choice = item.AsGodotDictionary();
            int index = choice["index"].AsInt32();
            var button = new Button
            {
                Text = $"{index + 1}.  {choice["text"].AsString()}",
                Alignment = HorizontalAlignment.Left,
                AutowrapMode = TextServer.AutowrapMode.WordSmart,
                FocusMode = FocusModeEnum.All,
                SizeFlagsHorizontal = SizeFlags.ExpandFill,
            };
            button.AddThemeFontSizeOverride("font_size", size);
            StyleButton(button);
            button.Pressed += () => Pick(index);
            _choices.AddChild(button);
        }
        _choices.Visible = true;
        if (_choices.GetChildCount() > 0)
            _choices.GetChild<Button>(0).GrabFocus();
    }

    // --- What the player presses ------------------------------------------------------------------

    private void Pick(int index)
    {
        EmitSignal(SignalName.ChoicePressed, index);
        Controller?.Choose(index);
    }

    private void OnPanelInput(InputEvent e)
    {
        if (e is not InputEventMouseButton { Pressed: true, ButtonIndex: MouseButton.Left })
            return;
        AcceptEvent();
        EmitSignal(SignalName.AdvancePressed);
        Controller?.Advance();
    }

    public override void _Process(double delta)
    {
        if (!_mark.Visible)
            return;
        _blink += (float)delta;
        _mark.SelfModulate = new Color(1, 1, 1, 0.55f + 0.45f * Mathf.Abs(Mathf.Sin(_blink * 3f)));
    }

    // --- Internals -------------------------------------------------------------------------------

    private void Build()
    {
        _panel = new PanelContainer { Name = "Panel", MouseDefaultCursorShape = CursorShape.PointingHand };
        _panel.SetAnchorsAndOffsetsPreset(LayoutPreset.BottomWide);
        _panel.GrowVertical = GrowDirection.Begin;      // grows upward
        _panel.GuiInput += OnPanelInput;
        AddChild(_panel);
        _row = new HBoxContainer();
        _panel.AddChild(_row);
        _portrait = new TextureRect
        {
            Name = "Portrait", ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered, SizeFlagsVertical = SizeFlags.ShrinkEnd,
            MouseFilter = MouseFilterEnum.Ignore,
        };
        _row.AddChild(_portrait);
        var column = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill, MouseFilter = MouseFilterEnum.Ignore };
        column.AddThemeConstantOverride("separation", 6);
        _row.AddChild(column);
        _name = new Label { Name = "Name", MouseFilter = MouseFilterEnum.Ignore };
        column.AddChild(_name);
        _textBox = new Control { Name = "TextBox", SizeFlagsHorizontal = SizeFlags.ExpandFill, ClipContents = true, MouseFilter = MouseFilterEnum.Ignore };
        _textBox.Resized += Refit;
        column.AddChild(_textBox);
        _text = Rich("Text");
        _text.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _text.VisibleCharactersBehavior = TextServer.VisibleCharactersBehavior.CharsAfterShaping;
        _textBox.AddChild(_text);
        _mark = new DownArrow { Name = "ContinueMark", CustomMinimumSize = new Vector2(18, 12), SizeFlagsHorizontal = SizeFlags.ShrinkEnd, Visible = false };
        column.AddChild(_mark);
        _choices = new VBoxContainer { Name = "Choices", Visible = false };
        _choices.SetAnchorsAndOffsetsPreset(LayoutPreset.Center);
        _choices.GrowVertical = GrowDirection.Both;
        _choices.AddThemeConstantOverride("separation", 8);
        AddChild(_choices);
        // FitText's measurer: outside the containers, never drawn.
        _measure = Rich("Measure");
        _measure.Visible = false;
        AddChild(_measure);
    }

    private static RichTextLabel Rich(string name) => new()
    {
        Name = name, BbcodeEnabled = true, ScrollActive = false, FitContent = false,
        AutowrapMode = TextServer.AutowrapMode.WordSmart, MouseFilter = MouseFilterEnum.Ignore,
    };

    /// <summary>Fits the text font to its box (when the line, the style or the size changes).</summary>
    private void Refit()
    {
        if (_text == null)
            return;
        Vector2 box = _textBox.Size;
        if (box.X < 1f || box.Y < 1f)
            box = new Vector2(Mathf.Max(GetViewportRect().Size.X - 2 * Style.Margin - Style.PortraitSize - 4 * Style.Padding, 100f), Style.TextHeight);
        (FontSize, TextFits) = FitText.Find(_measure, _bbcode, box, Style.MinFontSize, Style.MaxFontSize);
        FitText.SetSize(_text, FontSize);
        _text.ScrollActive = !TextFits;                // not even the minimum fits: it can be scrolled
        if (!TextFits && _bbcode.Length > 0)
            GD.PushWarning($"{Name}: the line does not fit even at {Style.MinFontSize}px; it scrolls");
    }

    private Vector2 ChoiceArea() => new(Style.ChoiceWidth - 2 * Style.Padding, Style.ChoiceMaxFontSize * 2.7f);

    private void SetSpeaker(string speaker, string mood)
    {
        _speaker = speaker ?? "";
        SpeakerResource data = Controller?.Speaker(_speaker);
        _name.Text = data?.DisplayName is { Length: > 0 } shown ? shown : _speaker;
        _name.AddThemeColorOverride("font_color", data?.NameColor ?? Style.AccentColor);
        Texture2D portrait = data?.PortraitFor(mood);
        _portrait.Texture = portrait;
        _portrait.Visible = portrait != null && Style.PortraitSide != DialogueStyle.Side.None;
    }

    private void StyleButton(Button button)
    {
        button.AddThemeStyleboxOverride("normal", Style.ChoiceBox(false));
        button.AddThemeStyleboxOverride("hover", Style.ChoiceBox(true));
        button.AddThemeStyleboxOverride("focus", Style.ChoiceBox(true));
        button.AddThemeStyleboxOverride("pressed", Style.ChoiceBox(true));
        button.AddThemeColorOverride("font_color", Style.TextColor);
    }

    private void ClearChoices()
    {
        foreach (Node child in _choices.GetChildren())
        {
            _choices.RemoveChild(child);
            child.QueueFree();
        }
        _choices.Visible = false;
    }

    private void SetMark(bool shown, StringName state)
    {
        if (shown)
        {
            _mark.Visible = true;
            _blink = 0f;
        }
    }

    /// <summary>The "press to continue" mark: a drawn triangle (does not depend on the font).</summary>
    private partial class DownArrow : Control
    {
        public override void _Draw() =>
            DrawColoredPolygon(new[] { Vector2.Zero, new Vector2(Size.X, 0), new Vector2(Size.X / 2f, Size.Y) }, Colors.White);
    }
}
