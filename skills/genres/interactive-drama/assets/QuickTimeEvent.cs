// QuickTimeEvent.cs for Godot 4.8 .NET (copy to your project): press (or mash) an action before
// the window closes. Both results are outcomes: the beat graph sends "fail" somewhere, it never
// ends the game.
using Godot;

public partial class QuickTimeEvent : Node
{
    [Signal] public delegate void ResolvedEventHandler(bool success);

    // Accessibility: QTEs succeed on their own.
    [Export] public bool AutoSucceed { get; set; }
    // Accessibility: 2.0 doubles every window.
    [Export(PropertyHint.Range, "0.5,4,0.25")] public double WindowScale { get; set; } = 1.0;

    public StringName Action { get; private set; } = "ui_accept";
    public int PressesNeeded { get; private set; } = 1;
    public int Presses { get; private set; }
    public double TimeLeft { get; private set; }

    private bool _open;

    public void Open(StringName action, double window, int needed = 1)
    {
        Action = action;
        PressesNeeded = needed;
        Presses = 0;
        TimeLeft = window * WindowScale;
        _open = true;
        if (AutoSucceed)
            Callable.From(() => Finish(true)).CallDeferred();   // after the caller has connected and drawn the prompt
    }

    public override void _Process(double delta) => Tick(delta);

    public void Tick(double delta)
    {
        if (!_open)
            return;
        TimeLeft = Mathf.Max(TimeLeft - delta, 0.0);
        if (TimeLeft == 0.0)
            Finish(false);
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (!_open || !@event.IsActionPressed(Action))        // echoes off: holding a key is one press
            return;
        GetViewport().SetInputAsHandled();
        Presses++;
        if (Presses >= PressesNeeded)
            Finish(true);
    }

    private void Finish(bool success)
    {
        if (!_open)
            return;
        _open = false;
        EmitSignal(SignalName.Resolved, success);
    }
}
