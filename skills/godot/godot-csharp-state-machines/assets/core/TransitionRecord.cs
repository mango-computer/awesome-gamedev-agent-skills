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

/// <summary>
/// Where a machine is: the active path, the suspended frames under it (oldest first), how long
/// each state has been in and the fields of its IPersistentState states. Debug views and playtest
/// agents read it; a save file stores it (as JSON) and StateMachine.Start(snapshot) restores it.
/// </summary>
public sealed record MachineSnapshot(string Machine, string Path, IReadOnlyList<string> Stack, double TimeInState)
{
    /// <summary>The machine clock: seconds of Tick() since Start().</summary>
    public double Clock { get; init; }

    /// <summary>For each frame of Stack, the outermost state its push entered (the frame comes back under it).</summary>
    public IReadOnlyList<string> PushedRoots { get; init; } = System.Array.Empty<string>();

    /// <summary>TimeInState of every active and suspended state, by id.</summary>
    public IReadOnlyDictionary<string, double> Times { get; init; } = new Dictionary<string, double>();

    /// <summary>The fields of each IPersistentState, active or suspended, by id.</summary>
    public IReadOnlyDictionary<string, IReadOnlyDictionary<string, string>> Data { get; init; } =
        new Dictionary<string, IReadOnlyDictionary<string, string>>();
}
