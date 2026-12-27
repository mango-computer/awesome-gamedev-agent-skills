using Godot;

namespace Dialogue;

/// <summary>
/// Keyboard and gamepad for a DialogueController: advance, auto mode, close and choose with
/// 1-9. It marks the input as handled only if the dialogue handled it (so a key that is not for
/// the dialogue reaches the game). If the project does not declare the actions, it creates them
/// with default keys.
/// </summary>
[GlobalClass]
public partial class DialogueInput : Node
{
    [Export] public DialogueController Controller { get; set; }

    public DialogueInput() => ProcessMode = ProcessModeEnum.Always;

    public override void _EnterTree() => DefaultActions();

    public override void _UnhandledInput(InputEvent e)
    {
        if (Controller == null || !Controller.IsOpen || e.IsEcho())
            return;
        bool handled = false;
        if (e.IsActionPressed("dialogue_advance"))
            handled = Controller.Advance();
        else if (e.IsActionPressed("dialogue_auto"))
        {
            Controller.Model.Settings.Auto = !Controller.Model.Settings.Auto;
            handled = true;
        }
        else if (e.IsActionPressed("dialogue_close"))
            handled = Controller.Close("player");
        else
        {
            for (int i = 1; i <= 9 && !handled; i++)
                if (e.IsActionPressed("dialogue_choice_" + i))
                    handled = Controller.Choose(i - 1);
        }
        if (handled)
            GetViewport().SetInputAsHandled();
    }

    private static void DefaultActions()
    {
        void Ensure(string action, params InputEvent[] events)
        {
            if (InputMap.HasAction(action))
                return;
            InputMap.AddAction(action);
            foreach (InputEvent e in events)
                InputMap.ActionAddEvent(action, e);
        }
        Ensure("dialogue_advance", new InputEventKey { PhysicalKeycode = Key.Space }, new InputEventKey { PhysicalKeycode = Key.Enter },
            new InputEventKey { PhysicalKeycode = Key.KpEnter }, new InputEventJoypadButton { ButtonIndex = JoyButton.A });
        Ensure("dialogue_auto", new InputEventKey { PhysicalKeycode = Key.Tab });
        Ensure("dialogue_close", new InputEventKey { PhysicalKeycode = Key.Escape }, new InputEventJoypadButton { ButtonIndex = JoyButton.B });
        for (int i = 1; i <= 9; i++)
            Ensure("dialogue_choice_" + i, new InputEventKey { PhysicalKeycode = Key.Key0 + i }, new InputEventKey { PhysicalKeycode = Key.Kp0 + i });
    }
}
