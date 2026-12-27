// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;

namespace Dialogue;

/// <summary>Badly written data (JSON, markup): seen when loading or validating, not during play.</summary>
public sealed class DialogueFormatException : Exception
{
    public DialogueFormatException(string message, Exception inner = null) : base(message, inner) { }
}

/// <summary>Something only known at play time: a variable that does not exist, types that cannot be compared.</summary>
public sealed class DialogueRuntimeException : Exception
{
    public DialogueRuntimeException(string message) : base(message) { }
}

/// <summary>An expression that does not parse; Position is the character where the error was seen.</summary>
public sealed class ExprException : Exception
{
    public ExprException(string message, int position) : base(message) => Position = position;

    public int Position { get; }
}
