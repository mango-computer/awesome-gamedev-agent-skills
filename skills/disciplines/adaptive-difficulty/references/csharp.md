# adaptive-difficulty in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` in C#, under the same headings, plus the telemetry sink from
`references/signals-and-events.md`. Read this when the project has a `.csproj` next to
`project.godot`. Targets Godot 4.8 .NET with .NET 10; run `dotnet build` before every headless
run, because Godot loads the last compiled assembly.

Contents: templates · 1. a level's profile as a Resource · 2. one encounter is one attempt ·
3. prove it with simulated players · the telemetry sink · C# gotchas

## Templates

Copy `assets/SkillEstimator.cs`, `assets/DifficultyKnob.cs`, `assets/DifficultyProfile.cs`
and `assets/DifficultyDirector.cs` (paths relative to this skill) to `res://difficulty/`, and
register `DifficultyDirector.cs` as an autoload named `Difficulty`. They mirror the GDScript
templates member for member:

| GDScript | C# |
|---|---|
| `SkillEstimator` (`RefCounted`) | `SkillEstimator`, a plain C# class: nothing on the engine side holds it |
| `expected()`, `observe()`, `level_for()`, `calibrate()`, `clamp_to()`, `forget()` | `Expected()`, `Observe()`, `LevelFor()`, `Calibrate()`, `ClampTo()`, `Forget()` |
| `DifficultyKnob`: `id`, `easy`, `hard`, `step`, `value_at()` | `Id`, `Easy`, `Hard`, `Step`, `ValueAt()` (`[GlobalClass]` Resource) |
| `DifficultyProfile`: `start_level`, `min_level`, `max_level`, `target_success`... | `StartLevel`, `MinLevel`, `MaxLevel`, `TargetSuccess`... (`[GlobalClass]` Resource) |
| `start()`, `use_profile()`, `record_attempt()`, `value()`, `advance()` | `Start()`, `UseProfile()`, `RecordAttempt()`, `Value()`, `Advance()` |
| `level`, `play_time`, `events`, `failures_in_a_row`, `adaptive` | `Level`, `PlayTime`, `Events`, `FailuresInARow`, `Adaptive` |
| signals `event_logged`, `difficulty_changed`, `assist_suggested` | `EventLogged`, `DifficultyChanged`, `AssistSuggested` (`[Signal]`) |

Events are `Godot.Collections.Dictionary` objects with the same snake_case keys and string
values as the GDScript ones, so one telemetry reader reads both. `Level` is logged as
`difficulty` (and `from`, `to`), because `level` in the telemetry envelope is the level id, and
`PlayTime` (seconds) as `play_ms`, a `long` of milliseconds like every telemetry `*_ms` field.

## 1. A level's profile as a Resource

The same profile with the C# scripts. Property keys in the file are the C# property names.

```ini
[gd_resource type="Resource" script_class="DifficultyProfile" format=3]

[ext_resource type="Script" path="res://difficulty/DifficultyProfile.cs" id="1"]
[ext_resource type="Script" path="res://difficulty/DifficultyKnob.cs" id="2"]

[sub_resource type="Resource" id="damage"]
script = ExtResource("2")
Id = &"enemy_damage"
Easy = 0.6
Hard = 1.3

[sub_resource type="Resource" id="spawn"]
script = ExtResource("2")
Id = &"spawn_interval"
Easy = 6.0
Hard = 3.0

[sub_resource type="Resource" id="pack"]
script = ExtResource("2")
Id = &"pack_size"
Easy = 2.0
Hard = 5.0
Step = 1.0

[sub_resource type="Resource" id="drops"]
script = ExtResource("2")
Id = &"health_drop_chance"
Easy = 0.35
Hard = 0.1

[resource]
script = ExtResource("1")
Id = &"forest_1"
Knobs = Array[ExtResource("2")]([SubResource("damage"), SubResource("spawn"), SubResource("pack"), SubResource("drops")])
MinLevel = 0.05
MaxLevel = 0.9
```

## 2. One encounter is one attempt

```csharp
// Forest1.cs: the level's root script.
using Godot;

public partial class Forest1 : Node2D
{
    public override void _Ready() =>
        GetNode<DifficultyDirector>("/root/Difficulty").UseProfile(GD.Load<DifficultyProfile>("res://difficulty/forest_1.tres"));
}
```

