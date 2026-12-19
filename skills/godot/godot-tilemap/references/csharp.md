# godot-tilemap in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/tileset-and-terrains.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly.

Contents: 1. generate a TileSet · 2. mouse to cell and custom data · 3. place, erase,
autotile · 4. headless test · terrains · coordinate conversions · runtime tile-data
overrides · C# gotchas

## 1. Generate a TileSet `.tres` in code

A C# `SceneTree` runs with `--script` like a GDScript one. `res://tiles/` must exist:
`ResourceSaver.Save` does not create folders and returns `CantOpen`.

```csharp
// res://tools/MakeTileset.cs
// Run: dotnet build, then godot --headless --path . --script res://tools/MakeTileset.cs
using Godot;

public partial class MakeTileset : SceneTree
{
    public override void _Initialize()
    {
        var tileSet = new TileSet { TileSize = new Vector2I(16, 16) };
        tileSet.AddPhysicsLayer();
        tileSet.SetPhysicsLayerCollisionLayer(0, 1 << 1);   // bit 2 ("walls")
        tileSet.AddCustomDataLayer();
        tileSet.SetCustomDataLayerName(0, "damage");
        tileSet.SetCustomDataLayerType(0, Variant.Type.Int);

        var atlas = new TileSetAtlasSource
        {
            Texture = GD.Load<Texture2D>("res://art/tiles.png"),
            TextureRegionSize = new Vector2I(16, 16),
        };
        tileSet.AddSource(atlas, 0);                        // add before creating tiles
        atlas.CreateTile(new Vector2I(2, 1));               // column 2, row 1 of the texture
        TileData wall = atlas.GetTileData(new Vector2I(2, 1), 0);
        wall.AddCollisionPolygon(0);
        wall.SetCollisionPolygonPoints(0, 0, new[]
        {
            new Vector2(-8, -8), new Vector2(8, -8), new Vector2(8, 8), new Vector2(-8, 8),   // cell-centred
        });
        wall.SetCustomData("damage", 0);

        Error err = ResourceSaver.Save(tileSet, "res://tiles/world_tileset.tres");
        GD.Print("saved tileset: ", err);
        Quit(err == Error.Ok ? 0 : 1);
    }
}
```

## 2. Mouse position to a cell, then read custom data

```csharp
using Godot;

public partial class DamageLayer : TileMapLayer
{
    public override void _UnhandledInput(InputEvent @event)
    {
        if (@event is not InputEventMouseButton { Pressed: true })
            return;
        // The event's Position is in viewport pixels and ignores Camera2D scroll and zoom.
        var localEvent = (InputEventMouseButton)MakeInputLocal(@event);
        Vector2I cell = LocalToMap(localEvent.Position);
        TileData data = GetCellTileData(cell);            // null on an empty cell
        if (data != null)
        {
            int damage = data.GetCustomData("damage").AsInt32();
            GD.Print($"Cell {cell} deals {damage} damage");
        }
    }
}
```

## 3. Place, erase and autotile at runtime

Methods of a `TileMapLayer` subclass:

```csharp
public void PlaceWall(Vector2I cell) => SetCell(cell, 0, new Vector2I(2, 1));   // source 0, atlas column 2, row 1

public void Dig(Vector2I cell) => EraseCell(cell);   // same as SetCell(cell, -1)

public void FillWithGrass(Godot.Collections.Array<Vector2I> cells) =>
    SetCellsTerrainConnect(cells, 0, 0, true);        // terrain set 0, terrain 0
```

## 4. Headless test: a placed wall has collision and data

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` to `res://tests/`, build, then run
`godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter TileTests`.

```csharp
using Godot;

public class TileTests
{
    [GodotTest]
    public static void PlacedWallHasCollision(TestContext t)
    {
        var layer = new TileMapLayer { TileSet = t.Load<TileSet>("res://tiles/world_tileset.tres") };
        t.Scratch.AddChild(layer);
        layer.SetCell(Vector2I.Zero, 0, new Vector2I(2, 1));
        TileData data = layer.GetCellTileData(Vector2I.Zero);
        t.Check(data != null, "wall tile exists (wrong source id or atlas coords?)");
        t.Check(data != null && data.GetCollisionPolygonsCount(0) > 0, "wall tile has a collision polygon on physics layer 0");
    }
}
```

## Terrains (autotiling)

```csharp
SetCellsTerrainConnect(cells, terrainSet, terrain, ignoreEmptyTerrains);
SetCellsTerrainPath(pathCells, terrainSet, terrain, ignoreEmptyTerrains);
```

Both take a `Godot.Collections.Array<Vector2I>`. The terrain set modes are
`TileSet.TerrainMode.CornersAndSides`, `Corners` and `Sides`.

## Coordinate conversions

```csharp
Vector2I cell = LocalToMap(localPos);              // pixel (local) -> cell
Vector2 centre = MapToLocal(cell);                 // cell -> centred local pixel position
Vector2I right = GetNeighborCell(cell, TileSet.CellNeighbor.RightSide);
Godot.Collections.Array<Vector2I> around = GetSurroundingCells(cell);   // all edge neighbours
```

For global coordinates wrap with `ToLocal()` / `ToGlobal()`.

## Runtime tile-data overrides

```csharp
using Godot;

public partial class TintedLayer : TileMapLayer
{
    public override bool _UseTileDataRuntimeUpdate(Vector2I coords) =>
        GetCellAtlasCoords(coords) == new Vector2I(3, 0);   // only these tiles

    public override void _TileDataRuntimeUpdate(Vector2I coords, TileData tileData)
    {
        // Duplicate sub-resources before editing: they are shared with the TileSet.
        tileData.Modulate = new Color(1f, 0.6f, 0.6f);
    }
}
```

Call `NotifyRuntimeTileDataUpdate()` when `_UseTileDataRuntimeUpdate` should answer
differently. `GetCellTileData()` keeps returning the shared `TileData`, so a test checks the
override by counting calls from a subclass, not by reading the cell.

## C# gotchas

- **`SetCellsTerrainConnect(new[] { a, b }, 0, 0)` does not compile (CS1503)** → the engine
  wants a `Godot.Collections.Array<Vector2I>`, and a C# array does not convert. Build one:
  `new Godot.Collections.Array<Vector2I> { a, b }`, or `new(list)` from any `IEnumerable`.
- **`if (data.GetCustomData("damage") is int damage)` does not compile (CS8121)** →
  `GetCustomData()` returns a `Variant`. Convert it: `.AsInt32()`, `.AsBool()`,
  `.AsString()`; check `.VariantType` when the layer type is unknown.
- **`SetPhysicsLayerCollisionLayer(0, 1 << bit)` does not compile (CS1503)** → collision
  layers are `uint`. Write `1u << bit`; a constant such as `1 << 1` converts on its own.
- **`--script res://tools/MakeTileset.cs` logs `Cannot instantiate C# script because the
  associated class could not be found`** → the file was added or renamed after the last
  `dotnet build`, or the class name differs from the file name. Rename, build, rerun.
