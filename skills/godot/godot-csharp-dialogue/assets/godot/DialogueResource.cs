using Godot;

namespace Dialogue;

/// <summary>
/// A conversation as a resource: the JSON in a file (`Source`, e.g. res://data/dialogues/shop.json)
/// or written right here (`Json`). The graph is parsed once. The id is the file name, or
/// `Id` if given.
/// </summary>
[GlobalClass]
public partial class DialogueResource : Resource
{
    private DialogueGraph _graph;

    [Export] public string Id { get; set; } = "";
    [Export(PropertyHint.File, "*.json")] public string Source { get; set; } = "";
    [Export(PropertyHint.MultilineText)] public string Json { get; set; } = "";

    public string GraphId => Id.Length > 0 ? Id : Source.Length > 0 ? Source.GetFile().GetBaseName() : ResourcePath.GetFile().GetBaseName();

    /// <summary>The graph (throws DialogueFormatException if the JSON is malformed).</summary>
    public DialogueGraph Graph() => _graph ??= DialogueJson.Parse(Text(), GraphId);

    public static DialogueResource FromFile(string path) => new() { Source = path };

    private string Text()
    {
        if (Json.Length > 0)
            return Json;
        using FileAccess file = FileAccess.Open(Source, FileAccess.ModeFlags.Read)
            ?? throw new DialogueFormatException($"cannot read dialogue '{Source}': {FileAccess.GetOpenError()}");
        return file.GetAsText();
    }
}
