// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;

namespace Fsm;

public enum TransitionKind : byte
{
    Start,
    Change,
    Restart,
    Push,
    Pop,
    Stop,
    /// <summary>Nothing changed: a guard, an empty stack, an active target or a missing id refused it. Cause holds the reason.</summary>
    Blocked,
    /// <summary>Too many transitions in one step; the rest were dropped. Cause is "loop".</summary>
    LoopAborted,
    /// <summary>A suspended state was taken out of the machine (From); its stacked states exited. The active path did not change.</summary>
    Removed,
}

/// <summary>What Send() and Fire() did with an event.</summary>
public enum SendResult : byte
{
    /// <summary>A state changed.</summary>
    Transitioned,
    /// <summary>A state handled it and stayed.</summary>
    Handled,
    /// <summary>A guard, an empty stack, an active target or a missing id refused the transition it asked for.</summary>
    Blocked,
    /// <summary>No entry and no active state handles it (or the trigger name is unknown).</summary>
    Unhandled,
    /// <summary>Sent during a transition; it runs when the current step finishes.</summary>
    Queued,
    /// <summary>The machine is not running.</summary>
    Ignored,
}

/// <summary>
/// One transition. From and To are state ids ("" before Start and after Stop). At is machine time
/// in seconds since Start(). InStateMs is how long From had been active, in whole milliseconds.
/// Cause is "start", "stop", "tick", an event id ("hurt"), a trigger name, a rule's cause, or the
/// reason a Blocked record was refused.
/// </summary>
public readonly record struct TransitionRecord(
    long Seq, double At, string From, string To, TransitionKind Kind, string Cause, int InStateMs);

/// <summary>A copy of where a machine is, for debug views, playtest agents and save files.</summary>
public sealed record MachineSnapshot(string Machine, string Path, IReadOnlyList<string> Stack, double TimeInState);
