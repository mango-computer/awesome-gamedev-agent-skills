# godot-3d-essentials in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/scene-and-environment.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly.

Contents: the scene check · 1. sun and environment · 2. a material · 3. fill a GridMap ·
Transform3D · GridMap and MeshLibrary · C# gotchas

## The scene check (workflow step 7)

`assets/check_3d_scene.gd` stays GDScript and reads only engine properties, so it runs
unchanged on a scene built by C# scripts, including lights they add in `_Ready()`. Build
first, then run it as in `SKILL.md`:

```bash
dotnet build
godot --headless --path <project> --script <this skill>/assets/check_3d_scene.gd -- res://level.tscn
```

## 1. Sun and environment from code

```csharp
public override void _Ready()
{
    var sun = new DirectionalLight3D
    {
        RotationDegrees = new Vector3(-50, -30, 0),   // pointing down: -X tilt
        ShadowEnabled = true,
    };
    AddChild(sun);

    var env = new Environment
    {
        BackgroundMode = Environment.BGMode.Sky,
        Sky = new Sky { SkyMaterial = new ProceduralSkyMaterial() },
        AmbientLightSource = Environment.AmbientSource.Sky,
        TonemapMode = Environment.ToneMapper.Agx,
    };
    AddChild(new WorldEnvironment { Environment = env });
}
```

## 2. A material from code

```csharp
public void Tint(MeshInstance3D mesh, Color color)
{
    var mat = new StandardMaterial3D { AlbedoColor = color, Roughness = 0.6f };
    mesh.MaterialOverride = mat;   // wins over surface and mesh materials
}
```

## 3. Fill a GridMap from code

```csharp
private GridMap _grid;   // MeshLibrary and CellSize set on the node

public override void _Ready() => _grid = GetNode<GridMap>("GridMap");

public void BuildFloor(int width, int depth, int itemId)
{
    for (int x = 0; x < width; x++)
        for (int z = 0; z < depth; z++)
            _grid.SetCellItem(new Vector3I(x, 0, z), itemId);   // -1 clears a cell
}
```

## Transform3D

```csharp
GlobalPosition = new Vector3(1, 0, 2);
RotateY(Mathf.DegToRad(90f));                    // rotate about local Y
RotationDegrees = new Vector3(0, 45, 0);
LookAt(targetGlobalPos, Vector3.Up);             // global-space orientation
Transform = Transform.TranslatedLocal(Vector3.Forward * 2f);   // move along local -Z
Basis = Basis.Orthonormalized();                 // fix drift after many rotations
```

The camera helpers are `ProjectRayOrigin(screenPos)`, `ProjectRayNormal(screenPos)` and
`UnprojectPosition(worldPos)`.

## GridMap & MeshLibrary

```csharp
public void GridmapCalls(GridMap grid, Vector3I cell, int itemId, int orientation)
{
    grid.SetCellItem(cell, itemId, orientation);
    GD.Print(grid.GetCellItem(cell));            // -1 if empty (GridMap.InvalidCellItem)
    GD.Print(grid.GetUsedCells());
    Vector3 centre = grid.MapToLocal(cell);      // cell -> local position of its centre
    GD.Print(grid.LocalToMap(centre) == cell);   // position -> cell
    grid.Clear();
}
```

The orientation comes from `grid.GetOrthogonalIndexFromBasis(basis)`.

## C# gotchas

- **`new Environment { ... }` does not compile (CS0104: ambiguous reference)** → a
  `using System;` in the file brings in `System.Environment`. Write `Godot.Environment`, or add
  `using Environment = Godot.Environment;`.
- **`RotateY(Mathf.DegToRad(90.0))` does not compile (CS1503)** → a `double` literal picks the
  `double` overload, and node rotations take `float`. Write `90f`.
- **`Transform.Origin.Y = 0f;` does not compile (CS1612)** → `Transform`, `Position` and
  `RotationDegrees` return struct copies. Assign a whole value:
  `Transform = Transform with { Origin = Transform.Origin with { Y = 0f } };`.
