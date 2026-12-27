using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Dialogue;
using Fsm;
using Godot;

namespace Dialogue.Tests;

/// <summary>
/// The view: counts the same as the core (a line's runes are Godot's characters), the font adjusts
/// without overflowing and is the largest that fits, follows the controller without deciding
/// anything, and the style changes the look without touching the conversation.
/// </summary>
public class ViewTests
{
    private static readonly string[] Tricky =
    {
        "Hello, T-7.",
        "Use [b]WASD[/b] to walk to the [color=#ff0000]café[/color].",
        "Ok 👍🏽! And [i]naïve[/i] 🤖.",
        "Press [lb]E[rb] to open.",
        "An [unknown] tag and [url=x]a link[/url].",
        "Wait...[pause=0.6] ¡[speed=0.5]NOW[/speed]!",
        "Accents: ñandú, crème brûlée, é combined.",
    };

    [GodotTest]
    public static async Task TheCoreCountsWhatGodotShows(TestContext t)
    {
        var label = new RichTextLabel { BbcodeEnabled = true, Size = new Vector2(600, 200) };
        t.Scratch.AddChild(label);
        foreach (string line in Tricky)
        {
            LineText parsed = Markup.Parse(line);
            label.Text = parsed.Display;
            await t.ProcessFrames(1);
            t.Equal(parsed.Length, label.GetTotalCharacterCount(), $"runes of \"{line}\"");
            t.Equal(parsed.Plain, label.GetParsedText(), $"plain text of \"{line}\"");
        }
    }

    // Every row of Markup's table, against Godot, with a custom effect installed.
    private static readonly string[] TagLines =
    {
        "Image: [img]res://data/portraits/chispa.png[/img] end.",
        "Image: [img width=32 color=#ff0000]res://data/portraits/chispa.png[/img] end.",
        "Look [img]res://data/portraits/chispa.png",
        "Break[br]here, [br][br]twice.",
        "Before[hr]after.",
        "Heart [char=2665], face [char=1F600].",
        "a[lrm]b[rlm]c[lre]d[rle]e[lro]f[rlo]g[pdf]h[alm]i[lri]j[rli]k[fsi]l[pdi]m[zwj]n[zwnj]o[wj]p[shy]q",
        "[dropcap]G[/dropcap]reat, [dropcap font_size=40]Gr[/dropcap]and.",
        "Look [dropcap]G",
        "List:[ul]one\ntwo[/ul]then[ol type=1]a\nb[/ol]end",
        "[ul]a[ul]b[/ul][/ul]",
        "[ul]a[ul]b[/ul]c[/ul]x",
        "[ul]a[ul]b[ul]c[/ul][/ul][/ul]x",
        "[ul]a\n[/ul]x",
        "x[ul][/ul]y",
        "A [ghost]spooky[/ghost] word.",
    };

    [GodotTest]
    public static async Task EveryTagCountsWhatGodotShows(TestContext t)
    {
        var label = new RichTextLabel { BbcodeEnabled = true, Size = new Vector2(600, 200) };
        label.CustomEffects = new Godot.Collections.Array { new GhostEffect() };
        t.Scratch.AddChild(label);
        var effects = new HashSet<string> { "ghost" };
        foreach (string line in TagLines)
        {
            LineText parsed = Markup.Parse(line, effects);
            label.Text = "";
            label.Text = parsed.Display;
            await t.ProcessFrames(1);
            t.Equal(parsed.Length, label.GetTotalCharacterCount(), $"runes of \"{line}\"");
        }
    }

    private static RichTextLabel Measurer(TestContext t)
    {
        var measure = new RichTextLabel { BbcodeEnabled = true, AutowrapMode = TextServer.AutowrapMode.WordSmart, Visible = false };
        t.Scratch.AddChild(measure);
        return measure;
    }

    [GodotTest]
    public static void TheFontIsTheLargestThatFits(TestContext t)
    {
        RichTextLabel measure = Measurer(t);
        string longest = string.Join(" ", Enumerable.Repeat("A very long line that does not fit at any font size.", 6));
        foreach (string text in Tricky.Append(longest).Append("[b]" + longest[..120] + "[/b]"))
            foreach (Vector2 box in new[] { new Vector2(900, 120), new Vector2(500, 120), new Vector2(300, 200), new Vector2(700, 60) })
            {
                var (size, fits) = FitText.Find(measure, text, box, 10, 40);
                float height = FitText.Measure(measure, text, box.X, size);
                if (fits)
                {
                    t.Check(height <= box.Y, $"{size}px fits {box}: {height}");
                    if (size < 40)
                        t.Check(FitText.Measure(measure, text, box.X, size + 1) > box.Y, $"{size + 1}px would not fit {box} (the largest)");
                }
                else
                    t.Equal(10, size, "nothing fits: the minimum");
            }
        t.Check(FitText.Measure(measure, "abc", 400, 20) > 0f, "a hidden label still measures");
    }

