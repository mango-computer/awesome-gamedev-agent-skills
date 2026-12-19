# godot-telemetry in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` in C#, under the same headings, plus the .NET logging options and
the C# traps. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot
4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly.

Contents: the autoload · 1. instrument a level · 2. consent and opt-out · 3. a test for the
instrumentation · 4. reading the analysis · .NET logging and telemetry libraries · C# gotchas

## The autoload

Copy `assets/Telemetry.cs`, `assets/TelemetryFrameStats.cs` and `assets/TelemetryErrorLogger.cs`
(paths relative to this skill) into the project, build, and register `Telemetry.cs` as the
autoload `Telemetry`. C# code reaches it as `Telemetry.Instance`. It writes the same lines as
`telemetry.gd` (only `session_start.data.writer` differs), reads the same `telemetry/<name>`
project settings and the same `--telemetry-dir=` argument.

| GDScript | C# |
|---|---|
| `track(name, data, detail)` | `Track(name, data, detail)` with a `Godot.Collections.Dictionary` |
| `start_run`, `end_run`, `start_level`, `end_level`, `checkpoint`, `progress`, `economy`, `setting` | `StartRun`, `EndRun`, `StartLevel`, `EndLevel`, `Checkpoint`, `Progress`, `Economy`, `Setting` |
| `death(cause, pos, data)` | `Death(cause, Vector2 pos, data)`, `Death(cause, Vector3 pos, data)`, `Death(cause, data)` |
| `set_consent(granted)`, `consent_state()`, `delete_data()` | `SetConsent(granted)`, `ConsentState`, `DeleteData()` |
| `start_session()`, `end_session(reason)`, `flush()`, `is_recording()` | `StartSession()`, `EndSession(reason)`, `Flush()`, `IsRecording` |
| `session_id`, `run_id`, `level_id`, `file_path`, `expect_input` | `SessionId`, `RunId`, `LevelId`, `FilePath`, `ExpectInput` |
| `Detail.CORE`, `STANDARD`, `VERBOSE` | `Telemetry.Detail.Core`, `Standard`, `Verbose` |
| inner class `FrameStats` | `TelemetryFrameStats` (plain C# class) |
| inner class `ErrorTap` | `TelemetryErrorLogger` (`Logger` subclass) |

Lines are built with `System.Text.Json`'s `Utf8JsonWriter` (no reflection, so it is safe under
trimming and NativeAOT) and appended with `System.IO.File.AppendAllText` on the globalized
`user://` path.

## 1. Instrument a level

```csharp
// Level.cs: the level reports its start, checkpoints, deaths, pickups and end.
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

public partial class Level : Node2D
{
    [Export] public string LevelId { get; set; } = "forest_1";
    public int Coins { get; private set; }

    public override void _Ready() => Telemetry.Instance.StartLevel(LevelId);

    public void OnCheckpointReached(string checkpointId) => Telemetry.Instance.Checkpoint(checkpointId);

    // cause is an id such as "enemy:slime", "spikes" or "fall": never free text.
    public void OnPlayerDied(string cause, Vector2 where) => Telemetry.Instance.Death(cause, where);

    public void OnCoinPicked()
    {
        Coins++;
        Telemetry.Instance.Economy("coins", 1, Coins, "pickup");
    }

    public void OnGoalReached() =>
        Telemetry.Instance.EndLevel("complete", new GodotDictionary { ["coins"] = Coins });

    public void OnQuitToMenu() => Telemetry.Instance.EndLevel("quit");
}
```

## 2. Consent and opt-out

```csharp
// ConsentToggle.cs: a CheckButton in the options menu, "Share anonymous play data".
using Godot;

public partial class ConsentToggle : CheckButton
{
    public override void _Ready()
    {
        ButtonPressed = Telemetry.Instance.ConsentState == "granted";
        Toggled += Telemetry.Instance.SetConsent;   // false stops recording and deletes the files
    }
}
```

## 3. A test for the instrumentation

```csharp
// tests/LevelTelemetryTests.cs: run by godot-csharp-headless-testing's GodotTestRunner.cs.
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Godot;

public class LevelTelemetryTests
{
    private static List<JsonElement> LevelEvents(string levelId)
    {
        Telemetry.Instance.Flush();
        var events = new List<JsonElement>();
        string path = ProjectSettings.GlobalizePath(Telemetry.Instance.FilePath);
        foreach (string line in System.IO.File.ReadAllLines(path))
        {
            using JsonDocument document = JsonDocument.Parse(line);
            JsonElement level = document.RootElement.GetProperty("level");
            if (level.ValueKind == JsonValueKind.String && level.GetString() == levelId)
                events.Add(document.RootElement.Clone());   // Clone: the document is disposed
        }
        return events;
    }

    [GodotTest]
    public static void LevelReportsDeathPickupAndCompletion(TestContext t)
    {
        t.Check(Telemetry.Instance.IsRecording, "recording (telemetry/require_consent.editor=false)");
        var level = new Level { LevelId = "test_forest" };
        t.Scratch.AddChild(level);
        level.OnCheckpointReached("bridge");
        level.OnPlayerDied("spikes", new Vector2(412.34f, -96f));
        level.OnCoinPicked();
        level.OnGoalReached();
        List<JsonElement> events = LevelEvents("test_forest");
        t.Equal("level_start,checkpoint,death,economy,level_end",
            string.Join(",", events.Select(e => e.GetProperty("event").GetString())), "event order");
        JsonElement death = events[2].GetProperty("data");
        t.Equal("spikes", death.GetProperty("cause").GetString(), "death cause");
        t.Equal("[412.3,-96]", death.GetProperty("pos").GetRawText(), "position rounded to 0.1, as an array");
        t.Equal("bridge", death.GetProperty("checkpoint").GetString(), "death knows its checkpoint");
        JsonElement end = events[4].GetProperty("data");
        t.Equal("complete", end.GetProperty("result").GetString(), "level result");
        t.Equal(1, end.GetProperty("deaths").GetInt32(), "deaths in the attempt");
    }
}
```

