// godot-csharp-state-machines godot layer v2 (Godot 4.8 .NET). Needs StateMachineNode.cs.
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;

namespace Fsm;

/// <summary>
/// Shows a machine in the editor's Debugger, Monitors tab, while the game runs: transitions,
/// refusals, loops and the stack depth, as graphs under "FSM actor.node". Add it as a child of a
/// StateMachineNode, for the machines worth watching (the player, a boss); it removes its monitors
/// when it leaves the tree.
/// </summary>
[GlobalClass]
public partial class FsmMonitors : Node
{
    /// <summary>The machine to show. Empty means this node's parent.</summary>
    [Export] public StateMachineNode Machine { get; set; }

    /// <summary>The first part of the monitors' category. Empty: the machine node's parent's name, in lower case.</summary>
    [Export] public string Actor { get; set; } = "";

    private readonly List<StringName> _ids = new();

    public override void _EnterTree()
    {
        Machine ??= GetParent() as StateMachineNode;
        if (Machine == null)
        {
            GD.PushWarning($"{GetPath()}: add FsmMonitors under a StateMachineNode, or set Machine");
            return;
        }
        if (string.IsNullOrEmpty(Actor))
            Actor = Machine.GetParent()?.Name.ToString().ToLowerInvariant() ?? "";
        // Read when the debugger asks, so a machine given to Run() later is shown too.
        Add("transitions", () => Machine.Machine?.Metrics.Transitions ?? 0);
        Add("refused", () => Machine.Machine?.Metrics.Blocked.Values.Sum() ?? 0);
        Add("loops", () => Machine.Machine?.Metrics.Loops ?? 0);
        Add("stack", () => Machine.Machine?.StackDepth ?? 0);
    }

    public override void _ExitTree()
    {
        foreach (StringName id in _ids)
        {
            if (Performance.HasCustomMonitor(id))
                Performance.RemoveCustomMonitor(id);
        }
        _ids.Clear();
    }

    private void Add(string metric, Func<int> read)
    {
        var id = new StringName($"FSM {Actor}.{Machine.Name}/{metric}");
        if (Performance.HasCustomMonitor(id))
            return;                                  // two nodes with the same names: the first one shows
        Performance.AddCustomMonitor(id, Callable.From(() => read()));
        _ids.Add(id);
    }
}
