// Runs an interactive-drama beat graph (*.beats.json) for Godot 4.8 .NET. Copy to your project.
// Pure logic with no nodes: scenes listen to BeatEntered and call back with the player's input,
// so route tests, saves and scripts/check_beat_graph.py all see the rules the game plays.
using Godot;
using Godot.Collections;

public partial class StoryDirector : RefCounted
{
    [Signal] public delegate void BeatEnteredEventHandler(string beatId, Dictionary beat);
    [Signal] public delegate void EndingReachedEventHandler(string endingId);

    public const int SaveFormat = 1;

    public Dictionary Graph { get; private set; } = new();
    public string BeatId { get; private set; } = "";
    // Story state: flags and counters, starting from the graph's "vars". Numbers read from JSON
    // are doubles, so compare and print them as such.
    public Dictionary Vars { get; private set; } = new();
    // Every edge taken this run, in order, as "beat>edge". The flowchart and telemetry read it.
    public Array<string> Path { get; private set; } = new();

    public StoryDirector() { }

    public StoryDirector(Dictionary story) => Graph = story;

    private Dictionary Beats => Graph["beats"].AsGodotDictionary();

    public static Dictionary LoadGraph(string filePath)
    {
        Variant parsed = Json.ParseString(FileAccess.GetFileAsString(filePath));
        if (parsed.VariantType == Variant.Type.Dictionary)
            return parsed.AsGodotDictionary();
        GD.PushError($"not a beat graph: {filePath}");
        return new Dictionary();
    }

    // The ways out of a beat as {id, to, if?, set?, add?}, whatever its kind.
    public static Array<Dictionary> EdgesOf(Dictionary beat)
    {
        if (beat.TryGetValue("next", out Variant next))
            return new Array<Dictionary> { new Dictionary { ["id"] = "next", ["to"] = next } };
        if (beat.TryGetValue("qte", out Variant qte))
        {
            Dictionary success = qte.AsGodotDictionary()["success"].AsGodotDictionary().Duplicate();
            Dictionary fail = qte.AsGodotDictionary()["fail"].AsGodotDictionary().Duplicate();
            success["id"] = "success";
            fail["id"] = "fail";
            return new Array<Dictionary> { success, fail };
        }
        if (beat.TryGetValue("choices", out Variant choices) || beat.TryGetValue("branch", out choices))
            return choices.AsGodotArray<Dictionary>();
        return new Array<Dictionary>();
    }

    public void Start()
    {
        Vars = Graph["vars"].AsGodotDictionary().Duplicate(true);
        Path.Clear();
        Enter(Graph["start"].AsString());
    }

    public Dictionary Beat() => Beats[BeatId].AsGodotDictionary();

    public bool IsEnded() => Beat().ContainsKey("ending");

    // The choices whose conditions hold now. Show only these.
    public Array<Dictionary> AvailableChoices()
    {
        var shown = new Array<Dictionary>();
        if (Beat().TryGetValue("choices", out Variant choices))
        {
            foreach (Dictionary choice in choices.AsGodotArray<Dictionary>())
            {
                if (Check(Conditions(choice)))
                    shown.Add(choice);
            }
        }
        return shown;
    }

    // Returns false and changes nothing when the choice is not on offer (a late click, a stale menu).
    public bool Choose(string choiceId)
    {
        foreach (Dictionary choice in AvailableChoices())
        {
            if (choice["id"].AsString() == choiceId)
            {
                Take(choice);
                return true;
            }
        }
        return false;
    }

    // The timer of a timed choice ran out: take the beat's default.
    public bool TimeOut() => Choose(Beat().TryGetValue("default", out Variant id) ? id.AsString() : "");

    // Both outcomes continue the story; failing only takes the other edge.
    public void ResolveQte(bool success)
    {
        if (Beat().ContainsKey("qte"))
            Take(EdgesOf(Beat())[success ? 0 : 1]);
    }

