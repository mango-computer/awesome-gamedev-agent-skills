# interactive-drama in C# (Godot 4.8 .NET)

The GDScript patterns of `SKILL.md` in C#, under the same headings. Read this when the project
has a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with .NET 10; build with
`dotnet build` before every headless run, because Godot loads the last compiled assembly.

Contents: templates · 1. the beat graph · 2. play beats in a scene · 3. save and load in the
middle of a branch · 4. route tests from the checker · C# gotchas

## Templates

Copy these from the skill's `assets/` folder next to the GDScript ones they mirror:

| C# | GDScript | Job |
|---|---|---|
| `StoryDirector.cs` | `story_director.gd` | walks the beat graph, applies consequences, saves |
| `TimedChoice.cs` | `timed_choice.gd` | countdown with a default and `TimerScale` |
| `QuickTimeEvent.cs` | `quick_time_event.gd` | press or mash QTE with `AutoSucceed` and `WindowScale` |
| `FlowchartRecord.cs` | `flowchart_record.gd` | edges ever taken, chapter rows, completion |

Members are the PascalCase twins of the GDScript ones: `Start()`, `AvailableChoices()`,
`Choose(id)`, `TimeOut()`, `ResolveQte(success)`, `Advance()`, `ToSave()`, `LoadSave(data)`,
the `BeatEntered` and `EndingReached` signals, and `Resolved` on the two nodes. The story state
stays a `Godot.Collections.Dictionary` read from the same JSON, so both languages share the
story files, the saves and the checker.

## 1. The beat graph

Same JSON file as in `SKILL.md`; nothing changes for C#. Load it with
`StoryDirector.LoadGraph("res://story/night_ferry.beats.json")`.

## 2. Play beats in a scene

```csharp
// DramaScene.cs: plays the director's beats with a label and buttons. Swap them for your
// dialogue box and choice menu; the flow stays the same.
using System.Linq;
using Godot;
using Godot.Collections;

public partial class DramaScene : Control
{
    [Export(PropertyHint.File, "*.json")] public string StoryPath { get; set; } = "res://story/night_ferry.beats.json";

    public StoryDirector Director { get; private set; }
    public Label Lines { get; private set; }
    public VBoxContainer ChoiceBox { get; private set; }
    public TimedChoice TimedChoice { get; private set; }
    public QuickTimeEvent Qte { get; private set; }

    public override void _Ready()
    {
        Lines = GetNode<Label>("%Lines");
        ChoiceBox = GetNode<VBoxContainer>("%Choices");
        TimedChoice = GetNode<TimedChoice>("%TimedChoice");
        Qte = GetNode<QuickTimeEvent>("%QuickTimeEvent");
        Director = new StoryDirector(StoryDirector.LoadGraph(StoryPath));
        Director.BeatEntered += ShowBeat;
        TimedChoice.Resolved += (choiceId, _) => Director.Choose(choiceId);
        Qte.Resolved += Director.ResolveQte;
        Director.Start();
    }

    private void ShowBeat(string beatId, Dictionary beat)
    {
        Array<string> lines = beat.TryGetValue("lines", out Variant ids) ? ids.AsGodotArray<string>() : new();
        Lines.Text = string.Join("\n", lines.Select(id => Tr(id)));
        foreach (Node button in ChoiceBox.GetChildren())
            button.QueueFree();
        if (beat.ContainsKey("choices"))
        {
            foreach (Dictionary choice in Director.AvailableChoices())
            {
                string id = choice["id"].AsString();
                var button = new Button { Text = Tr(choice["text"].AsString()) };
                button.Pressed += () => TimedChoice.Pick(id);
                ChoiceBox.AddChild(button);
            }
            double seconds = beat.TryGetValue("timer", out Variant timer) ? timer.AsDouble() : 0.0;
            TimedChoice.Open(seconds, beat.TryGetValue("default", out Variant fallback) ? fallback.AsString() : "");
        }
        else if (beat.TryGetValue("qte", out Variant qteData))
        {
            Dictionary qte = qteData.AsGodotDictionary();
            int presses = qte.TryGetValue("presses", out Variant count) ? count.AsInt32() : 1;
            Qte.Open(qte["action"].AsStringName(), qte["window"].AsDouble(), presses);
        }
        else if (!beat.ContainsKey("ending"))
        {
            Callable.From(Director.Advance).CallDeferred();   // a real scene waits for its lines and camera first
        }
    }
}
```

The scene file is the same as for GDScript with `DramaScene.cs`, `TimedChoice.cs` and
`QuickTimeEvent.cs` as the scripts; the four children keep their unique names.

