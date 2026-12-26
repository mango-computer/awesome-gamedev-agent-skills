// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
namespace Fsm;

/// <summary>What a state asks for after Tick() or Handle().</summary>
public enum NextKind : byte
{
    /// <summary>Stay in the current state. From Handle(): the event was handled.</summary>
    Stay,
    /// <summary>From Handle(): not handled here, let the parent state try. From Tick(): same as Stay.</summary>
    Pass,
    /// <summary>Leave for another state, by id (exit and enter through the common ancestor).</summary>
    To,
    /// <summary>Exit and re-enter the state that returned it (a combo, a dash pressed again).</summary>
    Restart,
    /// <summary>Suspend the current state and enter another one on top of it.</summary>
    Push,
    /// <summary>Leave the pushed state and resume the one it interrupted.</summary>
    Pop,
    /// <summary>Finished: go to the parent's initial state, or the machine's initial one at the top level.</summary>
    Done,
}

/// <summary>
/// A transition request returned by a state. A struct, so returning one never allocates.
/// States build it with Stay, Pass, Done, To(id), Restart(), Push(id) and Pop(), each with an
/// optional cause for the transition record ("dash_over" instead of "tick").
/// </summary>
public readonly struct Next
{
    internal Next(NextKind kind, string target, string cause = null)
    {
        Kind = kind;
        Target = target;
        Cause = cause;
    }

    public NextKind Kind { get; }

    /// <summary>The state id for To and Push; null otherwise.</summary>
    public string Target { get; }

    /// <summary>Why: written in the record instead of "tick" or the event id. Null for the default.</summary>
    public string Cause { get; }

    public static Next Stay => default;

    public static Next Pass => new(NextKind.Pass, null);

    public override string ToString() => Target == null ? Kind.ToString() : $"{Kind} {Target}";
}
