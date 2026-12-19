# godot-ui-control in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/layout-and-theming.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot
4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the
last compiled assembly.

Contents: 1. Full Rect from code · 2. menu with initial focus · 3. leftover space ·
4. layout test · size flags · Theme and StyleBox · focus navigation · C# gotchas

Blocks that hold only methods or statements go inside the node's own class.

## 1. Full Rect from code (anchors *and* offsets)

```csharp
using Godot;

public partial class FullRectPanel : Control
{
    public override void _Ready()
    {
        // Setting only anchors (or AnchorsPreset) keeps the old offsets, so the rect would
        // not snap to the preset. This moves anchors AND resets offsets.
        SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
    }
}
```

## 2. A menu from containers, with initial focus

```csharp
using Godot;

public partial class MainMenu : VBoxContainer       // children stack vertically, auto-sized
{
    public override void _Ready()
    {
        foreach (Node child in GetChildren())
        {
            if (child is Button button)
            {
                StringName which = button.Name;     // taken now, like bind() in GDScript
                button.Pressed += () => OnButtonPressed(which);
            }
        }
        // Give the first button focus so a gamepad can navigate immediately.
        if (GetChildCount() > 0)
            GetChild<Control>(0).GrabFocus();
    }

    private void OnButtonPressed(StringName which)
    {
        switch ((string)which)
        {
            case "PlayButton":
                GetTree().ChangeSceneToFile("res://game.tscn");
                break;
            case "QuitButton":
                GetTree().Quit();
                break;
        }
    }
}
```

## 3. One child takes the leftover space

```csharp
public override void _Ready()
{
    GetNode<Control>("Label").SizeFlagsHorizontal = SizeFlags.ShrinkBegin;
    GetNode<Control>("Spacer").SizeFlagsHorizontal = SizeFlags.ExpandFill;   // grows to fill
}
```

## 4. Headless layout test at several sizes

A `[GodotTest]` for `godot-csharp-headless-testing`'s runner. Copy `GodotTestRunner.cs` to
`res://tests/`, build, then run
`godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter UiLayoutTests`.

```csharp
using System.Threading.Tasks;
using Godot;

public class UiLayoutTests
{
    // The sizes the UI really gets. With stretch mode canvas_items and aspect "expand",
    // a 2560x1080 window on a 1152x648 base gives the UI 1536x648, not 2560x1080.
    private static readonly Vector2I[] Sizes = { new(1152, 648), new(1536, 648), new(1152, 864) };

    [GodotTest]
    public static async Task MainMenuFitsEverySize(TestContext t)
    {
        foreach (Vector2I size in Sizes)
        {
            var vp = new SubViewport { Size = size };
            t.Scratch.AddChild(vp);
            var ui = t.Load<PackedScene>("res://ui/main_menu.tscn").Instantiate<Control>();
            vp.AddChild(ui);
            await t.ProcessFrames(2);                   // containers re-sort a frame later
            var screen = new Rect2(Vector2.Zero, size);
            foreach (Node node in ui.FindChildren("*", "Control", true, false))
            {
                var c = (Control)node;
                if (c.IsVisibleInTree())
                    t.Check(screen.Encloses(c.GetGlobalRect()), $"{ui.GetPathTo(c)} off-screen at {size}: {c.GetGlobalRect()}");
            }
            t.Check(vp.GuiGetFocusOwner() != null, $"nothing has focus at {size}, so a gamepad cannot navigate");
            vp.Free();
        }
    }
}
```

Children of a `ScrollContainer` are meant to extend past it; skip them (or check only the
container) when the menu scrolls.

## Size flags

```csharp
// SizeFlagsHorizontal / SizeFlagsVertical take Control.SizeFlags, a flags enum:
control.SizeFlagsHorizontal = Control.SizeFlags.Fill;           // fill assigned space
control.SizeFlagsHorizontal = Control.SizeFlags.Expand | Control.SizeFlags.Fill;  // = ExpandFill
control.SizeFlagsHorizontal = Control.SizeFlags.ShrinkBegin;    // shrink to min, align to start
control.SizeFlagsHorizontal = Control.SizeFlags.ShrinkCenter;   // shrink to min, centred
control.SizeFlagsVertical = Control.SizeFlags.ShrinkEnd;        // shrink to min, align to end
control.SizeFlagsStretchRatio = 2f;    // relative share of expand space among siblings
```

## Theme and StyleBox

```csharp
var theme = new Theme();
theme.SetColor("font_color", "Button", Colors.White);  // item and type names as in GDScript
theme.SetFontSize("font_size", "Button", 18);
var sb = new StyleBoxFlat { BgColor = new Color(0.1f, 0.1f, 0.15f) };
sb.SetCornerRadiusAll(8);
sb.SetContentMarginAll(12);
theme.SetStylebox("normal", "Button", sb);
control.Theme = theme;                                 // inherited by the whole subtree
```

Per-node overrides (win over the inherited Theme):

```csharp
AddThemeColorOverride("font_color", Colors.Red);
AddThemeFontSizeOverride("font_size", 24);
AddThemeStyleboxOverride("panel", myStylebox);
AddThemeConstantOverride("separation", 16);           // e.g. VBox spacing
RemoveThemeColorOverride("font_color");
```

## Focus navigation (keyboard / gamepad)

```csharp
control.FocusMode = Control.FocusModeEnum.All;   // also None, Click (mouse only),
                                                 // Accessibility (screen readers only)
control.GrabFocus();
// Explicit neighbours (NodePaths) override automatic geometry-based neighbour finding:
control.FocusNeighborBottom = nextButton.GetPath();
control.FocusNext = other.GetPath();             // Tab order
```

## C# gotchas

- **`Control.FocusMode.All` does not compile (CS0120, CS0176)** → when a property and its
  enum share a name, the C# enum gets an `Enum` suffix: `Control.FocusModeEnum.All`,
  `Control.MouseFilterEnum.Ignore`, `Node.ProcessModeEnum.WhenPaused`.
- **A theme override changes nothing, with no error** → theme item names are the engine's
  strings. `AddThemeColorOverride("FontColor", ...)` stores an override nobody reads; write
  `"font_color"`, `"separation"`, `"normal"`.
- **`InvalidCastException` in `_Ready()` from `GetChild<Control>(0)`** → the first child is
  not a `Control` (a `Timer`, an `AudioStreamPlayer`). Where that can happen, test with
  `GetChild(0) is Control first` before calling `GrabFocus()`.
- **A layout change does not show in a headless run** → Godot loaded the previous assembly.
  Run `dotnet build` first; `--headless` never compiles C#.
