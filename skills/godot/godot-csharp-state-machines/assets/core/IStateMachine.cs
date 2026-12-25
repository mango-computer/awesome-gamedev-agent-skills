// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;

namespace Fsm;

/// <summary>
/// Told about every step after it completes: the ids that were exited (innermost first), the ids
/// that were entered (outermost first), then the record. Blocked and LoopAborted records come with
/// no exits or entries.
/// </summary>
public interface ITransitionObserver
{
    void OnExited(string state);

    void OnEntered(string state);

    void OnTransition(in TransitionRecord record);
}

/// <summary>
/// A machine seen without its context type, so a non-generic Godot node can host any machine.
/// </summary>
public interface IStateMachine
{
    string Name { get; }

    bool Running { get; }

    /// <summary>Id of the innermost active state, "" when stopped.</summary>
    string Current { get; }

    /// <summary>Ids from the top level down to the active state: "fight/charge".</summary>
    string CurrentPath { get; }

    /// <summary>States suspended by Push() and waiting for Pop().</summary>
    int StackDepth { get; }

    /// <summary>Seconds of Tick() since Start().</summary>
    double Clock { get; }

    TransitionLog Log { get; }

    StateMetrics Metrics { get; }

    /// <summary>Raised after every step, Blocked and LoopAborted included.</summary>
    event Action<TransitionRecord> Transitioned;

    void Start();

    /// <summary>Starts at a snapshot (a loaded save) instead of the initial chain; see StateMachine.Start(snapshot).</summary>
    void Start(MachineSnapshot snapshot);

    /// <summary>Every event from outside a step, once delivered: the event, the trigger name (null for Send()) and the result.</summary>
    Action<object, string, SendResult> Received { get; set; }

    bool HasTrigger(string name);

    void Stop();

    void Tick(double dt);

    SendResult Send<TEvent>(in TEvent e) where TEvent : struct;

    SendResult Fire(string trigger);

    bool IsIn(string stateId);

    void Observe(ITransitionObserver observer);

    void Unobserve(ITransitionObserver observer);

    MachineSnapshot Snapshot();

    /// <summary>States, entries in evaluation order, exits, guards and the composition checks.</summary>
    MachineDescription Describe();

    string ToMermaid();
}
