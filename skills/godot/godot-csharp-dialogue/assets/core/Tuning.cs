// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
namespace Dialogue;

/// <summary>The dialogue numbers (the game's, not the player's).</summary>
public sealed class DialogueTuning
{
    /// <summary>Runes per second when typing.</summary>
    public double CharsPerSecond { get; set; } = 40.0;
    /// <summary>Pause after . ! ? … and , ; : inside a line (0: no pauses).</summary>
    public double SentencePause { get; set; }
    public double CommaPause { get; set; }
    /// <summary>In auto mode, how long a whole line stays before continuing.</summary>
    public double AutoDelay { get; set; } = 1.5;
    /// <summary>After opening or showing choices, a press is ignored for this many seconds.</summary>
    public double Grace { get; set; } = 0.15;
    /// <summary>How many lines the backlog of read lines remembers.</summary>
    public int Backlog { get; set; } = 50;
    /// <summary>Jumps in a row without stopping before the conversation is considered broken.</summary>
    public int MaxJumps { get; set; } = 1000;
}

/// <summary>What the player chooses (accessibility and comfort).</summary>
public sealed class DialogueSettings
{
    /// <summary>Multiplies the typing speed.</summary>
    public double TextSpeed { get; set; } = 1.0;
    /// <summary>Lines appear whole.</summary>
    public bool InstantText { get; set; }
    /// <summary>Continues by itself after AutoDelay.</summary>
    public bool Auto { get; set; }
}

/// <summary>What Open() does with a conversation that is already open.</summary>
public enum OpenPolicy
{
    /// <summary>Closes it ("replaced") and opens the new one.</summary>
    Replace,
    /// <summary>Does not open the new one (Open() returns Unhandled).</summary>
    Refuse,
}