```csharp
// Encounter.cs: one fight is one attempt. Difficulty is the autoload running DifficultyDirector.cs.
using Godot;

public partial class Encounter : Node
{
    [Export] public double PlayerMaxHealth { get; set; } = 100.0;

    public int EnemyCount { get; private set; }
    public double EnemyDamage { get; private set; } = 1.0;
    public double HealthDropChance { get; private set; }

    private double _damageTaken;
    private double _startedAt;

    private DifficultyDirector Difficulty => GetNode<DifficultyDirector>("/root/Difficulty");

    public void Begin()
    {
        // Read the knobs here, at a safe point: a change in the middle of a fight is visible.
        EnemyCount = (int)Difficulty.Value("pack_size", 3.0);
        EnemyDamage = Difficulty.Value("enemy_damage", 1.0);
        HealthDropChance = Difficulty.Value("health_drop_chance", 0.2);
        _damageTaken = 0.0;
        _startedAt = Difficulty.PlayTime;
    }

    public void OnPlayerHurt(double amount) => _damageTaken += amount;

    public void End(bool cleared)
    {
        Difficulty.RecordAttempt(cleared, _damageTaken / PlayerMaxHealth, new Godot.Collections.Dictionary
        {
            ["duration_ms"] = Mathf.RoundToInt((Difficulty.PlayTime - _startedAt) * 1000.0),
            ["enemy_count"] = EnemyCount,
        });
    }
}
```

## 3. Prove it with simulated players

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` to `res://tests/`, build, then run
`godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter DifficultyDirectorTests`.
`RandomNumberGenerator` with the same seed gives the C# and GDScript tests the same rolls.

```csharp
// res://tests/DifficultyDirectorTests.cs
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

public class DifficultyDirectorTests
{
    private const string ProfilePath = "res://difficulty/forest_1.tres";
    private const double AttemptSeconds = 15.0;
    private const double PlayerScale = 0.1;     // how sharply the stand-in's chance falls as the level rises

    /// <summary>Plays attempts as a player whose chance at a level is logistic in their skill.</summary>
    private static DifficultyDirector Play(TestContext t, double trueSkill, int attempts, ulong seed)
    {
        var director = new DifficultyDirector();
        t.Scratch.AddChild(director);
        director.SetProcess(false);                  // the test owns the clock
        director.Start(t.Load<DifficultyProfile>(ProfilePath));
        var rng = new RandomNumberGenerator { Seed = seed };
        for (int i = 0; i < attempts; i++)
        {
            director.Advance(AttemptSeconds);
            double chance = 1.0 / (1.0 + Math.Exp((director.Level - trueSkill) / PlayerScale));
            director.RecordAttempt(rng.Randf() < chance);
        }
        return director;
    }

    private static List<GodotDictionary> OfType(DifficultyDirector director, string type) =>
        director.Events.Where(e => (string)e["event"] == type).ToList();

    [GodotTest]
    public static void WeakAverageAndStrongPlayersSettleNearTheTarget(TestContext t)
    {
        var profile = t.Load<DifficultyProfile>(ProfilePath);
        double target = profile.TargetSuccess;
        foreach (double trueSkill in new[] { 0.25, 0.5, 0.8 })
        {
            // The level at which this stand-in clears `target` of attempts.
            double fair = Math.Clamp(trueSkill - PlayerScale * Math.Log(target / (1.0 - target)),
                profile.MinLevel, profile.MaxLevel);
            int lateClears = 0;
            foreach (ulong seed in new ulong[] { 1, 2, 3 })
            {
                DifficultyDirector director = Play(t, trueSkill, 160, seed);
                t.Check(Math.Abs(director.Level - fair) < 0.12,
                    $"skill {trueSkill:F2} seed {seed}: ends at {director.Level:F2}, fair is {fair:F2}");
                lateClears += OfType(director, "difficulty_attempt").Skip(80)
                    .Count(e => (bool)e["signals"].AsGodotDictionary()["cleared"]);
            }
            double rate = lateClears / 240.0;
            t.Check(Math.Abs(rate - target) < 0.1, $"skill {trueSkill:F2} clears {rate:F2} of late attempts");
        }
    }

    [GodotTest]
    public static void NeverLeavesItsBounds(TestContext t)
    {
        var profile = t.Load<DifficultyProfile>(ProfilePath);
        foreach (double trueSkill in new[] { -1.0, 0.5, 2.0 })       // hopeless, average, far too good
        {
            foreach (GodotDictionary e in Play(t, trueSkill, 120, 4).Events)
            {
                double difficulty = (double)(e.ContainsKey("to") ? e["to"] : e["difficulty"]);
                t.Check(difficulty >= profile.MinLevel && difficulty <= profile.MaxLevel,
                    $"skill {trueSkill:F2}: difficulty {difficulty:F3} out of bounds");
                if (!e.ContainsKey("knobs"))
                    continue;
                foreach (var (id, value) in e["knobs"].AsGodotDictionary())
                {
                    DifficultyKnob knob = profile.Knobs.First(k => k.Id.ToString() == (string)id);
                    t.Check((double)value >= Math.Min(knob.Easy, knob.Hard) && (double)value <= Math.Max(knob.Easy, knob.Hard),
                        $"{id} = {(double)value:F3} outside its range");
                }
            }
        }
        t.Check(Play(t, 2.0, 120, 4).Level >= profile.MaxLevel - profile.Deadband, "an expert reaches the top");
        t.Check(Play(t, -1.0, 120, 4).Level <= profile.MinLevel + profile.Deadband, "a struggling player reaches the bottom");
    }

    [GodotTest]
    public static void ChangesStopOnceSettled(TestContext t)
    {
        foreach (double trueSkill in new[] { 0.25, 0.5, 0.8 })
        {
            foreach (ulong seed in new ulong[] { 1, 2, 3 })
            {
                List<GodotDictionary> changes = OfType(Play(t, trueSkill, 160, seed), "difficulty_adjusted");
                int late = changes.Count(e => (long)e["play_ms"] > 80 * AttemptSeconds * 1000);
                int reversals = 0;
                for (int i = 1; i < changes.Count; i++)
                {
                    double step = (double)changes[i]["to"] - (double)changes[i]["from"];
                    double previous = (double)changes[i - 1]["to"] - (double)changes[i - 1]["from"];
                    if (Math.Sign(step) != Math.Sign(previous))
                        reversals++;
                }
                t.Check(late <= 5 && reversals <= 6,
                    $"skill {trueSkill:F2} seed {seed}: {late} late changes, {reversals} reversals");
            }
        }
    }
}
```