## 3. Save and load in the middle of a branch

```csharp
// StorySave.cs: one slot per file. Save at beat entry, where the director's state is whole;
// loading re-enters the beat, so its lines replay and a timer starts again from full.
using Godot;

public static class StorySave
{
    public static Error Write(StoryDirector director, string filePath)
    {
        using var file = FileAccess.Open(filePath, FileAccess.ModeFlags.Write);
        if (file == null)
            return FileAccess.GetOpenError();
        file.StoreString(Json.Stringify(director.ToSave(), "\t"));
        return Error.Ok;
    }

    // False when the file is missing or unreadable, or the director refuses it; then nothing changed.
    public static bool Read(StoryDirector director, string filePath)
    {
        if (!FileAccess.FileExists(filePath))
            return false;
        Variant data = Json.ParseString(FileAccess.GetFileAsString(filePath));
        return data.VariantType == Variant.Type.Dictionary && director.LoadSave(data.AsGodotDictionary());
    }
}
```

## 4. Route tests from the checker

Copy `godot-csharp-headless-testing`'s `GodotTestRunner.cs` to `res://tests/`, build, then run
`godot --headless --path . --script res://tests/GodotTestRunner.cs -- --filter RouteTests`.

```csharp
// RouteTests.cs: one test per ending, from the routes check_beat_graph.py prints
// ("shortest: radio:truth > dock:leave > ..."). A story edit that breaks a route fails here.
using Godot;

public class RouteTests
{
    private const string Story = "res://story/night_ferry.beats.json";

    // Plays "beat:edge" steps; beats with nothing to decide advance by themselves. Returns the
    // beat where the route went off script, or "" when every step was taken.
    public static string Play(StoryDirector director, params string[] steps)
    {
        director.Start();
        foreach (string step in steps)
        {
            Settle(director);
            string[] parts = step.Split(':');
            if (director.BeatId != parts[0])
                return director.BeatId;
            if (director.Beat().ContainsKey("qte"))
                director.ResolveQte(parts[1] == "success");
            else if (!director.Choose(parts[1]))
                return parts[0];
        }
        Settle(director);
        return "";
    }

    private static void Settle(StoryDirector director)
    {
        while (director.Beat().ContainsKey("next") || director.Beat().ContainsKey("branch"))
        {
            int stepsBefore = director.Path.Count;
            director.Advance();
            if (director.Path.Count == stepsBefore)
                return;                                   // no branch edge matched; the director logged it
        }
    }

    private static string EndingOf(StoryDirector director) =>
        director.Beat().TryGetValue("ending", out Variant ending) ? ending.AsString() : "";

    [GodotTest]
    public static void TruthAndACleanJumpEndTogether(TestContext t)
    {
        var director = new StoryDirector(StoryDirector.LoadGraph(Story));
        t.Equal("", Play(director, "radio:truth", "dock:leave", "boathouse:guess", "jump:success"), "off route at");
        t.Equal("dawn_together", EndingOf(director), "ending");
    }

    [GodotTest]
    public static void TwoCluesAndALieEndAlone(TestContext t)
    {
        var director = new StoryDirector(StoryDirector.LoadGraph(Story));
        t.Equal("", Play(director, "radio:lie", "dock:rope", "dock:prints", "dock:leave", "boathouse:deduce",
            "jump:success"), "off route at");
        t.Equal("found_alone", EndingOf(director), "ending");
    }

    [GodotTest]
    public static void AFailedJumpAfterALieIsLost(TestContext t)
    {
        var director = new StoryDirector(StoryDirector.LoadGraph(Story));
        t.Equal("", Play(director, "radio:lie", "dock:leave", "boathouse:guess", "jump:fail"), "off route at");
        t.Equal("lost_at_sea", EndingOf(director), "ending");
    }
}
```

## C# gotchas

- **A counter reads as `Float` when the code expects `Int`** → numbers from `Json.ParseString()`
  are doubles inside the `Variant` (`VariantType` is `Float`), even when the file says `1`.
  Read counters with `AsDouble()` and convert to `int` only for display.
- **`KeyNotFoundException` from `beat["timer"]`** → a `Godot.Collections.Dictionary` indexer
  throws on a missing key, where GDScript's `get()` would return a default. Read optional
  fields with `TryGetValue`.
- **A story or script change does nothing in a headless run** → the run loaded the previous
  assembly. Run `dotnet build` first; Godot never compiles C# by itself in `--headless`.