    // For "next" and "branch" beats: call when the scene has finished playing.
    public void Advance()
    {
        Dictionary current = Beat();
        if (!current.ContainsKey("next") && !current.ContainsKey("branch"))
            return;
        foreach (Dictionary edge in EdgesOf(current))
        {
            if (Check(Conditions(edge)))
            {
                Take(edge);
                return;
            }
        }
        GD.PushError($"no branch edge matches in '{BeatId}'");
    }

    public bool Check(Array conditions)
    {
        foreach (Variant item in conditions)
        {
            Array condition = item.AsGodotArray();
            Variant value = Vars[condition[0]];
            Variant target = condition[2];
            bool holds = condition[1].AsString() switch
            {
                "==" => Same(value, target),
                "!=" => !Same(value, target),
                "<" => value.AsDouble() < target.AsDouble(),
                "<=" => value.AsDouble() <= target.AsDouble(),
                ">" => value.AsDouble() > target.AsDouble(),
                ">=" => value.AsDouble() >= target.AsDouble(),
                _ => false,
            };
            if (!holds)
                return false;
        }
        return true;
    }

    public Dictionary ToSave() => new()
    {
        ["format"] = SaveFormat,
        ["story"] = Graph.TryGetValue("story", out Variant story) ? story : "",
        ["version"] = Graph.TryGetValue("version", out Variant version) ? version : 1,
        ["beat"] = BeatId,
        ["vars"] = Vars.Duplicate(),
        ["path"] = Path.Duplicate(),
    };

    // Restores a save made by ToSave() and re-enters its beat. Returns false, changing nothing,
    // when the save is for another story or a newer save format, or its beat no longer exists.
    public bool LoadSave(Dictionary data)
    {
        string ours = Graph.TryGetValue("story", out Variant story) ? story.AsString() : "";
        string theirs = data.TryGetValue("story", out Variant saved) ? saved.AsString() : "";
        if (theirs != ours)
            return false;
        if (data.TryGetValue("format", out Variant format) && format.AsInt32() > SaveFormat)
            return false;
        if (!data.TryGetValue("beat", out Variant beat) || !Beats.ContainsKey(beat))
            return false;
        Dictionary restored = Graph["vars"].AsGodotDictionary().Duplicate(true); // variables added since keep their start value
        if (data.TryGetValue("vars", out Variant savedVars))
        {
            foreach (var (key, value) in savedVars.AsGodotDictionary())
            {
                if (restored.ContainsKey(key))                                   // variables removed since are dropped
                    restored[key] = value;
            }
        }
        Vars = restored;
        Path = data.TryGetValue("path", out Variant path) ? new Array<string>(path.AsGodotArray()) : new Array<string>();
        Enter(beat.AsString());
        return true;
    }

    private static Array Conditions(Dictionary edge) =>
        edge.TryGetValue("if", out Variant conditions) ? conditions.AsGodotArray() : new Array();

    private static bool Same(Variant a, Variant b) =>
        a.VariantType == Variant.Type.Bool ? a.AsBool() == b.AsBool() : a.AsDouble() == b.AsDouble();

    private void Take(Dictionary edge)
    {
        if (edge.TryGetValue("set", out Variant set))
        {
            foreach (var (key, value) in set.AsGodotDictionary())
                Vars[key] = value;
        }
        if (edge.TryGetValue("add", out Variant add))
        {
            foreach (var (key, value) in add.AsGodotDictionary())
                Vars[key] = Vars[key].AsDouble() + value.AsDouble();
        }
        Path.Add($"{BeatId}>{edge["id"].AsString()}");
        Enter(edge["to"].AsString());
    }

    private void Enter(string id)
    {
        BeatId = id;
        Dictionary entered = Beat();             // a listener may move on before this returns
        EmitSignal(SignalName.BeatEntered, id, entered);
        if (entered.TryGetValue("ending", out Variant ending))
            EmitSignal(SignalName.EndingReached, ending.AsString());
    }
}
