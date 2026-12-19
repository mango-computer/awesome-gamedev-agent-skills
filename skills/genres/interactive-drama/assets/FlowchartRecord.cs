// FlowchartRecord.cs for Godot 4.8 .NET (copy to your project): which edges of the beat graph the
// player has uncovered, across every run and save slot, for the end-of-chapter flowchart. Kept in
// its own file, not in a slot.
using System.Collections.Generic;
using Godot;
using Godot.Collections;

public partial class FlowchartRecord : RefCounted
{
    public const string DefaultPath = "user://flowchart.json";

    public HashSet<string> TakenEver { get; } = new();     // "beat>edge"

    public void Record(IEnumerable<string> runPath)
    {
        foreach (string step in runPath)
            TakenEver.Add(step);
    }

    // One chapter as rows for the flowchart screen: "this_run", "before" (another run) or
    // "locked" (never taken: draw it as a closed node so the player knows a branch exists).
    public Array<Dictionary> ChapterRows(Dictionary graph, string chapter, Array<string> runPath)
    {
        var rows = new Array<Dictionary>();
        foreach (var (beatId, beatData) in graph["beats"].AsGodotDictionary())
        {
            Dictionary beat = beatData.AsGodotDictionary();
            if (!beat.TryGetValue("chapter", out Variant beatChapter) || beatChapter.AsString() != chapter)
                continue;
            foreach (Dictionary edge in StoryDirector.EdgesOf(beat))
            {
                string key = $"{beatId.AsString()}>{edge["id"].AsString()}";
                string status = runPath.Contains(key) ? "this_run" : TakenEver.Contains(key) ? "before" : "locked";
                rows.Add(new Dictionary { ["beat"] = beatId, ["edge"] = edge["id"], ["to"] = edge["to"], ["status"] = status });
            }
        }
        return rows;
    }

    // Share of all edges ever taken, for a "42% uncovered" label.
    public double Completion(Dictionary graph)
    {
        int total = 0;
        int found = 0;
        foreach (var (beatId, beat) in graph["beats"].AsGodotDictionary())
        {
            foreach (Dictionary edge in StoryDirector.EdgesOf(beat.AsGodotDictionary()))
            {
                total++;
                if (TakenEver.Contains($"{beatId.AsString()}>{edge["id"].AsString()}"))
                    found++;
            }
        }
        return total > 0 ? (double)found / total : 0.0;
    }

    public void Save(string filePath = DefaultPath)
    {
        var keys = new Array();
        foreach (string key in TakenEver)
            keys.Add(key);
        using var file = FileAccess.Open(filePath, FileAccess.ModeFlags.Write);
        file.StoreString(Json.Stringify(keys));
    }

    public void LoadFrom(string filePath = DefaultPath)
    {
        TakenEver.Clear();
        if (!FileAccess.FileExists(filePath))
            return;
        Variant keys = Json.ParseString(FileAccess.GetFileAsString(filePath));
        if (keys.VariantType != Variant.Type.Array)
            return;
        foreach (Variant key in keys.AsGodotArray())
            TakenEver.Add(key.AsString());
    }
}
