# Godot resources in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` and `references/resource-patterns.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before a headless run, because Godot loads the last
compiled assembly.

Contents: 1. a custom data resource · 2. a hand-written `.tres` · 3. settings in the resource,
state on the node · 4. duplicating · 5. headless check · threaded loading · other features ·
common API · C# gotchas

## 1. A custom data resource

```csharp
// res://items/ItemResource.cs
using Godot;

[GlobalClass]   // class_name: listed under New Resource and usable as an export type
public partial class ItemResource : Resource
{
    [Export] public StringName Id { get; set; } = "";
    [Export] public string DisplayName { get; set; } = "Item";
    [Export(PropertyHint.MultilineText)] public string Description { get; set; } = "";
    [Export] public Texture2D Icon { get; set; }
    [Export] public int MaxStack { get; set; } = 99;
    [Export] public int Value { get; set; }
}
```

Keep a parameterless constructor (the default one is enough): Godot creates the object first
and then sets the saved properties.

## 2. The same item as a hand-written `.tres`

The file stores C# properties under their C# names:

```ini
[gd_resource type="Resource" script_class="ItemResource" format=3]

[ext_resource type="Script" path="res://items/ItemResource.cs" id="1_item"]

[resource]
script = ExtResource("1_item")
Id = &"sword"
DisplayName = "Sword"
MaxStack = 1
Value = 50
```

As in GDScript, leave out `uid=`; fields left out keep the defaults from the class.

## 3. Settings in the resource, state on the node

```csharp
// res://enemies/EnemyStats.cs: one .tres per enemy type (slime, king slime...).
using Godot;

[GlobalClass]
public partial class EnemyStats : Resource
{
    [Export] public int MaxHealth { get; set; } = 3;
    [Export] public float Speed { get; set; } = 60f;
    [Export] public Color Tint { get; set; } = Colors.White;
}
```

```csharp
// res://enemies/Enemy.cs: every slime shares slime.tres; each keeps its own health.
using Godot;

public partial class Enemy : CharacterBody2D
{
    [Export] public EnemyStats Stats { get; set; }

    public int Health { get; private set; }

    public override void _Ready()
    {
        Health = Stats.MaxHealth;
        Modulate = Stats.Tint;
    }

    public void TakeDamage(int amount)
    {
        Health = Mathf.Max(Health - amount, 0);   // never write to Stats at runtime
    }
}
```

## 4. Duplicate before mutating shared data

```csharp
public ItemResource GiveUniqueCopy(ItemResource template)
{
    // true = deep: copies nested arrays, dictionaries and *embedded* sub-resources, but a
    // sub-resource saved in its own .tres stays shared. DuplicateDeep(Resource.DeepDuplicateMode.All)
    // copies those as well.
    var copy = (ItemResource)template.Duplicate(true);
    copy.Value += 5;   // the template .tres keeps its value
    return copy;
}
```

`Duplicate()` returns `Resource`; cast it back to the class.

## 5. Headless check: the file loads as its class and copies are independent

With `godot-csharp-headless-testing`'s runner copied to `res://tests/GodotTestRunner.cs`:

```csharp
// res://tests/ItemTests.cs
using Godot;

public class ItemTests
{
    [GodotTest]
    public static void SwordLoadsAsItsClassAndCopiesAreIndependent(TestContext t)
    {
        // `as` gives null for another class; GD.Load<ItemResource>() would throw instead.
        var sword = GD.Load("res://items/sword.tres") as ItemResource;
        t.Check(sword != null, "sword.tres loads as ItemResource");
        if (sword == null)
            return;
        var copy = (ItemResource)sword.Duplicate(true);
        copy.Value += 1;
        t.Check(copy.Value != sword.Value, "Duplicate(true) shares no state with the template");
    }
}
```

Run `dotnet build`, then `godot --headless --path . --script res://tests/GodotTestRunner.cs`,
and read the exit code.

## Threaded (background) loading

```csharp
private const string LevelPath = "res://levels/big_level.tscn";

// Call before the first frame (from _Ready()): until the request exists the status is
// InvalidResource, and _Process stops polling.
public void BeginLoad()
{
    ResourceLoader.LoadThreadedRequest(LevelPath);
}

public override void _Process(double delta)
{
    var progress = new Godot.Collections.Array();
    switch (ResourceLoader.LoadThreadedGetStatus(LevelPath, progress))
    {
        case ResourceLoader.ThreadLoadStatus.InProgress:
            UpdateBar(progress[0].AsSingle());   // 0.0 to 1.0
            break;
        case ResourceLoader.ThreadLoadStatus.Loaded:
            SetProcess(false);                    // after LoadThreadedGet() the status
            OnLoaded(ResourceLoader.LoadThreadedGet(LevelPath));   // turns InvalidResource
            break;
        default:                                  // Failed or InvalidResource
            SetProcess(false);
            GD.PushError("Load failed");
            break;
    }
}
```

`UpdateBar()` and `OnLoaded()` are the project's own methods.

## Other features

- **Local to Scene:** `ResourceLocalToScene = true` gives each scene instance its own copy.
- **`[Tool]` resources:** mark the class `[Tool]` (with `[GlobalClass]`) to run its code in the
  editor, and guard gameplay code with `Engine.IsEditorHint()`.
- **Custom file formats:** derive from `ResourceFormatLoader` and override
  `_GetRecognizedExtensions()`, `_HandlesType()`, `_GetResourceType()` and `_Load()`
  (which returns a `Variant`), then register an instance with
  `ResourceLoader.AddResourceFormatLoader()`.
- **UIDs:** `ResourceUid.TextToId("uid://...")` and `ResourceUid.GetIdPath(id)` turn a uid
  into a path. C# scripts get `.uid` sidecar files like GDScript ones; commit them.

## Common API

```csharp
public void ResourceApiTour(Resource res)
{
    Resource shallow = res.Duplicate();               // arrays and sub-resources shared
    Resource deep = res.Duplicate(true);              // + nested arrays, dictionaries, embedded sub-resources
    Resource all = res.DuplicateDeep(Resource.DeepDuplicateMode.All);   // + sub-resources saved to files
    res.TakeOverPath("res://x.tres");
    string path = res.ResourcePath;                   // where it loaded from ("" if made in code)
    bool exists = ResourceLoader.Exists("res://x.tres");
    Resource fresh = ResourceLoader.Load("res://x.tres", "", ResourceLoader.CacheMode.Ignore);
    Error saved = ResourceSaver.Save(res, "user://x.tres", ResourceSaver.SaverFlags.Compress);
}
```

## C# gotchas

- **A `.tres` loads but every field keeps its default, with no error** → the file uses the
  GDScript spellings (`display_name = "Sword"`) while the C# properties are `DisplayName`.
  Godot ignores unknown keys. Write the C# names, or re-save the resource from the editor.
- **A field loads from the `.tres` but is gone after the editor re-saves it** → the property
  lacks `[Export]`. Godot sets any public property while loading, but saves only exported
  ones.
- **`InvalidCastException` from `GD.Load<ItemResource>(...)`** → the file's script is another
  class (a leftover `item.gd`, a renamed class) or the build is stale. Check `script =` in the
  `.tres`; use `GD.Load(path) as ItemResource` where a null is easier to handle.
- **The class is missing from New Resource, and an export of it accepts any resource** → the
  class lacks `[GlobalClass]`, or the project was not built since it was added.
- **`MissingMemberException: ... does not define a parameterless constructor`** when a `.tres`
  loads → a constructor with parameters replaced the default one. Add `public ItemResource() { }`.
