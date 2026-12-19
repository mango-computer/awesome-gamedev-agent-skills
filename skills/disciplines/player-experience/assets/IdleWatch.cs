// Logs idle stretches (Godot 4.8 .NET): experience_idle_start after IdleAfterS without player
// input, experience_idle_end on the next input. Copy to the project, add it to the gameplay scene
// and connect Observed to the event logger. It stops with the tree, so a pause menu is not idle
// time; set Suspended during cutscenes and loading, when no input is expected.
using System.Collections.Generic;
using Godot;
using GDict = Godot.Collections.Dictionary;

public partial class IdleWatch : Node
{
    /// <summary>An event for the logger (PxLog.Record or Telemetry.Track): experience_idle_start
    /// (with after_s) or experience_idle_end.</summary>
    [Signal] public delegate void ObservedEventHandler(string eventName, GDict fields);

    /// <summary>Puzzle and strategy players think without touching anything: raise it there.</summary>
    [Export] public double IdleAfterS { get; set; } = 30.0;
    /// <summary>Stick motion inside this is drift, not input. Worn sticks send small motion forever.</summary>
    [Export(PropertyHint.Range, "0,1")] public float StickDeadzone { get; set; } = 0.2f;

    public bool Idle { get; private set; }

    public bool Suspended
    {
        get => _suspended;
        set
        {
            _suspended = value;
            _quietS = 0.0;
        }
    }

    bool _suspended;
    double _quietS;
    readonly HashSet<(int Device, JoyAxis Axis)> _tilted = new();   // sticks held past the deadzone: holding is playing

    public override void _Input(InputEvent @event)
    {
        if (@event is InputEventJoypadMotion motion)
        {
            var stick = (motion.Device, motion.Axis);
            if (Mathf.Abs(motion.AxisValue) < StickDeadzone)
            {
                _tilted.Remove(stick);
                return;
            }
            _tilted.Add(stick);
        }
        Activity();
    }

    public override void _Process(double delta)
    {
        // A held key or button sends no new events, so ask whether anything is still down.
        if (Input.IsAnythingPressed() || _tilted.Count > 0)
        {
            Activity();
            return;
        }
        if (Suspended || Idle)
            return;
        _quietS += delta;                       // game time: it stops while the tree is paused
        if (_quietS >= IdleAfterS)
        {
            Idle = true;
            EmitSignal(SignalName.Observed, "experience_idle_start", new GDict { ["after_s"] = IdleAfterS });
        }
    }

    void Activity()
    {
        _quietS = 0.0;
        if (!Idle)
            return;
        Idle = false;
        EmitSignal(SignalName.Observed, "experience_idle_end", new GDict());
    }
}
