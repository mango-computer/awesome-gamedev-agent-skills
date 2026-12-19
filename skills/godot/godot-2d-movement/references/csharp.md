# godot-2d-movement in C# (Godot 4.8 .NET)

Every controller from `SKILL.md` and `references/controller-recipes.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly.

Contents: 1. platformer · 2. top-down · 3. what the body touched · the behaviour test ·
moving platforms · move_and_collide() · acceleration and friction · a swappable brain ·
CharacterBody2D properties · C# gotchas

## 1. Platformer controller

```csharp
using Godot;

public partial class PlatformerController : CharacterBody2D
{
    [Export] public float Speed { get; set; } = 200f;
    [Export] public float JumpVelocity { get; set; } = -400f;

    public override void _PhysicsProcess(double delta)
    {
        Vector2 velocity = Velocity;                   // a copy: change it, then assign it back
        if (!IsOnFloor())
            velocity += GetGravity() * (float)delta;   // project gravity plus any Area2D override

        if (Input.IsActionJustPressed("jump") && IsOnFloor())
            velocity.Y = JumpVelocity;

        float dir = Input.GetAxis("move_left", "move_right");
        if (dir != 0f)
            velocity.X = dir * Speed;
        else
            velocity.X = Mathf.MoveToward(velocity.X, 0f, Speed);   // stops within one tick

        Velocity = velocity;
        MoveAndSlide();
    }
}
```

For a tunable fall speed, replace `GetGravity()` with an exported `new Vector2(0, Gravity)`.
For weight, ramp with `Mathf.MoveToward(velocity.X, dir * Speed, Accel * (float)delta)`, as in
"Acceleration and friction" below.

## 2. Top-down 8-direction movement

```csharp
using Godot;

public partial class TopDownController : CharacterBody2D
{
    [Export] public float Speed { get; set; } = 220f;

    public override void _Ready() => MotionMode = MotionModeEnum.Floating;

    public override void _PhysicsProcess(double delta)
    {
        // GetVector applies the action deadzones and caps the length at 1.
        Velocity = Input.GetVector("move_left", "move_right", "move_up", "move_down") * Speed;
        MoveAndSlide();
    }
}
```

## 3. React to what the body touched

```csharp
public override void _PhysicsProcess(double delta)
{
    // ... set Velocity ...
    MoveAndSlide();
    for (int i = 0; i < GetSlideCollisionCount(); i++)
    {
        // GetCollider() is a GodotObject: test the type before calling Node members.
        if (GetSlideCollision(i).GetCollider() is Node other && other.IsInGroup("enemies"))
            TakeDamage(1);
    }
}
```

## The behaviour test (workflow step 6)

`assets/test_character_controller.gd` stays GDScript and runs unchanged on a C# player: it
reads only engine properties (`velocity`, `motion_mode`, `collision_mask`). Build first, then
run it exactly as in `SKILL.md`:

```bash
dotnet build
godot --headless --path . --script res://tests/test_character_controller.gd -- res://player.tscn
```

## Moving platforms

```csharp
using Godot;

public partial class MovingPlatform : AnimatableBody2D
{
    [Export] public Vector2 Travel { get; set; } = new(160, 0);
    [Export] public double Seconds { get; set; } = 2.0;

