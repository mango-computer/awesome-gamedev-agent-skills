using Godot;

namespace Dialogue;

/// <summary>
/// The "listener" for a dialogue command: when a conversation issues the command `Command`
/// (in `do` of a node or a choice: "open_door:north"), it emits Triggered with the argument
/// ("north"). The level connects Triggered to whatever it wants in the editor: open a door, give an
/// item, play a sound. Without a Controller it listens to all the controllers in the scene.
/// </summary>
[GlobalClass]
public partial class DialogueListener : Node
{
    public const string Group = "dialogue_listener";

    [Signal] public delegate void TriggeredEventHandler(string argument);

    [Export] public string Command { get; set; } = "";
    [Export] public DialogueController Controller { get; set; }

    public int Count { get; private set; }

    public override void _EnterTree() => AddToGroup(Group);

    /// <summary>The controller passes it each command; it returns whether the command was its own.</summary>
    public bool Take(DialogueController from, string command, string argument)
    {
        if (command != Command || (Controller != null && Controller != from))
            return false;
        Count++;
        EmitSignal(SignalName.Triggered, argument);
        return true;
    }
}
