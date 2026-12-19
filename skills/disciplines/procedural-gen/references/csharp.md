# procedural-gen in C# (Godot 4.8 .NET)

The Godot code of `references/voxel-terrain.md` in C#, under the same headings. Read this when
the project has a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with .NET 10; build
with `dotnet build` before every headless run. The engine-neutral Python in `SKILL.md` and the
other references has no Godot code to port.

Contents: chunk data · face-culled mesh · loading around the player on worker threads · C#
gotchas

## Chunk data

```csharp
using Godot;

/// <summary>The blocks of one 16 x 64 x 16 column of the world, as bytes. Plain C#: safe to fill on any thread.</summary>
public sealed class VoxelChunk
{
    public const int Size = 16;      // blocks along x and z
    public const int Height = 64;    // blocks along y
    public const byte Air = 0, Stone = 1, Grass = 2;

    public Vector2I Coord { get; }
    public byte[] Blocks { get; } = new byte[Size * Height * Size];   // zero-filled: all air

    public VoxelChunk(Vector2I coord) => Coord = coord;

    public static int Index(int x, int y, int z) => x + Size * (z + Size * y);

    /// <summary>Block at local coordinates; anything outside this chunk counts as air.</summary>
    public byte GetBlock(int x, int y, int z) =>
        x < 0 || x >= Size || z < 0 || z >= Size || y < 0 || y >= Height ? Air : Blocks[Index(x, y, z)];

    public void FillFromNoise(FastNoiseLite noise)
    {
        for (int x = 0; x < Size; x++)
        {
            for (int z = 0; z < Size; z++)
            {
                float n = noise.GetNoise2D(Coord.X * Size + x, Coord.Y * Size + z);   // about -1..1
                int top = Mathf.Clamp((int)((n + 1f) * 0.5f * (Height - 8)) + 4, 1, Height);
                for (int y = 0; y < top; y++)
                    Blocks[Index(x, y, z)] = y == top - 1 ? Grass : Stone;
            }
        }
    }
}
```

## Face-culled mesh

```csharp
using System.Collections.Generic;
using Godot;

/// <summary>One ArrayMesh surface per chunk, with only the faces that touch air.</summary>
public static class VoxelMesher
{
    // Per face: the neighbour to test, then the four corners, counter-clockwise seen from outside.
    private static readonly (Vector3I Normal, Vector3[] Corners)[] Faces =
    {
        (new Vector3I(1, 0, 0), new[] { new Vector3(1, 0, 1), new Vector3(1, 0, 0), new Vector3(1, 1, 0), new Vector3(1, 1, 1) }),
        (new Vector3I(-1, 0, 0), new[] { new Vector3(0, 0, 0), new Vector3(0, 0, 1), new Vector3(0, 1, 1), new Vector3(0, 1, 0) }),
        (new Vector3I(0, 1, 0), new[] { new Vector3(0, 1, 1), new Vector3(1, 1, 1), new Vector3(1, 1, 0), new Vector3(0, 1, 0) }),
        (new Vector3I(0, -1, 0), new[] { new Vector3(0, 0, 0), new Vector3(1, 0, 0), new Vector3(1, 0, 1), new Vector3(0, 0, 1) }),
        (new Vector3I(0, 0, 1), new[] { new Vector3(0, 0, 1), new Vector3(1, 0, 1), new Vector3(1, 1, 1), new Vector3(0, 1, 1) }),
        (new Vector3I(0, 0, -1), new[] { new Vector3(1, 0, 0), new Vector3(0, 0, 0), new Vector3(0, 1, 0), new Vector3(1, 1, 0) }),
    };
    private const float Tiles = 4f;                               // texture atlas: one column per block type
    private static readonly int[] Order = { 0, 2, 1, 0, 3, 2 };   // clockwise front faces, as Godot draws them

    /// <summary>Mesh arrays for AddSurfaceFromArrays(), or null when nothing is visible. Pure data work: any thread.</summary>
    public static Godot.Collections.Array BuildArrays(VoxelChunk chunk)
    {
        var verts = new List<Vector3>();
        var normals = new List<Vector3>();
        var uvs = new List<Vector2>();
        var indices = new List<int>();
        for (int y = 0; y < VoxelChunk.Height; y++)
        for (int z = 0; z < VoxelChunk.Size; z++)
        for (int x = 0; x < VoxelChunk.Size; x++)
        {
            byte block = chunk.Blocks[VoxelChunk.Index(x, y, z)];
            if (block == VoxelChunk.Air)
                continue;
            float u = (block - 1) / Tiles;
            foreach (var (n, corners) in Faces)
            {
                if (chunk.GetBlock(x + n.X, y + n.Y, z + n.Z) != VoxelChunk.Air)
                    continue;                                     // a solid neighbour hides this face
                int start = verts.Count;
                foreach (Vector3 corner in corners)
                {
                    verts.Add(new Vector3(x, y, z) + corner);
                    normals.Add(n);
                }
                uvs.Add(new Vector2(u, 1f));
                uvs.Add(new Vector2(u + 1f / Tiles, 1f));
                uvs.Add(new Vector2(u + 1f / Tiles, 0f));
                uvs.Add(new Vector2(u, 0f));
                foreach (int i in Order)
                    indices.Add(start + i);
            }
        }
        if (verts.Count == 0)
            return null;
        var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = verts.ToArray();
        arrays[(int)Mesh.ArrayType.Normal] = normals.ToArray();
        arrays[(int)Mesh.ArrayType.TexUV] = uvs.ToArray();
        arrays[(int)Mesh.ArrayType.Index] = indices.ToArray();
        return arrays;
    }
}
```

