// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;
using System.Text.Json;
using Fsm;

namespace Dialogue;

/// <summary>A choice offered, saved by its id (the data is taken from the graph again).</summary>
public sealed record SavedChoice(int Index, string Id, string Text);

/// <summary>
/// A conversation in progress: the model and the machine. It is saved between requests (with an
/// empty outbox). The story variables are not here: whoever owns them saves them. The graph is
/// saved by its id; on load, whoever loads gives it back.
/// </summary>
public sealed class DialogueSave
{
    public int Serial { get; set; }
    public bool Open { get; set; }
    public string Graph { get; set; }
    public string Node { get; set; }
    public string At { get; set; }
    public bool Entered { get; set; }
    public string Speaker { get; set; }
    public string Mood { get; set; }
    public string LineSource { get; set; }
    public bool LineHasChoices { get; set; }
    public double Revealed { get; set; }
    public double PauseLeft { get; set; }
    public int NextPause { get; set; }
    public int PausedAt { get; set; }
    public bool Completed { get; set; }
    public bool Continued { get; set; }
    public List<SavedChoice> Choices { get; set; }
    public double WaitSeconds { get; set; }
    public string AwaitName { get; set; }
    public double GraceLeft { get; set; }
    public List<BacklogLine> Backlog { get; set; }
    public string EndReason { get; set; }
    public string LastError { get; set; }
    public bool NeedsRun { get; set; }
    public List<string> Latched { get; set; }
    public MachineSnapshot Machine { get; set; }

    public string ToJson() => JsonSerializer.Serialize(this);

    public static DialogueSave FromJson(string json) =>
        JsonSerializer.Deserialize<DialogueSave>(json) ?? throw new DialogueFormatException("empty dialogue save");
}
