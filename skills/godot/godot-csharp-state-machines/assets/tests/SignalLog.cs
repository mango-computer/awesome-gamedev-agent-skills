// godot-csharp-state-machines godot layer v1: test helper for StateMachineNodeTests.cs.
using System.Collections.Generic;
using Fsm;
using Godot;

namespace Fsm.NodeTests;

/// <summary>
/// Listens the way a HUD or an audio node does: Connect() to methods of this node, which Godot
/// disconnects by itself when the node is freed.
/// </summary>
public partial class SignalLog : Node
{
    public readonly List<string> Lines = new();

    public void Listen(StateMachineNode node)
    {
        node.Connect(StateMachineNode.SignalName.StateExited, Callable.From<StringName>(OnExited));
        node.Connect(StateMachineNode.SignalName.StateEntered, Callable.From<StringName>(OnEntered));
        node.Connect(StateMachineNode.SignalName.StateChanged, Callable.From<StringName, StringName, StringName>(OnChanged));
    }

    private void OnExited(StringName state) => Lines.Add("exited " + state);

    private void OnEntered(StringName state) => Lines.Add("entered " + state);

    private void OnChanged(StringName from, StringName to, StringName cause) => Lines.Add($"changed {from}>{to} {cause}");
}
