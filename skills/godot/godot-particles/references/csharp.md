# godot-particles in C# (Godot 4.8 .NET)

Every example from `SKILL.md` in C#, under the same headings. Read this when the project has
a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with .NET 10; run `dotnet build`
before every headless run, because Godot loads the last compiled assembly.

Contents: 1. one-shot burst · 2. pool · 3. intensity · 4. 3D emitter from code · 5. GPU to
CPU · the setup check · C# gotchas

The C# classes are `GpuParticles2D`, `GpuParticles3D`, `CpuParticles2D` and `CpuParticles3D`;
scenes keep the engine names (`type="GPUParticles2D"`). Blocks that hold only methods go
inside the node's own class.

## 1. A one-shot burst that frees itself

```csharp
using Godot;

// HitSparks.cs, on the root GPUParticles2D of hit_sparks.tscn.
// Inspector: One Shot on, Explosiveness 1, Emitting off.
public partial class HitSparks : GpuParticles2D
{
    public override void _Ready()
    {
        Finished += QueueFree;                      // fires once every particle has expired
        Restart();                                  // starts a fresh cycle and sets Emitting
    }
}
```

```csharp
using Godot;

public partial class SparkSpawner : Node2D
{
    // C# has no preload: load once, when the node is created, not on the first hit.
    private readonly PackedScene _hitSparks = GD.Load<PackedScene>("res://fx/hit_sparks.tscn");

    public void SpawnSparks(Vector2 at)
    {
        var fx = _hitSparks.Instantiate<Node2D>();
        GetTree().CurrentScene.AddChild(fx);       // not the enemy: freeing it would cut the effect
        fx.GlobalPosition = at;
    }
}
```

## 2. A small pool for frequent effects

```csharp
using System.Collections.Generic;
using Godot;

// FxPool.cs: copies of one effect scene (without the self-freeing script), reused in turn.
public partial class FxPool : Node2D
{
    [Export] public PackedScene Effect { get; set; }
    [Export] public int Size { get; set; } = 8;

    private readonly List<GpuParticles2D> _items = new();
    private int _next;

    public override void _Ready()
    {
        for (int i = 0; i < Size; i++)
        {
            var fx = Effect.Instantiate<GpuParticles2D>();
            fx.Emitting = false;
            AddChild(fx);
            _items.Add(fx);
        }
    }

    public void Play(Vector2 at)
    {
        GpuParticles2D fx = _items[_next];
        _next = (_next + 1) % _items.Count;
        fx.GlobalPosition = at;
        fx.Restart();   // clears this copy's previous burst, so size the pool for the busiest moment
    }
}
```

## 3. Change intensity without restarting

```csharp
public void SetRain(float strength) =>
    GetNode<GpuParticles2D>("Rain").AmountRatio = Mathf.Clamp(strength, 0f, 1f);  // Amount would restart it
```

## 4. A 3D emitter from code

```csharp
public static GpuParticles3D MakeDust()
{
    var process = new ParticleProcessMaterial
    {
        Direction = Vector3.Up,
        Spread = 30f,
        InitialVelocityMin = 0.5f,
        InitialVelocityMax = 1.5f,
        Gravity = new Vector3(0f, -2f, 0f),
        Color = new Color(0.8f, 0.7f, 0.6f),
    };
    var draw = new StandardMaterial3D
    {
        BillboardMode = BaseMaterial3D.BillboardModeEnum.Particles,   // face the camera, allow spin
        VertexColorUseAsAlbedo = true,                                 // without it, process.Color is ignored
        Transparency = BaseMaterial3D.TransparencyEnum.Alpha,
        ShadingMode = BaseMaterial3D.ShadingModeEnum.Unshaded,
    };
    var quad = new QuadMesh { Size = new Vector2(0.2f, 0.2f), Material = draw };
    return new GpuParticles3D { Amount = 32, Lifetime = 1.2, ProcessMaterial = process, DrawPass1 = quad };
}
```

## 5. Swap a GPU emitter for a CPU one

```csharp
public static CpuParticles2D ToCpu(GpuParticles2D gpu)
{
    var cpu = new CpuParticles2D();
    cpu.ConvertFromParticles(gpu);                  // copies the settings, not the transform or name
    cpu.Transform = gpu.Transform;
    StringName nodeName = gpu.Name;
    gpu.ReplaceBy(cpu, true);                       // same parent, index, children and groups
    cpu.Name = nodeName;                            // only free once gpu has left the tree
    gpu.QueueFree();
    return cpu;
}
```

## The setup check

`assets/check_particles.gd` stays GDScript and runs unchanged in a C# project after
`dotnet build`. It reads engine node types and materials, so emitters with C# scripts
attached are checked the same way.

## C# gotchas

- **`GPUParticles2D` is not found (CS0246)** → the C# classes PascalCase the acronym:
  `GpuParticles2D`, `CpuParticles3D`. Scene files keep the engine name.
- **`FindChildren("*", "GpuParticles2D")` returns nothing** → the type filter is an engine
  class name, compared like `IsClass()`. Pass `"GPUParticles2D"`, or filter the results
  with `is GpuParticles2D`.
- **`InvalidCastException` in the pool's `_Ready()`** → the effect scene's root is no longer a
  `GPUParticles2D` (it was converted to `CPUParticles2D` with Pattern 5).
  `Instantiate<GpuParticles2D>()` casts and throws; GDScript's `as` would give null. Keep one
  node type per pool, or use `InstantiateOrNull<T>()` and report the scene.
