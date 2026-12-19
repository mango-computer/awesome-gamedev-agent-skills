// A one-question micro-survey for natural breaks (Godot 4.8 .NET): a level clear, a results
// screen, back at the hub. Never mid-action. Copy to the project, add a MicroSurvey node to a
// CanvasLayer, connect Observed to the event logger, then:
//     if (survey.Ask(new() { ["id"] = "fair", ["text"] = "How fair did that feel?", ["low"] = "Unfair",
//             ["high"] = "Fair" }, new() { ["segment"] = "1-3" }))
//         await ToSignal(survey, MicroSurvey.SignalName.Closed);
using System.Collections.Generic;
using Godot;
using GDict = Godot.Collections.Dictionary;

public partial class MicroSurvey : PanelContainer
{
    /// <summary>An event for the logger (PxLog.Record or Telemetry.Track): experience_survey_shown,
    /// experience_survey_answer, experience_survey_skipped or experience_survey_opt_out.</summary>
    [Signal] public delegate void ObservedEventHandler(string eventName, GDict fields);
    /// <summary>The prompt closed. value is 1..ScalePoints, or 0 when skipped or opted out.</summary>
    [Signal] public delegate void ClosedEventHandler(string itemId, int value);

    [Export(PropertyHint.Range, "2,7")] public int ScalePoints { get; set; } = 5;
    /// <summary>Real seconds that must pass between two prompts.</summary>
    [Export] public double MinGapS { get; set; } = 300.0;
    [Export] public int MaxPerSession { get; set; } = 3;
    /// <summary>Share of eligible breaks that ask; lower it when many players see the same break.</summary>
    [Export(PropertyHint.Range, "0,1")] public double SampleRate { get; set; } = 1.0;
    /// <summary>The buttons stay disabled this long, so a confirm press mashed through the break cannot answer.</summary>
    [Export] public double ArmDelayS { get; set; } = 0.6;

    /// <summary>The player chose "Don't ask again". Save it with the settings and restore it on load.</summary>
    public bool OptedOut { get; set; }
    public int Asked { get; private set; }

    ulong? _lastMs;
    ulong _openedMs;
    int _opens;
    GDict _item = new();
    GDict _context = new();
    readonly Label _question = new();
    readonly Label _low = new();
    readonly Label _high = new();
    readonly List<Button> _values = new();
    readonly Button _skip = new() { Name = "Skip", Text = "Skip" };
    readonly Button _stop = new() { Name = "Stop", Text = "Don't ask again" };

    public override void _Ready()
    {
        ProcessMode = ProcessModeEnum.Always;   // breaks are often paused
        Hide();
        _question.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        _question.CustomMinimumSize = new Vector2(320f, 0f);   // autowrap needs a width
        var row = new HBoxContainer();
        row.AddChild(_low);
        for (int i = 1; i <= ScalePoints; i++)
        {
            int value = i;                      // the lambda must capture this copy, not the loop variable
            var button = new Button { Name = $"Value{value}", Text = value.ToString() };
            button.Pressed += () => Finish("experience_survey_answer", value);
            _values.Add(button);
            row.AddChild(button);
        }
        row.AddChild(_high);
        _skip.Pressed += () => Finish("experience_survey_skipped", 0);
        _stop.Pressed += () => Finish("experience_survey_opt_out", 0);
        var actions = new HBoxContainer();
        actions.AddChild(_skip);
        actions.AddChild(_stop);
        var column = new VBoxContainer();
        column.AddChild(_question);
        column.AddChild(row);
        column.AddChild(actions);
        AddChild(column);
    }

    /// <summary>True when a prompt may open now: not opted out, under the session cap and past the gap.</summary>
    public bool CanAsk()
    {
        if (OptedOut || Visible || Asked >= MaxPerSession)
            return false;
        return _lastMs == null || Time.GetTicksMsec() - _lastMs.Value >= MinGapS * 1000.0;
    }

    /// <summary>Opens the prompt for item {"id", "text", "low", "high"}. context (segment, outcome)
    /// is copied into every event. Returns false, and shows nothing, when it may not ask now.</summary>
    public bool Ask(GDict item, GDict context = null)
    {
        if (!CanAsk() || (SampleRate < 1.0 && GD.Randf() >= SampleRate))
            return false;
        Asked++;
        int openId = ++_opens;
        _lastMs = Time.GetTicksMsec();
        _openedMs = _lastMs.Value;
        _item = item;
        _context = context ?? new GDict();
        _question.Text = Text(item, "text");
        _low.Text = Text(item, "low");
        _high.Text = Text(item, "high");
        SetArmed(false);
        Show();
        Emit("experience_survey_shown", new GDict());
        // Real time, and running while paused or in hit-stop.
        GetTree().CreateTimer(ArmDelayS, true, false, true).Timeout += () => Arm(openId);
        return true;
    }

    void Arm(int openId)
    {
        if (openId != _opens || !Visible)       // a timer from an earlier prompt does nothing
            return;
        SetArmed(true);
        _skip.GrabFocus();                      // confirming the default skips; it never picks a value
    }

    void SetArmed(bool armed)
    {
        foreach (Button button in _values)
            button.Disabled = !armed;
        _skip.Disabled = !armed;
        _stop.Disabled = !armed;
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (Visible && !_skip.Disabled && @event.IsActionPressed("ui_cancel"))
        {
            GetViewport().SetInputAsHandled();
            Finish("experience_survey_skipped", 0);
        }
    }

    void Finish(string eventName, int value)
    {
        if (!Visible)
            return;
        var fields = new GDict();
        if (value > 0)
        {
            fields["value"] = value;
            fields["scale"] = ScalePoints;
            fields["latency_s"] = (Time.GetTicksMsec() - _openedMs) / 1000.0;
        }
        if (eventName == "experience_survey_opt_out")
            OptedOut = true;
        Emit(eventName, fields);
        Hide();
        EmitSignal(SignalName.Closed, Text(_item, "id"), value);
    }

    void Emit(string eventName, GDict fields)
    {
        GDict data = _context.Duplicate();
        data.Merge(fields, true);
        data["item"] = Text(_item, "id");
        EmitSignal(SignalName.Observed, eventName, data);
    }

    static string Text(GDict d, string key) => d.TryGetValue(key, out Variant value) ? value.AsString() : "";
}
