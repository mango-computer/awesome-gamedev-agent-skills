# godot-agent-playtest in C# (Godot 4.8 .NET)

The probe and the bot harness from `SKILL.md` in C#, under the same headings. Read this when the
project has a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with .NET 10. The C#
harness writes the same log format as the GDScript one, so `scripts/playtest_report.py` reads
both, and either harness can play a game written in either language.

Contents: harness files · 1. expose an observation API · 2. run the bots · 3. a route, and
replaying a run · 4. reading the report · C# gotchas

## Harness files

Copy these from this skill's `assets/` to `res://playtest/` and run `dotnet build`:

| GDScript | C# | Role |
|---|---|---|
| `playtest_run.gd` | `PlaytestRun.cs` | the `SceneTree` script: options, observation, stuck and softlock watch, frame timing, JSONL log |
| `playtest_policies.gd` | `PlaytestPolicies.cs` | `PlaytestOptions`, `PlaytestPolicy` and the route, random and seek policies (plain C# classes) |
| `ErrorCatcher` (inner class) | `PlaytestErrorCatcher.cs` | the `Logger` that turns engine and script errors into `error` events (`kind`, `message`, `source`, `function`) |

Policies are plain C# classes, not nodes: derive from `PlaytestPolicy`, override `Decide()`, and
add the name to `PlaytestPolicy.Create()`. The harness finds the probe's `Observe()` or
`observe()` and its `GameEvent` or `game_event` signal, so a C# game works with the GDScript
harness and the other way round.

## 1. Expose an observation API

```csharp
using Godot;

/// <summary>The small observation API a playtest bot reads. Add one to the main scene.</summary>
public partial class PlaytestProbe : Node
{
    [Signal] public delegate void GameEventEventHandler(string eventName, Godot.Collections.Dictionary data);

    [Export] public Node2D Player { get; set; }
    [Export] public Node2D Goal { get; set; }
    /// <summary>The game sets "won" or "lost".</summary>
    public string Status { get; set; } = "playing";

    public override void _Ready() => AddToGroup("playtest_probe");

    public Godot.Collections.Dictionary Observe() => new()
    {
        ["player"] = IsInstanceValid(Player) ? Player.GlobalPosition : default(Variant),
        ["goal"] = IsInstanceValid(Goal) ? Goal.GlobalPosition : default(Variant),
        ["status"] = Status,
    };

    /// <summary>The game calls this for what a playtest should count: level_start, checkpoint, death, level_end.</summary>
    public void Report(string eventName, Godot.Collections.Dictionary data = null) =>
        EmitSignal(SignalName.GameEvent, eventName, data ?? new Godot.Collections.Dictionary());
}
```

The game calls `probe.Report("death", new() { ["cause"] = "spikes" })` when the player dies and
sets `probe.Status = "won"` at the goal. Report events from `_Ready()` with
`Callable.From(() => probe.Report(...)).CallDeferred()`: the bot connects after the scene has
entered the tree.

## 2. Run the bots

```bash
dotnet build
mkdir -p /tmp/runs
godot --headless --path . --fixed-fps 60 --script res://playtest/PlaytestRun.cs -- --policy route --route res://playtest/smoke_route.jsonl --out /tmp/runs/route-1.jsonl > /tmp/runs/route-1.log 2>&1
godot --headless --path . --fixed-fps 60 --script res://playtest/PlaytestRun.cs -- --policy seek --time-limit 60 --out /tmp/runs/seek-1.jsonl > /tmp/runs/seek-1.log 2>&1
godot --headless --path . --fixed-fps 60 --script res://playtest/PlaytestRun.cs -- --policy random --seed 7 --time-limit 120 --out /tmp/runs/random-7.jsonl > /tmp/runs/random-7.log 2>&1
```

The options, results and exit codes are the GDScript harness's (`PlaytestRun.cs`'s header lists
them). `--seed` also calls `GD.Seed()`, so a game that uses `GD.Randi()` replays the same way; a
game with its own `RandomNumberGenerator` or `System.Random` must seed it from the run.

## 3. A route, and replaying a run

Routes are the same JSONL files in both languages: the route in `SKILL.md` and any run log,
whichever harness wrote it, replay with `--policy route --route PATH --seed N`.

## 4. Reading the report

The same command and output as `SKILL.md`: `python3 scripts/playtest_report.py /tmp/runs --log
/tmp/runs/random-7.log`. An unhandled C# exception in game code reaches the harness's logger
as an `error` event, so the report lists it under Functionality. Its `source` is the Godot
glue that logged the exception (`ExceptionUtils.cs`), as in `godot-telemetry`, which takes only
`res://` frames; the game's file and line are in the stack trace at the start of `message`.

## C# gotchas

- **The bot's changes have no effect** → Godot ran the previous assembly. `dotnet build` after
  copying the harness and after every change to the game.
- **`Observe()` is not found from GDScript, or `observe()` from C#** → C# keeps PascalCase method
  and signal names. Both harnesses try both spellings; a custom tool that reads the probe
  should too.
- **The probe's events never arrive** → the signal delegate must end in `EventHandler`
  (`GameEventEventHandler` registers the signal `GameEvent`), and the class must be `partial`
  so the source generators can register it.
- **Different runs with the same seed** → the game uses `System.Random`, `Guid.NewGuid()` or a
  `RandomNumberGenerator` that `--seed` does not reach. Seed them from a value the probe sets,
  or use `GD.Randi()`.
