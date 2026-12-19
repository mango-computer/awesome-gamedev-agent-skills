# godot-export in C# (Godot 4.8 .NET)

The GDScript patterns from `SKILL.md` and `references/presets-and-cli.md` in C#, under the same
headings, and what changes when a C# project is exported. Read this when the project has a
`.csproj` next to `project.godot`. Targets Godot 4.8 .NET with .NET 10.

Contents: exporting a C# project · 2. detect the build · 3. write paths · PCK patching &
DLC · C# gotchas

## Exporting a C# project

- **Platforms.** C# projects export to Windows, Linux and macOS. Android and iOS are
  experimental, and iOS exports need a Mac. Web is not supported in Godot 4: the export
  stops with `Exporting to Web is currently not supported in Godot 4 when using C#/.NET`.
- **Templates.** The .NET editor reads its own template folder,
  `export_templates/4.8.stable.mono/`, so install the .NET export templates. Templates in
  `4.8.stable/` are for the standard editor.
- **The export builds the C#.** It needs `Game.sln` next to `Game.csproj`; the error names
  the exact path it expects. Then it runs a
  self-contained `dotnet publish` for the target platform, which restores that platform's
  .NET runtime pack from NuGet, or from the local package cache once it has been downloaded.
- **The `.pck` holds no compiled C#.** For the smoke run in `SKILL.md` step 5, build first
  and keep `--path` on the project so the editor finds the assembly:

  ```bash
  dotnet build
  godot --headless --path . --export-pack "Linux" build/game.pck
  godot --headless --path . --main-pack build/game.pck --quit-after 300 > run.log 2>&1
  ```

  That run checks the packed scenes, resources and feature tags against the project's
  Debug assembly. Only the exported game, launched on its platform, checks the published C#.

## 2. Detect the build at runtime

```csharp
using Godot;

public partial class Boot : Node
{
    public override void _Ready()
    {
        if (OS.HasFeature("dedicated_server") || DisplayServer.GetName() == "headless")
            StartServerOnly();                       // skip rendering and UI
        if (OS.HasFeature("web"))
            ApplyWebSettings();
        if (OS.HasFeature("demo"))                   // a custom tag set in one preset's Features
            LimitContent();
    }

    // Your project's versions; these only report which branch ran.
    private void StartServerOnly() => GD.Print("Boot: server only");
    private void ApplyWebSettings() => GD.Print("Boot: web settings");
    private void LimitContent() => GD.Print("Boot: demo content");
}
```

`OS.HasFeature("web")` stays false in a C# build, since C# cannot export to the web.

## 3. Write paths that survive export

```csharp
using Godot;

public partial class SaveGame : Node
{
    public const string SavePath = "user://savegame.tres";   // res:// is read-only inside a .pck

    public override void _Ready() => GD.Print(OS.GetUserDataDir());   // where user:// lives here
}
```

## PCK patching & DLC

```csharp
using Godot;

public partial class Dlc : Node
{
    /// <summary>Mounts a pack into res://; false when the file is missing or not a pack.</summary>
    public static bool Mount(string path = "user://dlc1.pck") => ProjectSettings.LoadResourcePack(path);
}
```

A pack carries no compiled C#. A scene in a DLC pack can use the classes the game's assembly
already has; a script that exists only in the pack fails to instance (C# gotchas).

## C# gotchas

- **The export exits 0, but the game has no C#** → the log says `This project contains C#
  files but no solution file was found`, or `Export .NET Project: Failed to build project`.
  Both are printed as errors while the command still succeeds. Grep the export log for
  `ERROR:` in CI, not only the exit code.
- **`no solution file was found` although a solution exists** → .NET 10's
  `dotnet new sln` writes `Game.slnx`, and Godot 4.8 looks for `Game.sln`. Create it with
  `dotnet new sln -n Game --format sln`, then `dotnet sln Game.sln add Game.csproj`.
- **`Failed to build project` only in CI** → the self-contained publish could not restore the
  platform's runtime pack (`Microsoft.NETCore.App.Runtime.<rid>`). Allow NuGet access or cache
  the packages folder between runs.
- **`No export template found at .../4.8.stable.mono/...`** although templates are installed
  → they are the standard ones. Install the .NET templates for the same version.
- **`Cannot instantiate C# script because the associated class could not be found`** when
  running a pack → the assembly with that class was not loaded: the pack ran without
  `--path` to a built project, or a DLC pack brought a script the game was not compiled with.
