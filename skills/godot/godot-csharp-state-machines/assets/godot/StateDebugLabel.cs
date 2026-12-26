// godot-csharp-state-machines godot layer v2 (Godot 4.8 .NET). Needs StateMachineNode.cs.
using System;
using System.Text;
using Godot;

namespace Fsm;

/// <summary>
/// Shows a machine's active path, its stack depth and its last transitions while testing. It only
/// listens to signals, so removing it changes nothing in the game.
/// </summary>
[GlobalClass]
public partial class StateDebugLabel : Label
{
    [Export] public StateMachineNode Machine { get; set; }

    [Export(PropertyHint.Range, "0,20")] public int History { get; set; } = 4;

    public override void _Ready()
    {
        if (Machine == null)
        {
            GD.PushWarning($"{GetPath()}: set Machine to the StateMachineNode to show");
            return;
        }
        // Connect() (not +=) is removed by Godot when this label is freed.
        Machine.Connect(StateMachineNode.SignalName.StateChanged,
            Callable.From<StringName, StringName, StringName>(OnChanged));
        Machine.Connect(StateMachineNode.SignalName.TransitionBlocked,
            Callable.From<StringName, StringName, StringName>(OnChanged));
        Refresh();
    }

    private void OnChanged(StringName from, StringName to, StringName cause) => Refresh();

    private void Refresh()
    {
        IStateMachine machine = Machine.Machine;
        if (machine == null)
        {
            Text = "(not running)";
            return;
        }
        var text = new StringBuilder(machine.CurrentPath);
        if (machine.StackDepth > 0)
            text.Append($"  [stack {machine.StackDepth}]");
        for (int i = machine.Log.Count - 1; i >= Math.Max(0, machine.Log.Count - History); i--)
        {
            TransitionRecord r = machine.Log[i];
            text.Append($"\n{r.From} > {r.To}  {r.Cause}");
            if (r.Kind is TransitionKind.Blocked or TransitionKind.LoopAborted)
                text.Append("  (refused)");
        }
        Text = text.ToString();
    }
}
