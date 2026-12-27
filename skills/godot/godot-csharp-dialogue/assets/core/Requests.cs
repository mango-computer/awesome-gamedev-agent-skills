// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
namespace Dialogue;

// What reaches the dialogue machine: small events (readonly record struct), with no cost to send them.

/// <summary>Open a conversation from `Start` (null: its start node).</summary>
public readonly record struct OpenRequested(DialogueGraph Graph, string Start);

public readonly record struct CloseRequested(string Reason);

/// <summary>The player asks to continue: show the whole line being typed, or move on to the next thing.</summary>
public readonly record struct AdvancePressed;

public readonly record struct ChoicePicked(int Index);

/// <summary>The game resumes an `await` by its name.</summary>
public readonly record struct Resumed(string Name);

/// <summary>The cursor stopped at something that waits; the flow sends this after running the graph.</summary>
public readonly record struct StopReached(StopKind Kind);
