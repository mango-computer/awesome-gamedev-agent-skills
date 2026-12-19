# godot-shaders in C# (Godot 4.8 .NET)

The GDScript in `SKILL.md` in C#, under the same headings: setting uniforms from code and
the headless compile check. Shader code (`.gdshader`) is the same whatever the project's
language. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot
4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the
last compiled assembly.

## Core workflow: uniforms from code

Step 4's `material.set_shader_parameter("scroll_speed", 0.5)`, as methods on the node that
holds the `ShaderMaterial` (here a `Sprite2D` wired as in the `.tscn` example):

```csharp
public void SetScrollSpeed(float speed)
{
    var material = (ShaderMaterial)Material;             // shared by every node using this resource
    material.SetShaderParameter("scroll_speed", speed);  // the uniform's name in the shader
}

public float ScrollSpeed() => ((ShaderMaterial)Material).GetShaderParameter("scroll_speed").AsSingle();
```

## 4. Headless compile check for every `.gdshader`

Save as `res://tests/CompileShaders.cs` (the file name must match the class), build, then
run `godot --headless --path . --script res://tests/CompileShaders.cs > shaders.log 2>&1`
and grep the log as in `SKILL.md`.

```csharp
using System.Collections.Generic;
using Godot;

public partial class CompileShaders : SceneTree
{
    public override void _Initialize()
    {
        List<string> paths = Find("res://", "gdshader");
        foreach (string path in paths)
        {
            GD.Print("compiling ", path);                // a SHADER ERROR prints right after this
            var shader = GD.Load<Shader>(path);
            shader.GetShaderUniformList();               // forces the compile; Load() alone is lazy
        }
        GD.Print($"Compiled {paths.Count} shaders");
        Quit(0);
    }

    private static List<string> Find(string dir, string ext)
    {
        var found = new List<string>();
        foreach (string file in DirAccess.GetFilesAt(dir))
        {
            if (file.GetExtension() == ext)
                found.Add(dir.PathJoin(file));
        }
        foreach (string sub in DirAccess.GetDirectoriesAt(dir))
        {
            if (!sub.StartsWith('.'))                    // skips .godot/ and other hidden folders
                found.AddRange(Find(dir.PathJoin(sub), ext));
        }
        return found;
    }
}
```

## C# gotchas

- **A uniform reads as 0 from C# although the shader declares `= 0.3`** →
  `GetShaderParameter()` returns a nil `Variant` until the parameter is set on that
  material, and `.AsSingle()` turns nil into 0 without an error. Set the value from code (or
  in the `.tscn`) before reading it, or check `VariantType == Variant.Type.Nil`.
- **`SetShaderParameter("ScrollSpeed", ...)` changes nothing** → the material stores any
  name without complaint, and the shader only reads `scroll_speed`. Use the uniform's name
  exactly as written in the `.gdshader`.
- **`Cannot instantiate C# script because the associated class could not be found`** on
  `--script` → the file is named after the GDScript (`compile_shaders.cs`) but the class is
  `CompileShaders`. File and class names must match, case included.
- **A new shader check does nothing headless** → Godot loaded the previous assembly. Run
  `dotnet build` first; `--headless` never compiles C#.
