# Nodes and scenes in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` and `references/tree-and-instancing.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10.

Contents: checking the project · autoloads · 1. instance a scene · 2. safe node access ·
3. an autoload singleton · 4. change the scene · 5. pause · loading and instancing ·
ownership · freeing · deferred calls · scene changer · C# gotchas

## Checking the project

`scripts/check_godot_project.py` also reads `.cs` files: it checks literal `res://` and
`uid://` paths passed to `GD.Load`, `ResourceLoader.Load`, `ResourceLoader.LoadThreadedRequest`
and `ChangeSceneToFile`, and those in `const string` / `static readonly string` fields
(warnings, as for `.gd`). A path built at run time is not checked.

Godot never compiles C# by itself, so build before the smoke run:

```bash
dotnet build                                 # exits 1 on a compile error
godot --headless --path . --import
godot --headless --path . --fixed-fps 60 --quit-after 300 --scene res://main.tscn > run.log 2>&1
grep -nE "^ *(SCRIPT ERROR|ERROR):" run.log  # C# exceptions in callbacks print as ERROR: lines
```

## Autoloads

Register the `.cs` file; the class name must match the file name:

```ini
[autoload]
GameState="*res://autoload/GameState.cs"
```

C# has no global name for an autoload. Fetch it with `GetNode<GameState>("/root/GameState")`.

## 1. Instance a scene at runtime

```csharp
using Godot;

public partial class Spawner : Node2D
{
    // C# has no preload(): load when the node is created (the resource cache makes it cheap).
    private readonly PackedScene _bulletScene = GD.Load<PackedScene>("res://bullet.tscn");

    public void Shoot(Vector2 at, Vector2 dir)
    {
        var bullet = _bulletScene.Instantiate<Bullet>();   // throws if the root's script is not Bullet
        // at is world-space; this Node2D will be the parent (same canvas, not top-level).
        bullet.Position = ToLocal(at);   // correct even with a transformed spawner
        bullet.Direction = dir;          // set exported/public state
        AddChild(bullet);                // _Ready() sees the configured initial state
    }
}
```

## 2. Safe node access: $, get_node_or_null, and unique names

```csharp
using Godot;

public partial class Hud : Node
{
    private Label _label;
    private ProgressBar _healthBar;

    public override void _Ready()
    {
        _label = GetNode<Label>("UI/Label");              // what $UI/Label does
        _healthBar = GetNode<ProgressBar>("%HealthBar");   // independent of its path in this scene
    }

    public void Update()
    {
        Node optional = GetNodeOrNull("Maybe/Missing");     // null instead of an error
        optional?.QueueFree();
    }
}
```

## 3. An autoload singleton (global game state)

```csharp
// res://autoload/GameState.cs, registered under [autoload] as GameState.
using Godot;

public partial class GameState : Node
{
    [Signal] public delegate void ScoreChangedEventHandler(int value);

    public int Score { get; private set; }

    public void AddScore(int points)
    {
        Score += points;
        EmitSignal(SignalName.ScoreChanged, Score);   // listen: GetNode<GameState>("/root/GameState").ScoreChanged += ...
    }
}
```

A node that subscribes with `+=` to an autoload's C# signal must unsubscribe in `_ExitTree()`:
the autoload outlives it, and Godot does not remove C# event handlers (see
`godot-signals-groups`).

## 4. Change the running scene

```csharp
public void GoToLevel2()
{
    GetTree().ChangeSceneToFile("res://levels/level_2.tscn");   // deferred, see Gotchas
    // Or with a loaded PackedScene: GetTree().ChangeSceneToPacked(level2);
}
```

## 5. Pause the game and keep the pause menu working

```csharp
// PauseMenu.cs on the menu's root Control, inside a CanvasLayer.
using Godot;

public partial class PauseMenu : Control
{
    public override void _Ready()
    {
        ProcessMode = ProcessModeEnum.Always;   // must still hear the key while paused
        Hide();
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (@event.IsActionPressed("ui_cancel"))
        {
            TogglePause();
            GetViewport().SetInputAsHandled();
        }
    }

    public void TogglePause()
    {
        GetTree().Paused = !GetTree().Paused;   // freezes every pausable node
        Visible = GetTree().Paused;
    }
}
```

`CreateTimer(seconds, processAlways: false)` is the pausable gameplay delay.

## Loading and instancing

```csharp
private readonly PackedScene _enemyScene = GD.Load<PackedScene>("res://enemy.tscn");   // fixed path

public void SpawnBoth(string pathVariable)
{
    var dynamic = GD.Load<PackedScene>(pathVariable);   // runtime path
    Node e = _enemyScene.Instantiate();                  // PackedScene -> Node
    AddChild(e);                                         // enters the tree, _Ready() runs
    AddChild(dynamic.Instantiate<Node2D>());             // typed: throws if the root is not a Node2D
}
```

`Instantiate(PackedScene.GenEditState.Disabled)` is the runtime default; the other states are
for editor tools.

