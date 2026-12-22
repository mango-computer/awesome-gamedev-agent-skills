// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
namespace Fsm;

/// <summary>
/// A state that reacts to TEvent implements this. Events are small `readonly record struct`s
/// passed by `in`, so sending one never boxes or allocates. Return Pass to let the parent state
/// handle the event instead.
/// </summary>
public interface IHandles<TEvent> where TEvent : struct
{
    Next Handle(in TEvent e);
}
