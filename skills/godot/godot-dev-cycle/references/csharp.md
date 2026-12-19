# godot-dev-cycle in C# (Godot 4.8 .NET)

The patterns from `SKILL.md` and the recipes from `references/element-recipes.md` as C#
`[GodotTest]` methods, under the same headings. Read this when the project has a `.csproj`
next to `project.godot`. Tests run under `godot-csharp-headless-testing`'s
`GodotTestRunner.cs` in `res://tests/`; the gate builds before running them. Targets Godot 4.8
.NET with .NET 10.

Contents: 1. a test for one element · 2. input and physics · scene · rules with no nodes ·
resource · UI screen · animation · autoload · save data · C# gotchas

## 1. A test for one element

```csharp
using Godot;

public class DoorTests
{
    [GodotTest]
    public static void OpensOnlyWithTheKey(TestContext t)
    {
        var door = t.Load<PackedScene>("res://world/door.tscn").Instantiate<Door>();
        t.Scratch.AddChild(door);                    // freed after the test
        door.UseKey(false);
        t.Check(!door.IsOpen, "stays shut without the key");
        door.UseKey(true);
        t.Check(door.IsOpen, "opens with the key");
    }

    [GodotTest]
    public static void OpeningEmitsOnce(TestContext t)
    {
        var door = t.Load<PackedScene>("res://world/door.tscn").Instantiate<Door>();
        t.Scratch.AddChild(door);
        int count = 0;
        door.Opened += () => count++;
        door.UseKey(true);
        door.UseKey(true);
        t.Equal(1, count, "Opened emitted once");
    }
}
```

## 2. Input and physics in a test

```csharp
using System.Threading.Tasks;
using Godot;

public class PlayerJumpTests
{
    [GodotTest]
    public static async Task JumpClearsACrate(TestContext t)
    {
        Node level = t.Load<PackedScene>("res://tests/levels/crate_gap.tscn").Instantiate();
        t.Scratch.AddChild(level);
        var player = level.GetNode<CharacterBody2D>("Player");
        await t.PhysicsFrames(10);                   // land first
        float startY = player.GlobalPosition.Y;
        Input.ActionPress("jump");
        await t.PhysicsFrames(2);                    // a press is read on the next physics tick
        Input.ActionRelease("jump");
        float highest = startY;
        for (int i = 0; i < 40; i++)
        {
            await t.PhysicsFrames(1);
            highest = Mathf.Min(highest, player.GlobalPosition.Y);
        }
        t.Check(startY - highest > 48f, "jump rises above the 48 px crate");
    }
}
```

## Scene

```csharp
using Godot;

public class SlimeTests
{
    [GodotTest]
    public static void SlimeSceneIsComplete(TestContext t)
    {
        var slime = t.Load<PackedScene>("res://enemies/slime.tscn").Instantiate<Slime>();
        t.Scratch.AddChild(slime);                   // runs _Ready()
        t.Check(slime.GetNodeOrNull("Hurtbox") is Area2D, "has a Hurtbox area");
        t.Check(slime.GetNodeOrNull("CollisionShape2D") is CollisionShape2D, "has a body shape");
        t.Equal(slime.Stats.MaxHealth, slime.Health, "starts at full health");
    }

    [GodotTest]
    public static void SlimeDiesOnce(TestContext t)
    {
        var slime = t.Load<PackedScene>("res://enemies/slime.tscn").Instantiate<Slime>();
        t.Scratch.AddChild(slime);
        int deaths = 0;
        slime.Died += () => deaths++;
        slime.TakeDamage(slime.Health + 5);
        slime.TakeDamage(1);                         // hits after death change nothing
        t.Equal(1, deaths, "Died emitted once");
    }
}
```

## Rules with no nodes

`Combat` is a plain static class with no engine calls. These tests run under the Godot runner
here; the same assertions also fit an xUnit project (`godot-csharp-headless-testing` Pattern 2),
which the gate runs as its `unit` stage.

```csharp
public class CombatTests
{
    [GodotTest]
    public static void DamageSubtractsDefense(TestContext t) =>
        t.Equal(7, Combat.Damage(10, 3), "attack minus defense");

    [GodotTest]
    public static void DamageNeverDropsBelowOne(TestContext t)
    {
        t.Equal(1, Combat.Damage(2, 9), "a hit always does something");
        t.Equal(1, Combat.Damage(0, 0), "even a zero attack");
    }
}
```

## Resource

