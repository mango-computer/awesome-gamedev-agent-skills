// TimedChoice.cs for Godot 4.8 .NET (copy to your project): the countdown of a timed choice.
// When time runs out it picks the default.
using Godot;

public partial class TimedChoice : Node
{
    [Signal] public delegate void ResolvedEventHandler(string choiceId, bool timedOut);

    // Accessibility: 2.0 doubles every timer, 0.0 turns timers off (the menu waits).
    [Export(PropertyHint.Range, "0,4,0.25")] public double TimerScale { get; set; } = 1.0;

    public double TimeLeft { get; private set; }
    public double Duration { get; private set; }

    private string _defaultId = "";
    private bool _open;

    // seconds <= 0 opens an untimed choice.
    public void Open(double seconds, string defaultId)
    {
        Duration = seconds * TimerScale;
        TimeLeft = Duration;
        _defaultId = defaultId;
        _open = true;
    }

    // The player picked a choice. Ignored once the choice is closed (a click after the timeout).
    public void Pick(string choiceId)
    {
        if (!_open)
            return;
        _open = false;
        EmitSignal(SignalName.Resolved, choiceId, false);
    }

    public override void _Process(double delta) => Tick(delta);

    // Driven by _Process, so a paused tree pauses the countdown too.
    public void Tick(double delta)
    {
        if (!_open || Duration <= 0.0)
            return;
        TimeLeft = Mathf.Max(TimeLeft - delta, 0.0);
        if (TimeLeft == 0.0)
        {
            _open = false;
            EmitSignal(SignalName.Resolved, _defaultId, true);
        }
    }
}
