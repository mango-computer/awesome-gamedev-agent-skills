# godot-android-performance in C# (Godot 4.8 .NET)

The code from `SKILL.md` and `references/device-diagnosis.md` in C#, under the same headings.
Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with
.NET 10; `dotnet build` before every headless run, and export as usual for the device.

Contents: the probe · 1. quality preset · 2. triangle split · 3. notice before heavy work ·
4. runtime flags · 7. testing without touch input · C# gotchas

## The probe

`assets/PerfProbe.cs` is the C# twin of `assets/perf_probe.gd`: the same `PERF` lines, so
everything in the process and the reference reads it unchanged. Copy it into the project and
register it as an autoload (`PerfProbe="*res://PerfProbe.cs"` under `[autoload]`). Time a step
with `PerfProbe.Measure("load level", () => GD.Load<PackedScene>(path))`; the overload for an
`Action` covers steps that return nothing. `scripts/check_godot_android_perf.py` reads `.cs`
files too.

## 1. One quality preset, applied to every scene

```csharp
using Godot;

/// <summary>Call Quality.Apply(this) from the _Ready() of EVERY scene, menus included.</summary>
public static class Quality
{
    public static void Apply(Node scene) => Apply(scene, OS.HasFeature("mobile"));

    public static void Apply(Node scene, bool performance)
    {
        Viewport vp = scene.GetViewport();
        vp.Msaa3D = performance ? Viewport.Msaa.Disabled : Viewport.Msaa.Msaa2X;
        // FSR is Forward+ only; the Mobile renderer warns and falls back, so pick bilinear there.
        if (RenderingServer.GetCurrentRenderingMethod() != "forward_plus")
            vp.Scaling3DMode = Viewport.Scaling3DModeEnum.Bilinear;
        vp.Scaling3DScale = performance && OS.HasFeature("mobile") ? 0.6f : 1.0f;
        vp.MeshLodThreshold = performance ? 8.0f : 1.0f;
        foreach (Node node in scene.FindChildren("*", nameof(WorldEnvironment), true, false))
        {
            var env = ((WorldEnvironment)node).Environment;
            if (env != null)
                env.GlowEnabled = !performance;
        }
        foreach (Node node in scene.FindChildren("*", nameof(DirectionalLight3D), true, false))
            ((DirectionalLight3D)node).DirectionalShadowMode = performance
                ? DirectionalLight3D.ShadowMode.Parallel2Splits
                : DirectionalLight3D.ShadowMode.Parallel4Splits;
        // Decorative point lights cost per pixel on every surface they reach.
        scene.GetTree().CallGroup("decor_lights", Node3D.MethodName.SetVisible, !performance);
    }
}
```

A default parameter value must be a compile-time constant, so the `OS.HasFeature("mobile")`
default of the GDScript version becomes the one-argument overload.

## 2. Split the triangle cost: visible pass and shadow pass

```csharp
using Godot;

public partial class RenderStats : Node
{
    /// <summary>"visible: 120k tris, 85 draws | shadows: 300k tris, 40 draws" for this viewport.</summary>
    public string RenderSplit()
    {
        Rid vp = GetViewport().GetViewportRid();
        string Pass(RenderingServer.ViewportRenderInfoType type) =>
            $"{RenderingServer.ViewportGetRenderInfo(vp, type, RenderingServer.ViewportRenderInfo.PrimitivesInFrame) / 1000}k tris, " +
            $"{RenderingServer.ViewportGetRenderInfo(vp, type, RenderingServer.ViewportRenderInfo.DrawCallsInFrame)} draws";
        return $"visible: {Pass(RenderingServer.ViewportRenderInfoType.Visible)} | " +
               $"shadows: {Pass(RenderingServer.ViewportRenderInfoType.Shadow)}";
    }
}
```

## 3. Show the notice before heavy work

```csharp
using Godot;

/// <summary>A frame blocked on compilation or loading cannot draw: show the notice first.</summary>
public partial class LevelLoader : Node
{
    [Export] public PackedScene Content { get; set; }   // meshes and materials whose pipelines compile now

    public override async void _Ready()
    {
        var notice = new Label { Text = "Preparing graphics… (the first launch takes longer)" };
        notice.SetAnchorsAndOffsetsPreset(Control.LayoutPreset.Center);
        AddChild(notice);
        for (int i = 0; i < 2; i++)
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AddChild(Content.Instantiate());
        for (int i = 0; i < 4; i++)
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        notice.QueueFree();
    }
}
```

When the notice covers buttons, set `MouseFilter = Control.MouseFilterEnum.Stop` on a
`Control` behind it so repeated taps do not reach them.

## 4. Runtime flags for bisecting on the device

```csharp
using Godot;

/// <summary>Toggles read at run time, so each test run needs no rebuild.</summary>
public static class DebugFlags
{
    public static bool Has(string name) => OS.IsDebugBuild() && FileAccess.FileExists("user://debug_" + name);
}
```

Guard each suspect, for example `if (!DebugFlags.Has("no_particles")) SpawnPools();`; the adb
commands are the same.

## 7. Testing without touch input

```csharp
using Godot;

public partial class MainMenu : Control
{
    [Export(PropertyHint.File, "*.tscn")] public string FirstLevel { get; set; } = "res://levels/level_1.tscn";

    public override void _Ready()
    {
        // Debug builds start a game by themselves when the flag file exists.
        if (OS.IsDebugBuild() && FileAccess.FileExists("user://autostart"))
            GetTree().CreateTimer(2.0).Timeout += StartNewGame;
    }

    private void StartNewGame() => GetTree().ChangeSceneToFile(FirstLevel);
}
```

## C# gotchas

- **`PERF ... fps=29,5` in the log, and scripts that read it fail** → `$"{x:F1}"` formats with
  the current culture, which Godot .NET leaves as the system's: with a Spanish locale it
  printed `1,5`. Format logs that tools parse with `string.Create(CultureInfo.InvariantCulture,
  $"...")`, as `PerfProbe.cs` does.
- **`CS0104: 'Environment' is an ambiguous reference`** → with `using System;` (or implicit
  usings) the name means both `System.Environment` and `Godot.Environment`. Write
  `Godot.Environment`, or `var` as Pattern 1 does.