    public override void _Ready()
    {
        Tween tween = CreateTween().SetLoops().SetProcessMode(Tween.TweenProcessMode.Physics);
        // The property path is the engine's name ("position"), not the C# one.
        tween.TweenProperty(this, "position", Position + Travel, Seconds).SetTrans(Tween.TransitionType.Sine);
        tween.TweenProperty(this, "position", Position, Seconds).SetTrans(Tween.TransitionType.Sine);
    }
}
```

The rider needs nothing extra: `MoveAndSlide()` carries it. The C# names of the carry settings
are `PlatformFloorLayers` and `PlatformOnLeave` (`PlatformOnLeaveEnum.AddVelocity`,
`AddUpwardVelocity`, `DoNothing`). For an `AnimationPlayer`, set
`CallbackModeProcess = AnimationMixer.AnimationCallbackModeProcess.Physics`.

## move_and_collide(): manual collision response

```csharp
public override void _PhysicsProcess(double delta)
{
    KinematicCollision2D collision = MoveAndCollide(Velocity * (float)delta);   // per-frame motion
    if (collision != null)
        Velocity = Velocity.Bounce(collision.GetNormal());
}
```

`MoveAndCollide(motion, testOnly: true)` only tests the move.

## Acceleration and friction

```csharp
[Export] public float Accel { get; set; } = 1500f;
[Export] public float Friction { get; set; } = 1800f;

public override void _PhysicsProcess(double delta)
{
    float dir = Input.GetAxis("move_left", "move_right");
    float target = dir * Speed;
    float rate = dir != 0f ? Accel : Friction;
    Velocity = Velocity with { X = Mathf.MoveToward(Velocity.X, target, rate * (float)delta) };
    MoveAndSlide();
}
```

## Input from a swappable brain

```csharp
using Godot;

/// <summary>The base answers "stand still".</summary>
public partial class Brain : Node
{
    public virtual float MoveAxis() => 0f;

    public virtual bool WantsJump() => false;
}
```

```csharp
using Godot;

public partial class PlayerBrain : Brain
{
    public override float MoveAxis() => Input.GetAxis("move_left", "move_right");

    public override bool WantsJump() => Input.IsActionJustPressed("jump");
}
```

```csharp
using Godot;

/// <summary>Walks toward the target and jumps when blocked.</summary>
public partial class ChaseBrain : Brain
{
    [Export] public Node2D Target { get; set; }

    public override float MoveAxis()
    {
        if (Target == null || GetParent() is not CharacterBody2D body)
            return 0f;
        return Mathf.Sign(Target.GlobalPosition.X - body.GlobalPosition.X);
    }

    public override bool WantsJump() =>
        GetParent() is CharacterBody2D body && body.IsOnWall() && body.IsOnFloor();
}
```

In the controller, export the brain and ask it each tick: `[Export] public Brain Brain { get;
set; }`, then `float dir = Brain.MoveAxis();` and `if (Brain.WantsJump() && IsOnFloor())` in
place of the `Input` calls in Pattern 1.

## CharacterBody2D properties worth knowing

The table in the recipes reference applies as is; the C# names are `UpDirection`,
`FloorMaxAngle`, `FloorSnapLength`, `FloorStopOnSlope`, `FloorConstantSpeed`, `MaxSlides`,
`SafeMargin` and `SlideOnCeiling`. Angles are radians (`Mathf.DegToRad(50f)`).

## C# gotchas

- **`Velocity.Y = JumpVelocity;` does not compile (CS1612)** → `Velocity` is a property that
  returns a copy of the struct. Copy it to a local, change the local and assign it back, or
  write `Velocity = Velocity with { Y = JumpVelocity };`.
- **`Velocity += GetGravity() * delta;` does not compile (CS0019)** → `delta` is a `double`
  and `Vector2` only multiplies by `float`. Cast once: `(float)delta`.
- **`TweenProperty(this, PropertyName.Position, ...)` does not compile (CS1503)** → the
  property path is a `NodePath`, and a `StringName` does not convert to one. Pass the engine
  name `"position"`; `"Position"` compiles but logs `The tweened property "Position" does not
  exist` and the platform never moves.
- **`GetCollider().IsInGroup("enemies")` does not compile (CS1061)** → `GetCollider()`
  returns a `GodotObject`. Match the type first: `GetCollider() is Node other && ...`.
- **The behaviour test fails every check on a C# player and logs `Cannot instantiate C#
  script because the associated class could not be found`** → the script was added or renamed
  since the last `dotnet build`, so the body loads without its controller. Build, then rerun.
