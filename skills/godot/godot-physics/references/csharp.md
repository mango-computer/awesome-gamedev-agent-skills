# godot-physics in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/bodies-and-queries.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly. The `[layer_names]` section of `project.godot` is the same in both languages.

Contents: 1. RigidBody impulse and teleport · 2. one-shot ray · 3. headless Area test ·
layer and mask helpers · RigidBody control · space-state queries · RayCast node names ·
C# gotchas (with an Area signal handler)

## 1. RigidBody: impulse, force, and a safe teleport

```csharp
using Godot;

public partial class Crate : RigidBody3D
{
    private Transform3D? _teleportTo;                  // null: no teleport waiting

    public void Push(Vector3 direction) => ApplyCentralImpulse(direction * 8.0f);   // one-off velocity change

    public void Teleport(Transform3D to) => _teleportTo = to;   // applied inside the solver step

    public override void _IntegrateForces(PhysicsDirectBodyState3D state)
    {
        if (_teleportTo is not Transform3D to)
            return;
        state.Transform = to;
        state.LinearVelocity = Vector3.Zero;
        state.AngularVelocity = Vector3.Zero;
        _teleportTo = null;
    }
}
```

## 2. One-shot ray that skips the caster

A method on a `CollisionObject2D` (a `CharacterBody2D` here), because it excludes its own RID:

```csharp
public Godot.Collections.Dictionary GroundUnder(Vector2 from)
{
    PhysicsDirectSpaceState2D space = GetWorld2D().DirectSpaceState;
    var query = PhysicsRayQueryParameters2D.Create(from, from + new Vector2(0, 64));
    query.CollisionMask = 0b10;                        // layer 2 only ("walls")
    query.Exclude = new Godot.Collections.Array<Rid> { GetRid() };   // RIDs, not nodes
    return space.IntersectRay(query);                  // empty on a miss
}
```

The keys are the engine's: `hit.Count == 0` is a miss, then `(Vector2)hit["position"]`,
`(Vector2)hit["normal"]` and `hit["collider"].As<Node2D>()`. Call it from `_PhysicsProcess`.

## 3. Headless test that an Area sees a body

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` to `res://tests/`, build, then run
`godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter PhysicsTests`.

```csharp
using System.Threading.Tasks;
using Godot;

public class PhysicsTests
{
    [GodotTest]
    public static async Task HurtboxSeesPlayer(TestContext t)
    {
        Node level = t.Load<PackedScene>("res://levels/test_arena.tscn").Instantiate();
        t.Scratch.AddChild(level);
        await t.PhysicsFrames(3);                      // overlap lists update once per step
        var hurtbox = level.GetNode<Area2D>("Hurtbox");
        var player = level.GetNode<Node2D>("Player");
        t.Check(hurtbox.OverlapsBody(player), "hurtbox sees player");
    }
}
```

## Collision layer/mask helpers

```csharp
SetCollisionLayerValue(bit, enabled);   // 1-based bit (matches the editor checkboxes)
SetCollisionMaskValue(bit, enabled);
bool onLayer = GetCollisionLayerValue(bit);
CollisionLayer = 0b0101;                // raw bitmask (advanced); the property is a uint
CollisionMask = 1u << (bit - 1);        // bit n as a mask: shift an unsigned 1
```

## RigidBody control

```csharp
ApplyCentralImpulse(v);      // instant velocity change at the centre of mass
ApplyImpulse(v, pos);        // impulse at an offset: adds spin
ApplyCentralForce(v);        // continuous force (apply it every _PhysicsProcess)
ApplyTorqueImpulse(t);       // instant angular change
LinearVelocity = v;          // direct set (use sparingly)
Freeze = true;               // stop simulating; FreezeMode = FreezeModeEnum.Kinematic or Static
GravityScale = 0f;           // no gravity for this body
```

Full control through `_IntegrateForces`:

```csharp
public override void _IntegrateForces(PhysicsDirectBodyState3D state)
{
    state.LinearVelocity = state.LinearVelocity.LimitLength(MaxSpeed);
    // Teleport safely: state.Transform = newTransform; state.LinearVelocity = Vector3.Zero;
}
```

`body_entered` on a RigidBody needs `ContactMonitor = true` and `MaxContactsReported > 0`.

## Space-state queries (code-driven, no node)

```csharp
PhysicsDirectSpaceState3D space = GetWorld3D().DirectSpaceState;

// Ray
var rq = PhysicsRayQueryParameters3D.Create(from, to);
rq.CollisionMask = 0b0010;
rq.Exclude = new Godot.Collections.Array<Rid> { GetRid() };
Godot.Collections.Dictionary hit = space.IntersectRay(rq);   // position, normal, collider, collider_id, rid, shape, face_index

// Shape overlap ("what is inside this sphere?")
var sq = new PhysicsShapeQueryParameters3D
{
    Shape = new SphereShape3D { Radius = 2f },
    Transform = new Transform3D(Basis.Identity, GlobalPosition),
};
Godot.Collections.Array<Godot.Collections.Dictionary> hits = space.IntersectShape(sq, 32);   // collider, rid, shape
```

## RayCast node tips

The node's C# members: `TargetPosition`, `Enabled`, `IsColliding()`, `GetCollider()`,
`GetCollisionPoint()`, `GetCollisionNormal()`, `CollideWithAreas`, `CollideWithBodies`,
`ForceRaycastUpdate()`, `AddException(node)` and `AddExceptionRid(rid)`.

## C# gotchas

- **`CollisionMask = 1 << (bit - 1);` does not compile (CS0266)** → layers and masks are
  `uint`. Shift an unsigned one (`1u << (bit - 1)`); a constant such as `0b10` converts alone.
- **`query.Exclude.Add(GetRid())` compiles, but the ray still hits the caster** → the
  property returns a copy of the array. Assign a whole array: `query.Exclude = new() { ... }`.
- **`hit["Position"]` throws `KeyNotFoundException`** → result dictionaries use the engine's
  snake_case keys. Read `hit["position"]`, and check `hit.Count` first: a miss is empty.
- **Turning an Area off from its own signal: `SetDeferred("Monitoring", false)` does nothing,
  with no error** → deferred calls and `Set()` take the engine's property name, and a
  PascalCase string names no property. Use the generated constant:

```csharp
using Godot;

/// <summary>Reports the first body that enters, then stops looking.</summary>
public partial class Hurtbox : Area2D
{
    [Signal] public delegate void HitEventHandler(Node2D body);

    public override void _Ready() => BodyEntered += OnBodyEntered;

    private void OnBodyEntered(Node2D body)
    {
        EmitSignal(SignalName.Hit, body);
        // Monitoring cannot change during the in/out signal: defer it, by the constant's name.
        SetDeferred(Area2D.PropertyName.Monitoring, false);
    }
}
```
