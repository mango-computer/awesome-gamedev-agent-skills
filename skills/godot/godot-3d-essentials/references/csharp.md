# godot-3d-essentials in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/scene-and-environment.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly.

Contents: the scene check · 1. sun and environment · 2. a material · 3. fill a GridMap ·
Transform3D · modular characters · GridMap and MeshLibrary · C# gotchas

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

## Modular characters on one skeleton

```csharp
using System.Collections.Generic;
using Godot;

/// <summary>An outfit moved onto the body's skeleton, and a body cut down to the bones it keeps.</summary>
public static class ModularBody
{
    public static List<MeshInstance3D> Dress(PackedScene outfit, Skeleton3D skeleton, float size = 1f)
    {
        Node part = outfit.Instantiate();
        var worn = new List<MeshInstance3D>();
        foreach (Node node in part.FindChildren("*", "MeshInstance3D", true, false))
            worn.Add((MeshInstance3D)node);
        foreach (MeshInstance3D mesh in worn)
        {
            mesh.Owner = null;                          // it belonged to the outfit's scene
            mesh.GetParent().RemoveChild(mesh);
            skeleton.AddChild(mesh);
            mesh.Skeleton = mesh.GetPathTo(skeleton);   // skins bind by bone name
            if (mesh.GetBlendShapeCount() > 0)
                mesh.SetBlendShapeValue(0, size);       // a kit's "Size" shape fits it to the body
        }
        part.Free();
        return worn;
    }

    /// <summary>Keeps the triangles whose three vertices go at least half with `bones`.</summary>
    public static void KeepOnly(MeshInstance3D instance, params string[] bones)
    {
        if (instance.Mesh is not ArrayMesh mesh || instance.Skin == null || mesh.GetSurfaceCount() != 1)
            return;
        var skeleton = instance.GetNode<Skeleton3D>(instance.Skeleton);
        var keep = new HashSet<int>();
        for (int bind = 0; bind < instance.Skin.GetBindCount(); bind++)
        {
            string bone = instance.Skin.GetBindName(bind);
            if (bone == "")
                bone = skeleton.GetBoneName(instance.Skin.GetBindBone(bind));
            if (System.Array.IndexOf(bones, bone) >= 0)
                keep.Add(bind);
        }
        Godot.Collections.Array arrays = mesh.SurfaceGetArrays(0);
        int[] boneIds = arrays[(int)Mesh.ArrayType.Bones].AsInt32Array();
        float[] weights = arrays[(int)Mesh.ArrayType.Weights].AsFloat32Array();
        int[] index = arrays[(int)Mesh.ArrayType.Index].AsInt32Array();
        int perVertex = boneIds.Length / arrays[(int)Mesh.ArrayType.Vertex].AsVector3Array().Length;
        bool Kept(int vertex)
        {
            float weight = 0f;
            for (int i = vertex * perVertex; i < (vertex + 1) * perVertex; i++)
                if (keep.Contains(boneIds[i]))
                    weight += weights[i];
            return weight >= 0.5f;
        }
        var trimmed = new List<int>();
        for (int i = 0; i + 2 < index.Length; i += 3)
            if (Kept(index[i]) && Kept(index[i + 1]) && Kept(index[i + 2]))
                trimmed.AddRange(new[] { index[i], index[i + 1], index[i + 2] });
        if (trimmed.Count == index.Length)
            return;
        arrays[(int)Mesh.ArrayType.Index] = trimmed.ToArray();
        var cut = new ArrayMesh();
        cut.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays, null, null,
            mesh.SurfaceGetFormat(0) & Mesh.ArrayFormat.FlagUse8BoneWeights);
        cut.SurfaceSetMaterial(0, mesh.SurfaceGetMaterial(0));
        instance.Mesh = cut;
    }
}
```

`GetBlendShapeCount()` and `SetBlendShapeValue()` are on `MeshInstance3D`, not on `Mesh`.
`Mesh.GetAabb()` still covers the cut vertices (see the reference). `KeepOnly()` copies the
mesh's arrays into .NET: run it in a tool script, not while playing, and save the cut mesh with
`ResourceSaver.Save(instance.Mesh, "res://head.res")`. Copying them while playing left an
intermittent segfault on exit (`godot-csharp`'s gotchas).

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
