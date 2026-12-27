// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;

namespace Dialogue;

/// <summary>A conversation: the start node and the nodes by id.</summary>
public sealed class DialogueGraph
{
    public string Id { get; set; } = "";
    public string Start { get; set; } = "";
    public Dictionary<string, DialogueNode> Nodes { get; set; } = new();
}

/// <summary>
/// A node: an optional line (speaker, mood, line), assignments (set, expressions), commands
/// (do, "name:argument") and one exit: next, choices, branch or end. `wait` (seconds) and `await`
/// (a name the game resumes) stop before continuing along `next`.
/// </summary>
public sealed class DialogueNode
{
    public string Speaker { get; set; }
    public string Mood { get; set; }
    public string Line { get; set; }
    public Dictionary<string, string> Set { get; set; }
    public List<string> Do { get; set; }
    public string Next { get; set; }
    public List<DialogueChoice> Choices { get; set; }
    public List<DialogueCase> Branch { get; set; }
    public double? Wait { get; set; }
    public string Await { get; set; }
    public bool End { get; set; }

    public bool HasLine => Line != null;

    /// <summary>No line, no choices and no waiting: the cursor passes through it without stopping for the player.</summary>
    public bool Silent => Line == null && Choices == null && Wait == null && Await == null && !End;
}

/// <summary>A choice for the player. Without `id`, it is named by its position ("0", "1"…).</summary>
public sealed class DialogueChoice
{
    public string Id { get; set; }
    public string Text { get; set; } = "";
    public string To { get; set; } = "";
    public string If { get; set; }
    public Dictionary<string, string> Set { get; set; }
    public List<string> Do { get; set; }
}

/// <summary>A case of a silent jump; the first one that holds wins; the last one, without `if`, is the default.</summary>
public sealed class DialogueCase
{
    public string If { get; set; }
    public string To { get; set; } = "";
}
