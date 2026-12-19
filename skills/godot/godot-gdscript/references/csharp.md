# GDScript patterns in C# (Godot 4.8 .NET)

The C# idiom for every pattern in `SKILL.md` and `references/annotations-and-typing.md`, under
the same headings. Read this when the project has a `.csproj` next to `project.godot`. Targets
Godot 4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot loads
the last compiled assembly and never compiles C# itself.

Contents: checking that scripts compile · 1. typed node script · 2. Variant values ·
3. coroutines · common export annotations · Inspector tooltips · other annotations · editor
previews with [Tool] · static typing details · lifecycle callbacks · idioms · C# gotchas

## Checking that scripts compile

`assets/check_scripts_compile.gd` only loads `.gd` files. In a .NET project the compile check
for C# is the build itself: `dotnet build` exits 1 and prints each problem as
`File.cs(line,col): error CS0103: ...` (`GD0xxx` codes come from Godot's source generators).
Fix the first error first. The GDScript check still runs unchanged on the project's `.gd`
files once the build has succeeded.

## 1. A typed node script

```csharp
using Godot;

[GlobalClass]   // the class_name equivalent: listed in the Create Node dialog
public partial class Spinner : Node2D
{
    // Turn rate. The unit lives in the hint: C# comments never reach the Inspector.
    [Export(PropertyHint.Range, "0,720,1,suffix:°/s")] public float SpeedDeg { get; set; } = 90f;
    [Export(PropertyHint.Range, "0,10,0.5")] public float Wobble { get; set; } = 2f;

    private Sprite2D _sprite;   // no @onready: look children up in _Ready()

    public override void _Ready()
    {
        _sprite = GetNode<Sprite2D>("Sprite2D");
        _sprite.Modulate = Colors.Aqua;
    }

    public override void _Process(double delta)
    {
        RotationDegrees += SpeedDeg * (float)delta;
    }
}
```

Every Godot class is `partial` and lives in a file named exactly like the class.

## 2. Typing values that come back as Variant

```csharp
using Godot;
using Godot.Collections;

public partial class Scoreboard : Node
{
    private readonly Dictionary<string, int> _scores = new();   // typed: values come back as int

    public void SetScore(string name, int points) => _scores[name] = points;

    public int Best(string name) => _scores.TryGetValue(name, out int s) ? s : 0;

    public string LabelText()
    {
        var label = GetNodeOrNull<Label>("UI/Score");   // null when missing or not a Label
        return label != null ? label.Text : "";
    }

    // Get(), Call(), GetMeta() and untyped collections hand back a Variant: convert it.
    public float SpeedOf(GodotObject thing) => thing.Get("speed").AsSingle();
}
```

`GetNode<T>()` throws `InvalidCastException` when the node is not a `T`; use it for nodes that
must exist. `variant.As<Node2D>()` also throws on the wrong type, while `AsInt32()` on a
string or an empty Variant quietly returns `0`.

## 3. A coroutine that survives its node being freed

```csharp
using Godot;

public partial class Flasher : Node2D
{
    public async void Flash()
    {
        Modulate = Colors.Red;
        await ToSignal(GetTree().CreateTimer(0.2), SceneTreeTimer.SignalName.Timeout);
        // ToSignal() ties the wait to this node, so freeing it cancels the rest. An await that
        // is not tied to it (Task.Delay, another object's ToSignal) resumes on a freed node.
        if (!IsInstanceValid(this) || !IsInsideTree())
            return;   // freed or removed while we waited
        Modulate = Colors.White;
    }
}
```

`async void` suits a fire-and-forget effect: an exception inside it is logged as `ERROR:`.
Return `Task` when a caller awaits the result.

## Common export annotations

```csharp
using Godot;

public partial class ExportShowcase : Node
{
    [Export] public string Title { get; set; } = "Level 1";
    [Export] public bool Enabled { get; set; } = true;
    [Export(PropertyHint.Range, "0,100,1")] public int Percent { get; set; } = 50;   // min, max, step
    [Export(PropertyHint.Range, "0,1,0.01,or_greater")] public float Gain { get; set; } = 1f;
    [Export(PropertyHint.Range, "0,600,10,suffix:px/s")] public float Speed { get; set; } = 200f;
    [Export(PropertyHint.Range, "-180,180,1,radians_as_degrees")] public float Aim { get; set; }
    [Export(PropertyHint.Enum, "Idle,Walk,Run")] public int State { get; set; }   // int-backed dropdown
    [Export(PropertyHint.Enum, "Sword,Bow")] public string Weapon { get; set; } = "";
    [Export(PropertyHint.Flags, "Fire,Water,Earth")] public int Resist { get; set; }   // bitmask
    [Export(PropertyHint.File, "*.json")] public string DataPath { get; set; } = "";
    [Export(PropertyHint.Dir)] public string Folder { get; set; } = "";
    [Export(PropertyHint.MultilineText)] public string Description { get; set; } = "";
    [Export(PropertyHint.ColorNoAlpha)] public Color Tint { get; set; }
    [Export(PropertyHint.NodePathValidTypes, "Camera2D")] public NodePath CamPath { get; set; }

    [ExportGroup("Movement")]   // applies to the exports below it
    [Export] public float WalkSpeed { get; set; } = 200f;

    [ExportSubgroup("Air")]
    [Export] public float AirControl { get; set; } = 0.4f;
}
```

The hint strings are the ones the GDScript annotations produce, so the Inspector looks the
same. An exported C# `enum` property becomes a dropdown by itself, and a `[Flags]` enum a
bitmask. Export a node type (`[Export] public Camera2D Cam { get; set; }`) instead of a
`NodePath` when the code only needs the node. `[ExportCategory("Name")]` is the category
attribute; the other `PropertyHint` values cover the remaining `@export_*` variants.

Typed arrays of resources use `Godot.Collections.Array<T>`; a `List<T>` cannot be exported:

```csharp
[Export] public Godot.Collections.Array<PackedScene> Waves { get; set; } = new();
[Export] public Godot.Collections.Array<ItemResource> Loot { get; set; } = new();
```

## Inspector tooltips

Godot 4.8 reads no documentation from C# scripts (`CSharpScript` returns none), so a `///`
comment helps the IDE but gives no Inspector tooltip and no help page. Put the unit in the
hint and the meaning in the name:

```csharp
/// <summary>Seconds the enemy waits at each patrol point before walking on.</summary>
[Export(PropertyHint.Range, "0,10,0.1,suffix:s")] public float PatrolPause { get; set; } = 1.5f;
```

## Other annotations

| GDScript | C# |
|---|---|
| `@onready var x = $Child` | a field assigned in `_Ready()` |
| `@tool` | `[Tool]` on the class; guard with `Engine.IsEditorHint()` |
| `class_name` + `@icon("res://icon.svg")` | `[GlobalClass]` + `[Icon("res://icon.svg")]` |
| `@rpc("any_peer", "call_local", "reliable")` | `[Rpc(MultiplayerApi.RpcMode.AnyPeer, CallLocal = true, TransferMode = MultiplayerPeer.TransferModeEnum.Reliable)]` |
| `@warning_ignore("unused_variable")` | `#pragma warning disable CS0168` (C# compiler warnings) |
| `@export_tool_button("Rebuild")` | `[ExportToolButton("Rebuild")]` on a `Callable` property, class `[Tool]` |
| `@export_storage` | no attribute in 4.8 |
| `@static_unload` | none: statics reset when the assembly reloads |
| `@abstract` class or method | the C# `abstract` keyword |

```csharp
using Godot;

[Tool]
[GlobalClass]
[Icon("res://icon.svg")]
public partial class Turret : Node2D
{
    [ExportToolButton("Rebuild")]
    public Callable RebuildButton => Callable.From(Rebuild);   // a button in the Inspector

    public int Rebuilds { get; private set; }

    public void Rebuild() => Rebuilds++;

    [Rpc(MultiplayerApi.RpcMode.AnyPeer, CallLocal = true, TransferMode = MultiplayerPeer.TransferModeEnum.Reliable)]
    public void Fire(Vector2 direction)
    {
        Rotation = direction.Angle();
    }
}
```

## Editor previews with @tool

```csharp
using Godot;

[Tool]
public partial class JumpArcPreview : Node2D
{
    private float _jumpVelocity = -400f;
    private float _gravity = 980f;
    private float _runSpeed = 200f;

    [Export] public float JumpVelocity { get => _jumpVelocity; set { _jumpVelocity = value; QueueRedraw(); } }
    [Export] public float Gravity { get => _gravity; set { _gravity = value; QueueRedraw(); } }
    [Export] public float RunSpeed { get => _runSpeed; set { _runSpeed = value; QueueRedraw(); } }

    public override void _Draw()
    {
        Vector2[] points = ArcPoints(JumpVelocity, Gravity, RunSpeed);
        if (Engine.IsEditorHint() && points.Length > 1)   // editor-only, and only an upward jump
            DrawPolyline(points, Colors.Yellow, 2f);
    }

    // The arc as 31 points from take-off to landing; empty unless the jump goes up.
    public static Vector2[] ArcPoints(float jumpVelocity, float gravity, float runSpeed)
    {
        if (gravity <= 0f || jumpVelocity >= 0f)
            return [];
        float airTime = -2f * jumpVelocity / gravity;
        var points = new Vector2[31];
        for (int i = 0; i < points.Length; i++)
        {
            float t = airTime * i / 30f;
            points[i] = new Vector2(runSpeed * t, jumpVelocity * t + 0.5f * gravity * t * t);
        }
        return points;
    }
}
```

The editor runs the last build: after changing a `[Tool]` class, build (the editor's Build
button or `dotnet build`) before expecting the preview to change. A pure static helper such
as `ArcPoints` can be tested without the editor.

## Static typing details

```csharp
using Godot;
using Godot.Collections;

public partial class TypingExamples : Node
{
    private int _a = 3;                                   // every C# member is typed
    private float _c;                                     // defaults to 0
    private Array<Node2D> _nodes = new();                 // typed Godot array
    private Dictionary<string, int> _scores = new();      // typed Godot dictionary
    private Dictionary _anyData = new();                  // untyped: Variant keys and values

    public int Doubled()
    {
        var b = _a * 2;          // var infers int at compile time; it is never Variant
        return b;
    }

    public static int ClampHp(int hp) => Mathf.Clamp(hp, 0, 100);   // overloads keep the type

    public int BestScore(string name) => _scores.TryGetValue(name, out int s) ? s : 0;

    public int Hp() => _anyData.TryGetValue("hp", out Variant hp) ? hp.AsInt32() : 0;
}
```

The compiler rejects a wrong element type (`_nodes.Add(new Node())` does not build).
`Godot.Collections` types cross into the engine (exports, signals, `Variant`);
`System.Collections.Generic` ones are faster for data only C# reads.

## Lifecycle callbacks (order)

| GDScript | C# |
|---|---|
| `_init()` | the constructor; it must take no parameters, and runs with no tree or children |
| `_enter_tree()`, `_ready()`, `_exit_tree()` | `_EnterTree()`, `_Ready()`, `_ExitTree()` |
| `_physics_process(delta)`, `_process(delta)` | `_PhysicsProcess(double delta)`, `_Process(double delta)` |
| `_notification(what)` | `_Notification(int what)` with constants such as `NotificationWMCloseRequest` |

The order is the same as in GDScript; all of them are `public override`.

## Idioms

- `IsInstanceValid(node)` before touching a node that may have been freed; `QueueFree()`
  over `Free()` during a frame.
- A `switch` statement or expression with patterns replaces `match`.
- `$"{name} scored {score}"` replaces `"%s scored %d" % [...]`.
- `System.Diagnostics.Debug.Assert(cond, "msg")` is left out of release exports, but a
  failure only logs and carries on (see C# gotchas).

## C# gotchas

- **`error GD0001: Missing partial modifier`** → every class deriving from `GodotObject` must
  be `partial`, because Godot's source generators add the other half.
- **`Cannot instantiate C# script because the associated class could not be found`** and the
  node runs as a plain `Node` → the class name differs from the file name (case-sensitive),
  or the class was added after the last build.
- **`MissingMemberException: ... does not define a parameterless constructor`** → Godot
  creates nodes and resources through a parameterless constructor. Keep one, and pass setup
  values through properties.
- **`error CS0236` on `private Sprite2D _s = GetNode<Sprite2D>("S");`** → a field
  initializer cannot call instance methods, and a constructor runs before the node has
  children. Assign node references in `_Ready()`.
- **`error CS0115: '_Process(float)': no suitable method found to override`** after porting
  3.x code → 4.x passes `double delta`. Cast to `float` where a `Vector2` needs it.
- **`error GD0102: The type of the exported member ... is not supported`** → `[Export]` takes
  Variant-compatible types: `Godot.Collections.Array<T>`, not `List<T>`.
- **`ObjectDisposedException` after an `await`** → the code awaited something not tied to the
  node (`Task.Delay`, `GetTree().ToSignal(...)`) and the node was freed meanwhile. Await
  `ToSignal()` on the node itself, and check `IsInstanceValid(this)` after waking (Pattern 3).
- **A `///` comment shows nowhere in the editor** → 4.8 takes no docs from C# scripts. Put
  units in the hint (`suffix:s`).
- **A failed `Debug.Assert` lets the test pass** → in a debug build Godot prints
  `Assertion failed:` with a stack trace (no `ERROR:` prefix, so a log grep misses it) and
  the code continues. Use the test runner's checks in tests.