## Loading around the player on worker threads

```csharp
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Godot;

/// <summary>
/// Keeps the chunks around Player loaded. .NET tasks build the mesh arrays; the main thread,
/// the only one allowed to touch the scene tree, turns them into nodes.
/// </summary>
public partial class VoxelWorld : Node3D
{
    [Export] public Node3D Player { get; set; }
    [Export] public int ViewRadius { get; set; } = 4;         // chunks kept around the player in each direction
    [Export] public int BuildsPerFrame { get; set; } = 2;     // meshes turned into nodes per frame, to avoid hitches
    [Export] public Material Material { get; set; }
    [Export] public int WorldSeed { get; set; } = 1;

    private readonly Dictionary<Vector2I, MeshInstance3D> _chunks = new();   // null while building
    private readonly HashSet<Vector2I> _building = new();
    private readonly ConcurrentQueue<(Vector2I Coord, Godot.Collections.Array Arrays)> _finished = new();

    public int LoadedCount => _chunks.Values.Count(instance => instance != null);
    public int PendingCount => _building.Count;

    public override void _Process(double delta)
    {
        var center = new Vector2I(Mathf.FloorToInt(Player.GlobalPosition.X / VoxelChunk.Size),
                                  Mathf.FloorToInt(Player.GlobalPosition.Z / VoxelChunk.Size));
        for (int dx = -ViewRadius; dx <= ViewRadius; dx++)
        for (int dz = -ViewRadius; dz <= ViewRadius; dz++)
        {
            var coord = center + new Vector2I(dx, dz);
            if (_chunks.ContainsKey(coord))
                continue;
            _chunks[coord] = null;
            _building.Add(coord);
            int seed = WorldSeed;                            // read exports here, not on the worker
            Task.Run(() => Build(coord, seed));
        }
        foreach (Vector2I coord in _chunks.Keys.ToList())
        {
            bool far = Math.Max(Math.Abs(coord.X - center.X), Math.Abs(coord.Y - center.Y)) > ViewRadius + 1;
            if (!far || _building.Contains(coord))           // one ring of slack stops load/unload flicker
                continue;
            _chunks[coord]?.QueueFree();
            _chunks.Remove(coord);
        }
        for (int i = 0; i < BuildsPerFrame && _finished.TryDequeue(out var item); i++)
        {
            _building.Remove(item.Coord);
            if (!_chunks.ContainsKey(item.Coord) || item.Arrays == null)
                continue;                                    // unloaded while building, or all air
            var mesh = new ArrayMesh();
            mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, item.Arrays);
            mesh.SurfaceSetMaterial(0, Material);
            var instance = new MeshInstance3D
            {
                Mesh = mesh,
                Position = new Vector3(item.Coord.X * VoxelChunk.Size, 0, item.Coord.Y * VoxelChunk.Size),
            };
            AddChild(instance);
            _chunks[item.Coord] = instance;
        }
    }

    // Runs on a .NET thread-pool thread: data only, no nodes, its own noise object.
    private void Build(Vector2I coord, int seed)
    {
        Godot.Collections.Array arrays = null;
        try
        {
            var noise = new FastNoiseLite { Seed = seed };
            var chunk = new VoxelChunk(coord);
            chunk.FillFromNoise(noise);
            arrays = VoxelMesher.BuildArrays(chunk);
        }
        catch (Exception error)
        {
            GD.PushError($"chunk {coord} failed: {error.Message}");   // a task swallows exceptions otherwise
        }
        _finished.Enqueue((coord, arrays));                  // always hand back, so the chunk is not stuck building
    }
}
```

## C# gotchas

- **A chunk stays "building" forever** → an exception inside `Task.Run` vanished with the task.
  Catch inside the task, report it, and always hand a result back to the main thread.
- **Errors or crashes at random when a task touches a node** → only the main thread may use the
  scene tree. Tasks read the values they need from locals captured on the main
  thread (`seed` above), never from `[Export]` properties or nodes.
- **A compile error converting `List<Vector3>` to `Variant`** → the mesh arrays hold Variants and
  a `List` is not one. Pass `verts.ToArray()`: a `Vector3[]` becomes a `PackedVector3Array`.