`System.Text.Json` reads integers as integers, unlike GDScript's `JSON.parse_string`, and the C#
writer prints `-96` where GDScript prints `-96.0`: compare values, not raw text, across writers.

## 4. Reading the analysis

The analyzer is the same Python script for both languages and does not care which autoload wrote
the files: `python3 scripts/analyze_telemetry.py <telemetry folder>`. Its report counts files
from each writer under `sessions.writers`.

## .NET logging and telemetry libraries

None of these is needed by the autoload; it uses only the .NET 10 base library and GodotSharp.
They matter when a project already uses one, or wants to export to a service. Checked
2026-12-19 on nuget.org, the projects' repositories and learn.microsoft.com.

| Library | What it gives a game | Version, licence | Notes for Godot 4.8 |
|---|---|---|---|
| `System.Text.Json` | `Utf8JsonWriter` and source-generated serializers (`JsonSerializerContext`) | part of .NET 10, MIT | no package; the writer refuses a second top-level value, so write one object per line yourself; reflection-based `JsonSerializer.Serialize<T>` breaks under NativeAOT (iOS) unless a source-generated context is used |
| `Microsoft.Extensions.Logging` (+ `.Abstractions`) | `ILogger` with levels and categories, `[LoggerMessage]` source-generated log methods | 10.0.16 (2026-12-08), MIT | needs a `PackageReference`; no built-in file provider (console, debug, EventSource, EventLog only), so it does not write JSONL by itself; `Log` is synchronous |
| Serilog + `Serilog.Sinks.File` + `Serilog.Formatting.Compact` | structured events to rolling files as compact JSON (CLEF), one event per line | 4.4.2, 8.0.0, 3.1.0 (2026-12-04), Apache-2.0 | file defaults: 1 GB size limit, 31 files kept, flush on every event; call `Log.CloseAndFlush()` in `_ExitTree`; configure in code (settings-file configuration is not trimming-safe); CLEF field names (`@t`, `@mt`) differ from this schema |
| OpenTelemetry .NET (+ OTLP exporter) | traces, metrics and logs to an OTLP collector; `EventName` on log records | 1.22.0 (2026-12-14), Apache-2.0 | stable signals, AOT-compatible; no official file exporter; OTLP defaults to gRPC; a background thread batches and drops when its queue is full; dispose the providers at exit |
| `System.Diagnostics.Metrics` | counters and histograms with a `MeterListener` in the game | part of .NET 10 | can feed periodic snapshots into `Telemetry.Track`; `dotnet-counters` only helps on a developer machine |

Two rules if you add one of them: initialise it after consent (the same `ConsentState`), and
flush or dispose it from `_ExitTree()` or `NotificationApplicationPaused`, like the autoload.

## C# gotchas

- **`'RandomNumberGenerator' is an ambiguous reference`** → `using System.Security.Cryptography;`
  next to `using Godot;`. Qualify it: `System.Security.Cryptography.RandomNumberGenerator`.
- **`'ProjectSettings' does not contain a definition for 'GetPropertyList'`** → the C#
  `ProjectSettings` is a static class; object methods live on `ProjectSettings.Singleton`. Read
  feature-tag overrides (`require_consent.editor`) with `ProjectSettings.GetSettingWithOverride()`;
  `GetSetting()` ignores them.
- **A float field is written as `12.300000190734863`** → a C# `float` widens to `double` inside a
  `Variant`. Round it (`Math.Round(value, 2)`) or pass a `double`; the autoload already rounds
  positions and frame times.
- **`Utf8JsonWriter` escapes `é` as `é`** → the default encoder escapes non-ASCII. Valid
  JSON either way; the autoload uses `JavaScriptEncoder.UnsafeRelaxedJsonEscaping` to match
  GDScript output. Never use that encoder for HTML.
- **An error's `source` would show `/home/dev/project/Main.cs:15`** → a C# backtrace frame holds
  the absolute path of the machine that built the game. `TelemetryErrorLogger` keeps only
  `res://` locations.
- **`NullReferenceException` on `Telemetry.Instance`** → the autoload is not registered, or code
  ran before it entered the tree (another autoload listed above it). Register `Telemetry` first.
- **`Directory` means the setting, not `System.IO.Directory`** → inside `Telemetry`, the property
  hides the class; the file aliases `using IO = System.IO;`.
- **Telemetry stops working on iOS after adding a library** → iOS exports use NativeAOT, which
  breaks reflection-based JSON and configuration binding. Keep to `Utf8JsonWriter`, source
  generation, and code-only configuration.