```csharp
using Godot;

public class EnemyStatsTests
{
    [GodotTest]
    public static void StatsLoadAsTheirClass(TestContext t)
    {
        foreach (string path in new[] { "res://enemies/slime_stats.tres", "res://enemies/king_slime_stats.tres" })
        {
            var stats = GD.Load(path) as EnemyStats;
            t.Check(stats != null, $"{path} loads as EnemyStats");
            t.Check(stats != null && stats.MaxHealth > 0, $"{path} has health");
        }
    }

    [GodotTest]
    public static void DamageDoesNotTouchSharedStats(TestContext t)
    {
        var slime = t.Load<PackedScene>("res://enemies/slime.tscn").Instantiate<Slime>();
        t.Scratch.AddChild(slime);
        int before = slime.Stats.MaxHealth;
        slime.TakeDamage(1);
        t.Equal(before, slime.Stats.MaxHealth, "the shared .tres keeps its value");
    }
}
```

## UI screen

```csharp
using System.Threading.Tasks;
using Godot;

public class MainMenuTests
{
    [GodotTest]
    public static async Task MenuFitsAndHasFocus(TestContext t)
    {
        foreach (var size in new[] { new Vector2I(1152, 648), new Vector2I(1536, 648) })
        {
            var viewport = new SubViewport { Size = size };
            t.Scratch.AddChild(viewport);
            var menu = t.Load<PackedScene>("res://ui/main_menu.tscn").Instantiate<Control>();
            viewport.AddChild(menu);
            await t.ProcessFrames(2);                // containers sort a frame later
            var screen = new Rect2(Vector2.Zero, size);
            foreach (Node node in menu.FindChildren("*", "Control", true, false))
            {
                var control = (Control)node;
                if (control.IsVisibleInTree())
                    t.Check(screen.Encloses(control.GetGlobalRect()), $"{control.Name} on screen at {size}");
            }
            t.Check(viewport.GuiGetFocusOwner() != null, $"a control has focus at {size}");
        }
    }
}
```

## Animation

```csharp
using System.Threading.Tasks;
using Godot;

public class PlayerAnimationTests
{
    [GodotTest]
    public static async Task AttackClipExistsAndEnds(TestContext t)
    {
        Node player = t.Load<PackedScene>("res://player/player.tscn").Instantiate();
        t.Scratch.AddChild(player);
        var anim = player.GetNode<AnimationPlayer>("AnimationPlayer");
        foreach (string clip in new[] { "idle", "run", "attack" })
            t.Check(anim.HasAnimation(clip), $"has the {clip} clip");
        bool ended = false;
        anim.AnimationFinished += _ => ended = true;
        anim.Play("attack");
        await t.Seconds(anim.GetAnimation("attack").Length + 0.2);
        t.Check(ended, "attack ends, so code awaiting it carries on");
    }
}
```

## Autoload

```csharp
using System.Collections.Generic;
using Godot;

public class GameStateTests
{
    [GodotTest]
    public static void ScoreAddsAndAnnounces(TestContext t)
    {
        var state = t.Tree.Root.GetNodeOrNull<GameState>("GameState");
        t.Check(state != null, "GameState is registered as an autoload");
        if (state == null)
            return;
        var seen = new List<int>();
        GameState.ScoreChangedEventHandler record = value => seen.Add(value);
        state.ScoreChanged += record;
        state.AddScore(10);
        state.AddScore(5);
        t.Equal("10,15", string.Join(",", seen), "ScoreChanged reports the running total");
        state.ScoreChanged -= record;
        state.Reset();                               // leave it clean for the next test
    }
}
```

## Save data

```csharp
using Godot;

public class SaveGameTests
{
    private const string Path = "user://test_save.cfg";

    [GodotTest]
    public static void RoundTrip(TestContext t)
    {
        SaveGame.Write(Path, new SaveData(Coins: 37, Level: 2));
        t.Equal(new SaveData(37, 2), SaveGame.Read(Path), "what was saved comes back");
        DirAccess.RemoveAbsolute(ProjectSettings.GlobalizePath(Path));
    }

    [GodotTest]
    public static void MissingFileGivesDefaults(TestContext t) =>
        t.Equal(new SaveData(0, 1), SaveGame.Read("user://no_such_save.cfg"), "defaults, no crash");
}
```

`SaveData` is a `record` (`public record SaveData(int Coins, int Level);`), so `Equal` compares
values.

## C# gotchas

- **The runner reports `no [GodotTest] methods matched`** → the test class was added after the
  last build, or the method is not `public` (static, or an instance method on a class with a
  parameterless constructor). Build again; the gate always builds first.
- **A test that made no checks fails** → unlike the GDScript runner, the C# runner fails a
  test that never called `Check` or `Equal`, so an empty test cannot pass.
- **An async test passes without waiting** → it is `async void`, so the runner cannot await
  it. Return `Task`.
- **`Instantiate<Slime>()` throws `InvalidCastException`** → the scene's root script is not
  that class, or the build is stale.
- **The runner and tests ship in the exported game** → they compile into the game assembly.
  Exclude `tests/**` from `ExportRelease` builds and from the export filter
  (`godot-csharp-headless-testing`'s xunit-and-ci reference).
- **A C# autoload is missing in tests** → `project.godot` points the autoload at the `.cs`
  file and the class name differs from the file name. Keep them equal.