## The telemetry sink

One `Telemetry.Track()` line per director event, as in `references/signals-and-events.md`: the
`event` key, with its `difficulty_` prefix, becomes the envelope's event name and the other keys
become `data`. Register it as an autoload after `Telemetry` (`godot-telemetry`'s `Telemetry.cs`)
and `Difficulty`.

```csharp
// DifficultyTelemetry.cs: one telemetry line per director event.
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

public partial class DifficultyTelemetry : Node
{
    public override void _Ready() =>
        GetNode<DifficultyDirector>("/root/Difficulty").EventLogged += OnEventLogged;

    private void OnEventLogged(GodotDictionary loggedEvent)
    {
        GodotDictionary fields = loggedEvent.Duplicate();   // the director keeps the original in Events
        fields.Remove("event");                             // the name goes in the envelope, not in data
        Telemetry.Instance.Track((string)loggedEvent["event"], fields);
    }
}
```

The game records the player's answer to an offer itself, with
`Telemetry.Instance.Track("difficulty_assist_answered", ...)` and the fields `accepted` (bool)
and `assist` (string).

## C# gotchas

- **A profile `.tres` loads but every value is the default** → the file uses the GDScript
  keys (`min_level`, `easy`). A C# resource stores its C# property names (`MinLevel`, `Easy`);
  write the keys as in section 1, or save the profile once from the inspector.
- **`DifficultyKnob` is missing from the inspector's "New" list for `Knobs`** → the class lacks
  `[GlobalClass]`, which registers it as a named type. Keep the attribute on both resources.
- **`(int)Difficulty.Value("pack_size")` is one short** → the cast truncates. Give count knobs
  a `Step` of 1 with whole-number ends, as section 1 does, or round with `Mathf.RoundToInt`.
- **Reading an event field throws `InvalidCastException`** → events are Godot dictionaries
  of `Variant`. Cast to the stored type (`(double)e["to"]`, `(string)e["reason"]`) and use
  `AsGodotDictionary()` for `signals` and `knobs`.
- **A change to the director does nothing in a headless run** → the run loaded the previous
  assembly. Run `dotnet build` first; Godot never compiles C# by itself in `--headless`.
- **The director's `Events` lose their `"event"` key** → the sink removed it from the
  dictionary it received, which is the one stored in `Events`. Remove it from a `Duplicate()`.