    private static (DialogueController, DialogueBoxView) Scene(TestContext t, DialogueStyle style = null, RichTextEffect effect = null)
    {
        t.Scratch.GetTree().Root.Size = new Vector2I(1280, 720);   // without a window the root is 64x64
        var speaker = t.Load<SpeakerResource>("res://data/speakers/cargo.tres");
        var controller = new DialogueController
        {
            Tuning = new DialogueTuningResource { CharsPerSecond = 200, Grace = 0 },
            StoryVariables = new Godot.Collections.Dictionary { ["met"] = false, ["trust"] = 0 },
            Speakers = new Godot.Collections.Array<SpeakerResource> { speaker },
        };
        controller.SetGameVariable("scrap", 25);
        t.Scratch.AddChild(controller);
        var view = new DialogueBoxView { Controller = controller, Style = style };
        if (effect != null)
            view.Effects.Add(effect);
        t.Scratch.AddChild(view);
        return (controller, view);
    }

    private static DialogueGraph Say(string line) =>
        new GraphBuilder("say", "a").Node("a", n => n.Says("cargo", line).End()).Build();

    [GodotTest]
    public static async Task TheTextStyleReachesTheTextTheMeasureTheNameAndTheButtons(TestContext t)
    {
        var serif = new SystemFont { FontNames = new[] { "Serif" } };
        var style = new DialogueStyle { TextFont = serif, NameFont = serif, TextOutlineSize = 4, TextOutlineColor = Colors.Black, LineSpacing = 12 };
        var (c, view) = Scene(t, style);
        c.StartDialogue(DialogueResource.FromFile("res://data/dialogues/shop.json"));
        await Until(t, c, "shown");
        c.Advance();
        await Until(t, c, "choosing");
        foreach (RichTextLabel label in new[] { view.TextLabel, view.MeasureLabel })
        {
            t.Equal(serif, label.GetThemeFont("normal_font"), $"{label.Name}: the text font");
            t.Check(label.GetThemeFont("bold_font") is FontVariation { BaseFont: var bold } && bold == serif, $"{label.Name}: bold from the same font");
            t.Check(label.GetThemeFont("italics_font") is FontVariation { BaseFont: var italics } && italics == serif, $"{label.Name}: italics from the same font");
            t.Equal(12, label.GetThemeConstant("line_separation"), $"{label.Name}: line spacing");
            t.Equal(4, label.GetThemeConstant("outline_size"), $"{label.Name}: outline");
        }
        t.Equal(serif, view.NameLabel.GetThemeFont("font"), "the name font");
        t.Equal(serif, view.ChoicesBox.GetChild<Button>(0).GetThemeFont("font"), "the choice font");
        view.ApplyStyle(new DialogueStyle());
        t.Check(!view.TextLabel.HasThemeFontOverride("normal_font") && !view.NameLabel.HasThemeFontOverride("font"), "a style without fonts puts the default back");
        t.Equal(0, view.MeasureLabel.GetThemeConstant("outline_size"), "and no outline");
    }

    [GodotTest]
    public static async Task WideLineSpacingShrinksTheFontAndTheLineStillFits(TestContext t)
    {
        var (c, view) = Scene(t);
        c.StartGraph(Say(string.Join(" ", Enumerable.Repeat("A long line that takes several rows of the box.", 4))));
        await t.ProcessFrames(2);
        int tight = view.FontSize;
        view.ApplyStyle(new DialogueStyle { LineSpacing = 24 });
        await t.ProcessFrames(1);
        t.Check(view.TextFits, $"it fits at {view.FontSize}px");
        t.Check(view.FontSize < tight, $"smaller with wide spacing: {view.FontSize}px, {tight}px before");
    }

    [GodotTest]
    public static async Task AnInstalledEffectIsMarkupForTheCore(TestContext t)
    {
        var (c, view) = Scene(t, effect: new GhostEffect());
        t.Check(c.Model.MarkupTags.Contains("ghost"), "the view registered its effect's tag");
        t.Check(c.StartGraph(Say("[ghost]Boo[/ghost]!")), "it opens");
        await t.ProcessFrames(2);
        t.Equal(4, c.Model.Line.Length, "the core does not count the tag");
        t.Equal(4, view.TextLabel.GetTotalCharacterCount(), "neither does Godot");
        t.Check(c.LastIssues.All(i => !i.Message.Contains("[ghost]")), "no warning about an installed effect");
    }



    private static async Task Until(TestContext t, DialogueController c, string state)
    {
        for (int i = 0; i < 300 && c.State != state; i++)
            await t.ProcessFrames(1);
        t.Equal(state, c.State, "state");
    }