## Ownership when saving scenes from code

```csharp
public void SaveBuiltScene()
{
    var root = new Node2D();
    var child = new Sprite2D();
    root.AddChild(child);
    child.Owner = root;   // without this, child is NOT saved
    var packed = new PackedScene();
    packed.Pack(root);
    ResourceSaver.Save(packed, "res://generated.tscn");
    root.Free();          // a node that never entered the tree is not freed for you
}
```

## Freeing and validity

```csharp
public void Remove(Node2D node)
{
    node.QueueFree();                // deleted at the end of the current frame
    if (IsInstanceValid(node))       // still true until then
        node.Hide();
}

public void RemoveNow(Node node) => node.Free();   // immediate; only when you control the timing
```

After the free, the C# reference still exists but points at nothing: any call on it throws
`ObjectDisposedException`. `GetChildCount()`, `GetChildren()`, `MoveChild(node, index)` and
`Reparent(newParent)` (keeps the global transform by default) manage the tree at runtime.

## Deferred calls

```csharp
public void SpawnDeferred(Node instance)
{
    CallDeferred(Node.MethodName.AddChild, instance);   // safe inside physics callbacks
}

public void SpawnDeferredLambda(Node instance)
{
    Callable.From(() => AddChild(instance)).CallDeferred();   // same, checked by the compiler
}
```

`QueueFree()` is already deferred.

## Scene changer with a fade and background loading

```csharp
// res://autoload/SceneChanger.cs
using System.Threading.Tasks;
using Godot;

public partial class SceneChanger : CanvasLayer
{
    [Signal] public delegate void ProgressChangedEventHandler(double ratio);   // feed a ProgressBar

    private readonly ColorRect _fade = new();

    public override void _Ready()
    {
        Layer = 100;                              // above the level's own CanvasLayers
        ProcessMode = ProcessModeEnum.Always;     // also works when called from a pause menu
        _fade.Color = Colors.Black;
        _fade.Modulate = _fade.Modulate with { A = 0f };
        _fade.MouseFilter = Control.MouseFilterEnum.Ignore;
        AddChild(_fade);
        _fade.SetAnchorsAndOffsetsPreset(Control.LayoutPreset.FullRect);
    }

    public async Task ChangeTo(string path)
    {
        _fade.MouseFilter = Control.MouseFilterEnum.Stop;   // swallow clicks during the change
        await ToSignal(CreateTween().TweenProperty(_fade, "modulate:a", 1.0, 0.25), Tweener.SignalName.Finished);
        var progress = new Godot.Collections.Array();
        var status = ResourceLoader.ThreadLoadStatus.Failed;
        if (ResourceLoader.LoadThreadedRequest(path) == Error.Ok)
        {
            status = ResourceLoader.LoadThreadedGetStatus(path, progress);
            while (status == ResourceLoader.ThreadLoadStatus.InProgress)
            {
                EmitSignal(SignalName.ProgressChanged, progress[0]);
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                status = ResourceLoader.LoadThreadedGetStatus(path, progress);
            }
        }
        if (status == ResourceLoader.ThreadLoadStatus.Loaded)
        {
            EmitSignal(SignalName.ProgressChanged, 1.0);
            GetTree().Paused = false;                 // the new level starts running
            GetTree().ChangeSceneToPacked((PackedScene)ResourceLoader.LoadThreadedGet(path));
            await ToSignal(GetTree(), SceneTree.SignalName.SceneChanged);
        }
        else
        {
            GD.PushError($"Could not load {path} (status {status})");
        }
        await ToSignal(CreateTween().TweenProperty(_fade, "modulate:a", 0.0, 0.25), Tweener.SignalName.Finished);
        _fade.MouseFilter = Control.MouseFilterEnum.Ignore;
    }
}
```

`ChangeTo` returns a `Task`, so a caller can `await` it. Fetch the autoload with
`GetNode<SceneChanger>("/root/SceneChanger")`.

## C# gotchas

- **`InvalidCastException` from `GetNode<Label>("UI/Label")` or `Instantiate<Bullet>()`** →
  the node exists but is another type, or its script is not that class (or the build is
  stale). `GetNodeOrNull<T>()` returns null instead, for optional nodes.
- **`ObjectDisposedException: Cannot access a disposed object`** → the code kept a C# reference
  to a node that was freed. Check `IsInstanceValid(node)` before using a stored reference.
- **An autoload or scene script loads as a plain `Node`** with "Cannot instantiate C# script
  because the associated class could not be found" → the class and file names differ, or
  Godot ran before `dotnet build`. Build first, and keep one class per file named like it.
- **`Resource file not found` from `GD.Load` after a scene was moved in the FileSystem
  dock** → the dock rewrites references inside `.tscn`/`.tres` files, not path strings in C#
  code. Run the checker, which reports those literals, or export a `PackedScene` property and
  assign it in the Inspector, which follows moves.
