"""procedural-gen's voxel terrain (references/voxel-terrain.md), run in Godot 4.8."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "skills/disciplines/procedural-gen/references/voxel-terrain.md"
ENGINE = os.environ.get("GODOT_BIN") or os.environ.get("GODOT_MONO_BIN") or shutil.which("godot") or shutil.which("godot4")
# 16 chunks of 16 x 64 x 16 from FastNoiseLite seed 7; references/csharp.md must give the same count.
SEED_7_FACES = 46602


def block(heading):
    return re.findall(r"```gdscript\n(.*?)```", DOC.read_text(encoding="utf-8").split(heading, 1)[1], re.S)[0]


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the voxel examples")
class VoxelTerrainTests(unittest.TestCase):
    def run_project(self, runner):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/name="Voxels"\n'
                '[rendering]\nrenderer/rendering_method="gl_compatibility"\n', encoding="utf-8")
            (project / "voxel").mkdir()
            (project / "voxel/voxel_chunk.gd").write_text(block("## Chunk data"), encoding="utf-8")
            (project / "voxel/voxel_mesher.gd").write_text(block("## Face-culled mesh"), encoding="utf-8")
            (project / "voxel/voxel_world.gd").write_text(block("## Loading around the player"), encoding="utf-8")
            (project / "runner.gd").write_text(runner, encoding="utf-8")
            subprocess.run([ENGINE, "--headless", "--path", directory, "--import"], capture_output=True, timeout=120)
            done = subprocess.run([ENGINE, "--headless", "--path", directory, "--script", "res://runner.gd"],
                                  capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        log = done.stdout + done.stderr
        self.assertEqual(done.returncode, 0, log)
        self.assertNotRegex(log, r"(?m)^\s*(SCRIPT ERROR|ERROR):", log)
        self.assertIn("VOXELS_OK", log, log)
        return log

    def test_culling_winding_and_seed_regression(self):
        self.run_project(f"""extends SceneTree

func faces(chunk: VoxelChunk) -> int:
    var arrays := VoxelMesher.build_arrays(chunk)
    return 0 if arrays.is_empty() else (arrays[Mesh.ARRAY_VERTEX] as PackedVector3Array).size() / 4

func _initialize() -> void:
    var ok := true
    var chunk := VoxelChunk.new(Vector2i.ZERO)
    ok = ok and faces(chunk) == 0 and VoxelMesher.build_arrays(chunk).is_empty()
    chunk.blocks[VoxelChunk.index(3, 3, 3)] = VoxelChunk.STONE
    var arrays := VoxelMesher.build_arrays(chunk)
    ok = ok and faces(chunk) == 6 and (arrays[Mesh.ARRAY_INDEX] as PackedInt32Array).size() == 36
    chunk.blocks[VoxelChunk.index(4, 3, 3)] = VoxelChunk.STONE
    ok = ok and faces(chunk) == 10                        # the shared face pair disappears
    var slab := VoxelChunk.new(Vector2i.ZERO)
    for y in 4:
        for z in VoxelChunk.SIZE:
            for x in VoxelChunk.SIZE:
                slab.blocks[VoxelChunk.index(x, y, z)] = VoxelChunk.STONE
    ok = ok and faces(slab) == 256 + 256 + 4 * 16 * 4
    # Every triangle is clockwise seen from outside: its geometric normal points inwards.
    var data := VoxelMesher.build_arrays(slab)
    var verts: PackedVector3Array = data[Mesh.ARRAY_VERTEX]
    var normals: PackedVector3Array = data[Mesh.ARRAY_NORMAL]
    var indices: PackedInt32Array = data[Mesh.ARRAY_INDEX]
    for t in range(0, indices.size(), 3):
        var a := verts[indices[t]]
        var cross := (verts[indices[t + 1]] - a).cross(verts[indices[t + 2]] - a)
        ok = ok and cross.dot(normals[indices[t]]) < 0.0
    var noise := FastNoiseLite.new()
    noise.seed = 7
    var total := 0
    for i in 16:
        var c := VoxelChunk.new(Vector2i(i % 4, i / 4))
        c.fill_from_noise(noise)
        total += faces(c)
    print("seed 7 faces: %d" % total)
    ok = ok and total == {SEED_7_FACES}
    if ok:
        print("VOXELS_OK")
    quit(0 if ok else 1)
""")

    def test_world_loads_around_the_player_and_waits_for_every_task(self):
        self.run_project("""extends SceneTree

func _initialize() -> void:
    _run.call_deferred()

func _run() -> void:
    var player := Node3D.new()
    root.add_child(player)
    var world := VoxelWorld.new()
    world.player = player
    world.view_radius = 1
    world.builds_per_frame = 4
    root.add_child(world)
    for i in 200:
        await process_frame
        if world.loaded_count() == 9 and world._tasks.is_empty():
            break
    var ok := world.loaded_count() == 9 and world._tasks.is_empty() and world.get_child_count() == 9
    player.position.x = 5 * VoxelChunk.SIZE
    for i in 300:
        await process_frame
        if world._tasks.is_empty() and world._chunks.size() == 9 and world.loaded_count() == 9:
            break
    await process_frame
    var coords: Array = world._chunks.keys()
    ok = ok and world.get_child_count() == 9 and coords.all(func(c: Vector2i) -> bool: return c.x >= 4 and c.x <= 6)
    world.free()
    if ok:
        print("VOXELS_OK")
    quit(0 if ok else 1)
""")


if __name__ == "__main__":
    unittest.main()
