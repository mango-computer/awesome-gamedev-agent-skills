# Voxel terrain in chunks (Godot 4.8)

Depth companion to `procedural-gen` for block worlds: terrain stored as blocks, drawn as one
mesh per chunk, loaded around the player on worker threads. GDScript here; the same code in C#
is in `references/csharp.md` under the same headings. Measured on Godot 4.8 (see "What it
costs").

Contents: why chunks · chunk data · face-culled mesh · loading around the player on worker
threads · what it costs · gotchas

## Why chunks

Generating and drawing a whole block world at once stalls even a small map: every block is
data, every visible face is geometry, and all of it happens on one frame. Split the world into
columns (16 x 64 x 16 blocks here) and treat each as a unit:

- **Data and mesh are separate steps.** The chunk is a byte per block; the mesher turns it into
  arrays. Both are plain data work, testable without a scene and safe on a worker thread.
- **Only nearby chunks exist.** Load the ones within a radius of the player, free the ones that
  fall out of it, and keep one ring of slack so walking along a border does not reload chunks.
- **Only faces that touch air are drawn.** A face between two solid blocks can never be seen.
- **Workers build, the main thread attaches.** The scene tree is not thread-safe; mesh arrays
  and resources may be built on another thread and handed to the main thread.

## Chunk data

```gdscript
# voxel_chunk.gd: the blocks of one 16 x 64 x 16 column of the world, as bytes.
class_name VoxelChunk
extends RefCounted

const SIZE := 16          # blocks along x and z
const HEIGHT := 64        # blocks along y
const AIR := 0
const STONE := 1
const GRASS := 2

var coord: Vector2i       # chunk position in chunk units
var blocks := PackedByteArray()

func _init(chunk_coord: Vector2i) -> void:
    coord = chunk_coord
    blocks.resize(SIZE * HEIGHT * SIZE)   # zero-filled: all air

static func index(x: int, y: int, z: int) -> int:
    return x + SIZE * (z + SIZE * y)

## Block at local coordinates; anything outside this chunk counts as air.
func get_block(x: int, y: int, z: int) -> int:
    if x < 0 or x >= SIZE or z < 0 or z >= SIZE or y < 0 or y >= HEIGHT:
        return AIR
    return blocks[index(x, y, z)]

func fill_from_noise(noise: FastNoiseLite) -> void:
    for x in SIZE:
        for z in SIZE:
            var n := noise.get_noise_2d(coord.x * SIZE + x, coord.y * SIZE + z)   # about -1..1
            var top := clampi(int((n + 1.0) * 0.5 * (HEIGHT - 8)) + 4, 1, HEIGHT)
            for y in top:
                blocks[index(x, y, z)] = GRASS if y == top - 1 else STONE
```

## Face-culled mesh

```gdscript
# voxel_mesher.gd: one ArrayMesh surface per chunk, with only the faces that touch air.
class_name VoxelMesher
extends RefCounted

# Per face: the neighbour to test, then the four corners, counter-clockwise seen from outside.
const FACES := [
    [Vector3i(1, 0, 0), [Vector3(1, 0, 1), Vector3(1, 0, 0), Vector3(1, 1, 0), Vector3(1, 1, 1)]],
    [Vector3i(-1, 0, 0), [Vector3(0, 0, 0), Vector3(0, 0, 1), Vector3(0, 1, 1), Vector3(0, 1, 0)]],
    [Vector3i(0, 1, 0), [Vector3(0, 1, 1), Vector3(1, 1, 1), Vector3(1, 1, 0), Vector3(0, 1, 0)]],
    [Vector3i(0, -1, 0), [Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(1, 0, 1), Vector3(0, 0, 1)]],
    [Vector3i(0, 0, 1), [Vector3(0, 0, 1), Vector3(1, 0, 1), Vector3(1, 1, 1), Vector3(0, 1, 1)]],
    [Vector3i(0, 0, -1), [Vector3(1, 0, 0), Vector3(0, 0, 0), Vector3(0, 1, 0), Vector3(1, 1, 0)]],
]
const TILES := 4.0        # texture atlas: one column per block type

## Mesh arrays for add_surface_from_arrays(), or [] when the chunk has no visible face.
## Pure data work, so it may run on a worker thread.
static func build_arrays(chunk: VoxelChunk) -> Array:
    var verts := PackedVector3Array()
    var normals := PackedVector3Array()
    var uvs := PackedVector2Array()
    var indices := PackedInt32Array()
    for y in VoxelChunk.HEIGHT:
        for z in VoxelChunk.SIZE:
            for x in VoxelChunk.SIZE:
                var block := chunk.blocks[VoxelChunk.index(x, y, z)]
                if block == VoxelChunk.AIR:
                    continue
                var u := (block - 1) / TILES
                for face: Array in FACES:
                    var n: Vector3i = face[0]
                    if chunk.get_block(x + n.x, y + n.y, z + n.z) != VoxelChunk.AIR:
                        continue                          # a solid neighbour hides this face
                    var start := verts.size()
                    for corner: Vector3 in face[1]:
                        verts.append(Vector3(x, y, z) + corner)
                        normals.append(Vector3(n))
                    uvs.append(Vector2(u, 1.0))
                    uvs.append(Vector2(u + 1.0 / TILES, 1.0))
                    uvs.append(Vector2(u + 1.0 / TILES, 0.0))
                    uvs.append(Vector2(u, 0.0))
                    # Godot draws clockwise triangles as front faces: reverse the corner order.
                    for i in [0, 2, 1, 0, 3, 2]:
                        indices.append(start + i)
    if verts.is_empty():
        return []
    var arrays := []
    arrays.resize(Mesh.ARRAY_MAX)
    arrays[Mesh.ARRAY_VERTEX] = verts
    arrays[Mesh.ARRAY_NORMAL] = normals
    arrays[Mesh.ARRAY_TEX_UV] = uvs
    arrays[Mesh.ARRAY_INDEX] = indices
    return arrays
```

## Loading around the player on worker threads

```gdscript
# voxel_world.gd: keeps the chunks around `player` loaded. Workers build the mesh arrays;
# the main thread, the only one allowed to touch the scene tree, turns them into nodes.
class_name VoxelWorld
extends Node3D

@export var player: Node3D
@export var view_radius := 4            # chunks kept around the player in each direction
@export var builds_per_frame := 2       # meshes turned into nodes per frame, to avoid hitches
@export var material: Material
@export var world_seed := 1

var _chunks := {}                       # Vector2i -> MeshInstance3D, or null while building
var _tasks := {}                        # Vector2i -> WorkerThreadPool task id
var _finished: Array = []               # [coord, arrays] handed over by workers
var _mutex := Mutex.new()

func _process(_delta: float) -> void:
    var center := Vector2i(floori(player.global_position.x / VoxelChunk.SIZE),
            floori(player.global_position.z / VoxelChunk.SIZE))
    for dx in range(-view_radius, view_radius + 1):
        for dz in range(-view_radius, view_radius + 1):
            var coord := center + Vector2i(dx, dz)
            if not _chunks.has(coord):
                _chunks[coord] = null
                _tasks[coord] = WorkerThreadPool.add_task(_build.bind(coord))
    for coord: Vector2i in _chunks.keys():
        var far := maxi(absi(coord.x - center.x), absi(coord.y - center.y)) > view_radius + 1
        if far and not _tasks.has(coord):          # one ring of slack stops load/unload flicker
            if _chunks[coord] != null:
                _chunks[coord].queue_free()
            _chunks.erase(coord)
    _mutex.lock()
    var batch := _finished.slice(0, builds_per_frame)
    _finished = _finished.slice(builds_per_frame)
    _mutex.unlock()
    for item: Array in batch:
        var coord: Vector2i = item[0]
        WorkerThreadPool.wait_for_task_completion(_tasks[coord])   # already done; frees the task
        _tasks.erase(coord)
        if not _chunks.has(coord) or item[1].is_empty():
            continue                                # unloaded while building, or all air
        var mesh := ArrayMesh.new()
        mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, item[1])
        mesh.surface_set_material(0, material)
        var instance := MeshInstance3D.new()
        instance.mesh = mesh
        instance.position = Vector3(coord.x * VoxelChunk.SIZE, 0, coord.y * VoxelChunk.SIZE)
        add_child(instance)
        _chunks[coord] = instance

## Runs on a worker thread: data only, no nodes. Its own noise object, so no shared resource.
func _build(coord: Vector2i) -> void:
    var noise := FastNoiseLite.new()
    noise.seed = world_seed
    var chunk := VoxelChunk.new(coord)
    chunk.fill_from_noise(noise)
    var arrays := VoxelMesher.build_arrays(chunk)
    _mutex.lock()
    _finished.append([coord, arrays])
    _mutex.unlock()

func _exit_tree() -> void:
    for id: int in _tasks.values():
        WorkerThreadPool.wait_for_task_completion(id)   # every task must be waited for
    _tasks.clear()

func loaded_count() -> int:
    return _chunks.values().filter(func(c: Variant) -> bool: return c != null).size()
```

## What it costs

Measured headless on Godot 4.8 (.NET editor, .NET 10) on one development PC, building 16
chunks of 16 x 64 x 16 from `FastNoiseLite` with seed 7. Absolute times depend on the machine;
the ratios are the point.

| Step | Result |
|---|---|
| Faces without culling | 834,168 (139,028 blocks x 6) |
| Faces with culling | 46,602, about 94 % fewer |
| Data + mesh arrays, typed GDScript | about 24 ms per chunk |
| Same algorithm in C# (warm) | about 1.2 ms per chunk (1.6 ms on the first run, JIT) |
| `SurfaceTool` instead of arrays, GDScript | about the same as arrays: the loop dominates |

So for this kind of tight per-block loop, C# was roughly 15-20 times faster: one order of
magnitude, not several. In GDScript, keep the per-chunk work on workers and the per-frame
`builds_per_frame` low; when a profile shows the mesher or the noise fill on top, move those
two classes to C# and keep the rest in either language. Greedy meshing (merging coplanar faces
of the same block type into larger quads) cuts the face count further; see Mikola Lysenko's
[Meshing in a Minecraft Game](https://0fps.net/2012/06/30/meshing-in-a-minecraft-game/).

## Gotchas

- **Every cube is inside out** → the triangles are counter-clockwise. Godot draws clockwise
  triangles as front faces; emit each quad's corners in reverse, as `build_arrays()` does.
- **`add_child()` from a worker errors or crashes at random** → the scene tree is not
  thread-safe. Build arrays (or whole detached nodes) on the worker and attach them on the main
  thread, or with `call_deferred()`.
- **Memory or handles grow while the player walks** → `WorkerThreadPool` tasks that are never
  waited for keep their resources. Call `wait_for_task_completion()` once per task, as the world
  does when it picks up a finished build and in `_exit_tree()`.
- **Hidden faces still drawn along chunk borders** → `get_block()` treats everything outside the
  chunk as air, so the walls between two solid chunks are meshed. Give the mesher read access to
  the neighbours' data and rebuild a neighbour when a border block changes.
- **Breaking one block stalls the game** → the whole chunk is rebuilt on the main thread.
  Rebuild only that chunk, and its neighbour when the block is on a border, on a worker.
- **Two tasks fight over one `FastNoiseLite`** → the docs allow handing a resource between
  threads but not modifying one from several. A noise object per task with the same seed and
  settings sidesteps it and gives the same values.
