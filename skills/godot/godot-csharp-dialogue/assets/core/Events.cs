// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;

namespace Dialogue;

/// <summary>
/// What the conversation tells the game, in order. Serial is the conversation number: an
/// event from a conversation that has already closed is recognized by it.
/// </summary>
public abstract record DialogueEvent(int Serial);

public sealed record DialogueStarted(int Serial, string Graph) : DialogueEvent(Serial);

/// <summary>A line starts: the text already translated, interpolated and with its markup parsed.</summary>
public sealed record LineStarted(int Serial, string Node, string Speaker, string Mood, LineText Text) : DialogueEvent(Serial);

/// <summary>How many runes of the line are visible so far (for RichTextLabel.VisibleCharacters).</summary>
public sealed record TextRevealed(int Serial, int Visible) : DialogueEvent(Serial);

public sealed record LineCompleted(int Serial) : DialogueEvent(Serial);

public sealed record ChoicesOffered(int Serial, IReadOnlyList<OfferedChoice> Choices) : DialogueEvent(Serial);

public sealed record ChoiceMade(int Serial, int Index, string Id) : DialogueEvent(Serial);

/// <summary>A command from the data ("name:argument") for whoever listens for it in the game.</summary>
public sealed record CommandIssued(int Serial, string Name, string Argument) : DialogueEvent(Serial);

public sealed record VariableChanged(int Serial, string Name, object Value) : DialogueEvent(Serial);

/// <summary>The conversation is waiting: a few seconds, or until the game resumes `Await`.</summary>
public sealed record WaitStarted(int Serial, string Await, double Seconds) : DialogueEvent(Serial);

/// <summary>It ended: "end" (reached an ending), "closed", "replaced", "error" or whatever Close() says.</summary>
public sealed record DialogueEnded(int Serial, string Graph, string Reason) : DialogueEvent(Serial);

/// <summary>A choice offered to the player: its position among those offered, its id and its text.</summary>
public sealed record OfferedChoice(int Index, string Id, string Text)
{
    internal DialogueChoice Data { get; init; }
}

/// <summary>A line already read.</summary>
public sealed record BacklogLine(string Speaker, string Text);
