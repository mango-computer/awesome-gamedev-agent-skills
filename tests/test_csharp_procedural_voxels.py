"""C# version of procedural-gen's voxel terrain (references/csharp.md)."""
from tests.csharp_harness import DotnetExampleCase, csharp_snippet

CS = "skills/disciplines/procedural-gen/references/csharp.md"
SEED_7_FACES = 46602   # must match tests/test_procedural_voxels.py: same algorithm, same noise


class VoxelTerrainCSharpExamples(DotnetExampleCase):
    def test_mesher_world_and_parity_with_gdscript(self):
        files = {
            "voxel/VoxelChunk.cs": csharp_snippet(CS, "## Chunk data"),
            "voxel/VoxelMesher.cs": csharp_snippet(CS, "## Face-culled mesh"),
            "voxel/VoxelWorld.cs": csharp_snippet(CS, "## Loading around the player"),
        }
        tests = f"""\
            using System.Linq;
            using System.Threading.Tasks;
            using Godot;

            public class VoxelTests
            {{
                static int Faces(VoxelChunk chunk)
                {{
                    var arrays = VoxelMesher.BuildArrays(chunk);
                    return arrays == null ? 0 : ((Vector3[])arrays[(int)Mesh.ArrayType.Vertex]).Length / 4;
                }}

                [GodotTest]
                public static void CullingWindingAndSeedRegression(TestContext t)
                {{
                    var chunk = new VoxelChunk(Vector2I.Zero);
                    t.Check(VoxelMesher.BuildArrays(chunk) == null, "an empty chunk has no mesh");
                    chunk.Blocks[VoxelChunk.Index(3, 3, 3)] = VoxelChunk.Stone;
                    t.Equal(6, Faces(chunk), "one block");
                    chunk.Blocks[VoxelChunk.Index(4, 3, 3)] = VoxelChunk.Stone;
                    t.Equal(10, Faces(chunk), "two neighbours share a hidden pair");
                    var slab = new VoxelChunk(Vector2I.Zero);
                    for (int y = 0; y < 4; y++)
                    for (int z = 0; z < VoxelChunk.Size; z++)
                    for (int x = 0; x < VoxelChunk.Size; x++)
                        slab.Blocks[VoxelChunk.Index(x, y, z)] = VoxelChunk.Stone;
                    t.Equal(256 + 256 + 4 * 16 * 4, Faces(slab), "a slab shows only its skin");
                    var data = VoxelMesher.BuildArrays(slab);
                    var verts = (Vector3[])data[(int)Mesh.ArrayType.Vertex];
                    var normals = (Vector3[])data[(int)Mesh.ArrayType.Normal];
                    var indices = (int[])data[(int)Mesh.ArrayType.Index];
                    bool clockwise = true;
                    for (int i = 0; i < indices.Length; i += 3)
                    {{
                        Vector3 a = verts[indices[i]];
                        Vector3 cross = (verts[indices[i + 1]] - a).Cross(verts[indices[i + 2]] - a);
                        clockwise &= cross.Dot(normals[indices[i]]) < 0f;
                    }}
                    t.Check(clockwise, "every triangle is clockwise seen from outside");
                    var noise = new FastNoiseLite {{ Seed = 7 }};
                    int total = 0;
                    for (int i = 0; i < 16; i++)
                    {{
                        var c = new VoxelChunk(new Vector2I(i % 4, i / 4));
                        c.FillFromNoise(noise);
                        total += Faces(c);
                    }}
                    t.Equal({SEED_7_FACES}, total, "same faces as the GDScript version");
                }}

                [GodotTest]
                public static async Task WorldLoadsAroundThePlayer(TestContext t)
                {{
                    var player = new Node3D();
                    t.Scratch.AddChild(player);
                    var world = new VoxelWorld {{ Player = player, ViewRadius = 1, BuildsPerFrame = 4 }};
                    t.Scratch.AddChild(world);
                    for (int i = 0; i < 200 && !(world.LoadedCount == 9 && world.PendingCount == 0); i++)
                        await t.ProcessFrames(1);
                    t.Check(world.LoadedCount == 9 && world.GetChildCount() == 9, "nine chunks around the start");
                    player.Position = new Vector3(5 * VoxelChunk.Size, 0, 0);
                    for (int i = 0; i < 300; i++)                        // wait first: the move takes effect next frame
                    {{
                        await t.ProcessFrames(1);
                        if (world.LoadedCount == 9 && world.PendingCount == 0 && world.GetChildCount() == 9)
                            break;
                    }}
                    await t.ProcessFrames(1);
                    var xs = world.GetChildren().OfType<MeshInstance3D>().Select(m => Mathf.FloorToInt(m.Position.X / VoxelChunk.Size)).ToList();
                    t.Check(world.GetChildCount() == 9 && xs.All(x => x >= 4 && x <= 6), "old chunks freed, new ones loaded");
                }}
            }}
        """
        self.run_csharp(files, tests, expect_passed=2)