    [GodotTest]
    public static async Task TheViewFollowsTheControllerAndOnlyAsks(TestContext t)
    {
        var (c, view) = Scene(t);
        var focus = new Button { Text = "game" };
        t.Scratch.AddChild(focus);
        focus.GrabFocus();
        t.Check(!view.Visible, "hidden until a dialogue starts");
        c.StartDialogue(DialogueResource.FromFile("res://data/dialogues/shop.json"));
        await t.ProcessFrames(2);
        t.Check(view.Visible, "shown");
        t.Equal("Cargo", view.NameLabel.Text, "the speaker's display name");
        t.Check(view.Portrait.Visible && view.Portrait.Texture == c.Speaker("cargo").Moods["happy"], "the happy portrait");
        t.Check(view.TextLabel.VisibleCharacters < c.Model.Line.Length, "typing: part of the text");
        t.Check(!view.ContinueMark.Visible, "no continue mark while typing");
        await Until(t, c, "shown");
        await t.ProcessFrames(1);
        t.Equal(c.Model.Line.Length, view.TextLabel.VisibleCharacters, "all of it");
        t.Check(view.ContinueMark.Visible, "the mark in shown");
        view.Panel.EmitSignal(Control.SignalName.GuiInput, new InputEventMouseButton { ButtonIndex = MouseButton.Left, Pressed = true });
        await Until(t, c, "choosing");
        await t.ProcessFrames(1);
        t.Equal(4, view.ChoicesBox.GetChildCount(), "a button per choice");
        t.Check(view.ChoicesBox.GetChild<Button>(0).HasFocus(), "the first one has the focus");
        t.Check(!view.ContinueMark.Visible, "no mark with choices");
        view.ChoicesBox.GetChild<Button>(2).EmitSignal(BaseButton.SignalName.Pressed);    // Can I trust you?
        await t.ProcessFrames(1);
        t.Equal(1.0, (double)c.Story["trust"], "the button asked the controller to choose");
        t.Equal(0, view.ChoicesBox.GetChildCount(), "buttons gone");
        c.Close("test");
        await t.ProcessFrames(1);
        t.Check(!view.Visible && focus.HasFocus(), "hidden, and the focus back where it was");
    }

    [GodotTest]
    public static async Task ALongLineShrinksAndNeverOverflows(TestContext t)
    {
        var (c, view) = Scene(t);
        string longText = string.Join(" ", Enumerable.Repeat("Cargo talks nonstop about scrap, springs and signal repeaters.", 5));
        c.StartGraph(new GraphBuilder("long", "a").Node("a", n => n.Says("cargo", longText).Next("b"))
            .Node("b", n => n.Says("cargo", "Short.").End()).Build());
        await t.ProcessFrames(3);
        int small = view.FontSize;
        t.Check(view.TextFits && small < view.Style.MaxFontSize, $"the long line fits at {small}px");
        t.Check(view.TextLabel.GetContentHeight() <= view.TextLabel.Size.Y + 0.5f, $"content {view.TextLabel.GetContentHeight()} in {view.TextLabel.Size.Y}");
        c.Advance();
        await t.ProcessFrames(2);
        c.Advance();
        await t.ProcessFrames(2);
        t.Equal(view.Style.MaxFontSize, view.FontSize, "a short line goes back to the largest size");
    }

    [GodotTest]
    public static async Task EveryShippedLineFitsInEveryStyle(TestContext t)
    {
        var (c, view) = Scene(t);
        view.Visible = true;                                         // laid out: the text box has its size
        await t.ProcessFrames(2);
        DialogueGraph shop = DialogueResource.FromFile("res://data/dialogues/shop.json").Graph();
        foreach (string path in new[] { "res://data/styles/terminal.tres", "res://data/styles/parchment.tres" })
        {
            view.ApplyStyle(t.Load<DialogueStyle>(path));
            await t.ProcessFrames(2);
            foreach (var (id, node) in shop.Nodes.Where(n => n.Value.Line != null))
            {
                string text = Markup.Parse(TextTemplate.Interpolate(node.Line,
                    new DictionaryVariables(new System.Collections.Generic.Dictionary<string, object> { ["scrap"] = 999, ["trust"] = 99, ["met"] = true }))).Display;
                var (size, fits) = FitText.Find(Measurer(t), text, view.TextLabel.GetParent<Control>().Size,
                    view.Style.MinFontSize, view.Style.MaxFontSize);
                t.Check(fits, $"{path.GetFile()}: '{id}' fits ({size}px)");
            }
        }
    }

    [GodotTest]
    public static async Task AStyleChangesTheLookNotTheConversation(TestContext t)
    {
        var (c, view) = Scene(t, t.Load<DialogueStyle>("res://data/styles/terminal.tres"));
        c.StartDialogue(DialogueResource.FromFile("res://data/dialogues/shop.json"));
        await Until(t, c, "shown");
        var before = (c.State, c.Model.NodeId, c.Model.Visible);
        Color panelBefore = ((StyleBoxFlat)view.Panel.GetThemeStylebox("panel")).BgColor;
        view.ApplyStyle(t.Load<DialogueStyle>("res://data/styles/parchment.tres"));
        await t.ProcessFrames(2);
        t.Equal(before, (c.State, c.Model.NodeId, c.Model.Visible), "the conversation did not move");
        t.Check(((StyleBoxFlat)view.Panel.GetThemeStylebox("panel")).BgColor != panelBefore, "the panel changed colour");
        t.Check(view.Portrait.GetIndex() == view.Portrait.GetParent().GetChildCount() - 1, "parchment puts the portrait on the right");
    }
}
