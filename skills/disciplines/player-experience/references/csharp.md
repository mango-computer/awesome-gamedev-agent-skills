# player-experience in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` in C#, under the same headings, plus the C# twins of the assets.
Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with
.NET 10; run `dotnet build` before every headless run, because Godot loads the last compiled
assembly. Event names, fields and tuning numbers are the same as in GDScript.

Contents: assets · 1. log the events · 2. read the proxies in a test · 3. ask one question at a
natural break · 4. pause and idle · 5. read a telemetry log · C# gotchas

## Assets

Copy `assets/PxMetrics.cs`, `assets/MicroSurvey.cs` and `assets/IdleWatch.cs` (paths relative
to this skill) into the project. They mirror the GDScript assets:

| GDScript | C# |
|---|---|
| `PxMetrics.session(events, par_s, quit_window_s)` → Dictionary | `PxMetrics.Session(events, parS, quitWindowS)` → `PxMetrics.SessionReport` |
| `PxMetrics.death_clusters(events, cell_size, min_deaths, axes)` | `PxMetrics.DeathClusters(events, cellSize, minDeaths, axisX, axisY)` → `List<DeathCluster>` |
| `PxMetrics.survey(events)` | `PxMetrics.Survey(events)` → `Dictionary<string, SurveyItem>` |
| `PxMetrics.from_telemetry(lines, problems)` | `PxMetrics.FromTelemetry(lines, problems)` → `List<GDict>` |
| `-1` for "not reached" | `null` (`int?`, `double?`) |
| `MicroSurvey.ask(item, context)`, `can_ask()`, `opted_out` | `Ask(item, context)`, `CanAsk()`, `OptedOut` |
| `observed(event, fields)`, `closed(item_id, value)` | `Observed(eventName, fields)`, `Closed(itemId, value)` |
| `IdleWatch.idle_after_s`, `stick_deadzone`, `suspended`, `idle` | `IdleAfterS`, `StickDeadzone`, `Suspended`, `Idle` |

Events are `Godot.Collections.Dictionary` values. Lines from godot-telemetry's JSONL files go
through `PxMetrics.FromTelemetry` first (Pattern 5); the names, the hooks and the mapping are in
`references/signals.md`.

## 1. Log the events

```csharp
// PxLog.cs, autoloaded as "Px" (res://PxLog.cs). Events: {"event": name, "t": seconds, ...fields}.
using System.Collections.Generic;
using Godot;
using GDict = Godot.Collections.Dictionary;

public partial class PxLog : Node
{
    public List<GDict> Events { get; } = new();

    readonly ulong _startUs = Time.GetTicksUsec();

    public override void _Ready() =>
        Record("session_start", new GDict { ["build"] = ProjectSettings.GetSetting("application/config/version", "").AsString() });

    public void Record(string eventName, GDict fields = null)
    {
        GDict entry = fields?.Duplicate() ?? new GDict();
        entry[PxMetrics.NameKey] = eventName;
        entry[PxMetrics.TimeKey] = (Time.GetTicksUsec() - _startUs) / 1_000_000.0;
        Events.Add(entry);
    }

    // On leaving the tree, never on NotificationWMCloseRequest: the game may still cancel the quit.
    public override void _ExitTree() =>
        Record("session_end", new GDict { ["reason"] = "quit" });
}
```

```csharp
// Level.cs: the hooks one segment (a level, room, encounter or puzzle) needs.
using Godot;
using GDict = Godot.Collections.Dictionary;

public partial class Level : Node2D
{
    [Export] public string SegmentId { get; set; } = "1-1";

    PxLog Px => GetNode<PxLog>("/root/Px");

    // true only when the player chose to try again; an automatic restart passes false
    public void StartAttempt(bool chosenRetry = false) =>
        Px.Record("attempt_start", new GDict { ["segment"] = SegmentId, ["retry"] = chosenRetry });

    public void PlayerDied(Vector2 where, string cause)
    {
        Px.Record("death", new GDict { ["segment"] = SegmentId, ["x"] = where.X, ["y"] = where.Y, ["cause"] = cause });
        Px.Record("attempt_end", new GDict { ["segment"] = SegmentId, ["outcome"] = "fail" });
    }

    public void GoalReached() =>
        Px.Record("attempt_end", new GDict { ["segment"] = SegmentId, ["outcome"] = "success" });

    public void RestartPressed()
    {
        Px.Record("attempt_end", new GDict { ["segment"] = SegmentId, ["outcome"] = "abandon" });
        StartAttempt(true);
    }

    public void HintOpened(string kind) =>
        Px.Record("experience_hint", new GDict { ["segment"] = SegmentId, ["kind"] = kind });
}
```

## 2. Read the proxies in a test

The same scripted session as the GDScript test, for godot-csharp-headless-testing's
`GodotTestRunner.cs`.

```csharp
// tests/PxLevelTests.cs
using System.Collections.Generic;
using System.Linq;
using Godot;

public class PxLevelTests
{
    [GodotTest]
    public static void TwoFailsThenAClear(TestContext t)
    {
        var px = t.Tree.Root.GetNode<PxLog>("Px");
        int first = px.Events.Count;
        var level = new Level();
        t.Scratch.AddChild(level);
        level.StartAttempt();
        level.PlayerDied(new Vector2(130, 40), "spikes");
        level.StartAttempt(true);
        level.HintOpened("arrow");
        level.PlayerDied(new Vector2(140, 50), "spikes");
        level.StartAttempt(true);
        level.GoalReached();
        var events = px.Events.Skip(first).ToList();
        PxMetrics.SessionReport report = PxMetrics.Session(events, new Dictionary<string, double> { ["1-1"] = 90.0 });
        PxMetrics.SegmentStats s = report.Segments["1-1"];
        t.Equal("3 2 2 1", $"{s.Attempts} {s.Fails} {s.Retries} {s.FailsBeforeFirstHint}", "attempts, fails, retries, hint");
        t.Equal<int?>(3, s.AttemptsToFirstSuccess, "cleared on the third try");
        t.Equal(0, report.Problems.Count, "every attempt_end has its attempt_start");
        t.Equal(1, PxMetrics.DeathClusters(events, 64f, 2).Count, "both deaths share one 64 px cell");
    }
}
```

## 3. Ask one question at a natural break

```csharp
// ResultsScreen.cs: one question after a clear or a game over, never during play.
using System.Threading.Tasks;
using Godot;
using GDict = Godot.Collections.Dictionary;

public partial class ResultsScreen : Control
{
    MicroSurvey _survey;

    static GDict Fair() => new() { ["id"] = "fair", ["text"] = "How fair did that feel?", ["low"] = "Unfair", ["high"] = "Fair" };

    public override void _Ready()
    {
        _survey = GetNode<MicroSurvey>("MicroSurvey");
        _survey.Observed += GetNode<PxLog>("/root/Px").Record;
    }

    public async Task ShowResults(string segmentId, string outcome)
    {
        Show();
        if (_survey.Ask(Fair(), new GDict { ["segment"] = segmentId, ["outcome"] = outcome }))
            await ToSignal(_survey, MicroSurvey.SignalName.Closed);
        GetNode<Button>("Continue").GrabFocus();
    }
}
```

## 4. Pause and idle

```csharp
// Game.cs: the gameplay scene owns the pause toggle and the idle watch.
using Godot;

public partial class Game : Node
{
    IdleWatch _idleWatch;

    PxLog Px => GetNode<PxLog>("/root/Px");

    public override void _Ready()
    {
        _idleWatch = GetNode<IdleWatch>("IdleWatch");
        _idleWatch.Observed += Px.Record;
    }

    public void SetPaused(bool paused)
    {
        if (paused == GetTree().Paused)
            return;
        GetTree().Paused = paused;
        Px.Record(paused ? "experience_pause" : "experience_resume");
    }
}
```

## 5. Read a telemetry log

```csharp
// PxReport.cs: the proxies of one godot-telemetry session file (schema v1).
using System;
using System.Collections.Generic;
using Godot;
using GDict = Godot.Collections.Dictionary;

public static class PxReport
{
    public static PxMetrics.SessionReport FromFile(string path, IReadOnlyDictionary<string, double> parS = null)
    {
        var lines = new List<GDict>();
        foreach (string text in FileAccess.GetFileAsString(path).Split('\n', StringSplitOptions.RemoveEmptyEntries))
        {
            var json = new Json();
            // A line that does not parse is passed as null; FromTelemetry reports it.
            bool parsed = json.Parse(text) == Error.Ok && json.Data.VariantType == Variant.Type.Dictionary;
            lines.Add(parsed ? json.Data.AsGodotDictionary() : null);
        }
        var problems = new List<string>();
        PxMetrics.SessionReport report = PxMetrics.Session(PxMetrics.FromTelemetry(lines, problems), parS);
        report.Problems.AddRange(problems);
        return report;
    }
}
```

## C# gotchas

- **Every answer button reports the same value**: a lambda in a `for` loop captures the loop
  variable, which ends at `ScalePoints + 1`. Copy it into a local first (`int value = i;`), as
  `MicroSurvey` does.
- **`event` is a keyword**: signal and method parameters use `eventName`; the logged key is still
  `"event"` (`PxMetrics.NameKey`).
- **A number read with the wrong type**: after a JSON round trip every number is a float. Read
  fields with `AsDouble()` or `AsInt32()`, which convert, never by casting the `Variant`.
- **`using Godot.Collections;` breaks `Dictionary<,>`**: both namespaces define `Dictionary`.
  Alias the Godot one (`using GDict = Godot.Collections.Dictionary;`) as these files do.
- **A stale assembly**: edits to `PxMetrics.cs` do nothing in a headless run until
  `dotnet build` has run.
- **`Observed += Telemetry.Instance.Track` does not compile**: `Track` returns `bool` and takes an
  optional detail level, so it does not match the signal's delegate. Connect a lambda:
  `survey.Observed += (name, fields) => Telemetry.Instance.Track(name, fields);`.
- **`Json.ParseString` on a torn line**: it reports an engine error. Parse each line with a
  `Json` instance and check `Parse(...) == Error.Ok`, as `PxReport` does.
