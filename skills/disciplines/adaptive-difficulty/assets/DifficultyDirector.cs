using System;
using System.Collections.Generic;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

/// <summary>
/// Moves a bounded difficulty level toward the player's estimated skill and logs every change
/// (Godot 4.8 .NET). Register it as an autoload so the estimate carries across levels: Start()
/// for a new player, UseProfile() when a level loads, RecordAttempt() when an attempt ends, and
/// Value() when something spawns or respawns, never in the middle of a fight.
/// </summary>
public partial class DifficultyDirector : Node
{
    /// <summary>Every logged event as plain data (string keys and values, numbers, bools) for a log sink:
    /// "event" is the telemetry event name and the other keys are its data. Level is logged as
    /// "difficulty", because "level" in telemetry is the level id (references/signals-and-events.md).</summary>
    [Signal] public delegate void EventLoggedEventHandler(GodotDictionary loggedEvent);
    [Signal] public delegate void DifficultyChangedEventHandler(double fromLevel, double toLevel);
    /// <summary>Enough failed attempts in a row that help should be offered. Offer it; never switch it on.</summary>
    [Signal] public delegate void AssistSuggestedEventHandler(int failures);

    [Export] public DifficultyProfile Profile { get; set; }
    /// <summary>Off: the level stays where Start(), UseProfile() or the options menu put it.
    /// Attempts are still scored and logged.</summary>
    [Export] public bool Adaptive { get; set; } = true;
    /// <summary>The oldest events are dropped beyond this; a telemetry sink keeps the full record.</summary>
    [Export] public int MaxEvents { get; set; } = 1000;

    public SkillEstimator Estimator { get; set; } = new();
    public double Level { get; set; } = 0.5;
    /// <summary>Seconds of unpaused play. The director keeps its own clock so pauses and menus do not count.
    /// Events log it as integer milliseconds, "play_ms", like every *_ms field in telemetry.</summary>
    public double PlayTime { get; private set; }
    public List<GodotDictionary> Events { get; } = new();
    public int FailuresInARow { get; private set; }

    private double _lastChangeTime = double.NegativeInfinity;
    private int _attemptsSinceChange;
    private int _lastDirection;

    public override void _Ready()
    {
        if (Profile != null)
            Start(Profile);
    }

    public override void _Process(double delta) => Advance(delta);

    /// <summary>Adds play time. _Process() calls it; a test calls it directly.</summary>
    public void Advance(double seconds) => PlayTime += seconds;

    /// <summary>A new player: the level goes to the profile's start level and the estimate starts
    /// there with no evidence. After loading a save, set Estimator.Skill and Uncertainty, then UseProfile().</summary>
    public void Start(DifficultyProfile next)
    {
        Profile = next;
        Level = Math.Clamp(Profile.StartLevel, Profile.MinLevel, Profile.MaxLevel);
        Estimator = new SkillEstimator();
        Estimator.Calibrate(Level, Profile.TargetSuccess);
        FailuresInARow = 0;
        _lastChangeTime = double.NegativeInfinity;
        _attemptsSinceChange = 0;
        _lastDirection = 0;
    }

    /// <summary>The next level's profile. The estimate carries over and the level is derived from
    /// it inside the new bounds; logged as a change with reason "profile".</summary>
    public void UseProfile(DifficultyProfile next)
    {
        Profile = next;
        double wanted = Adaptive ? Estimator.LevelFor(Profile.TargetSuccess) : Level;
        ChangeTo(wanted, "profile");
    }

    /// <summary>Call once when an attempt ends: an encounter, a room, a lap, a checkpoint segment.
    /// <paramref name="signals"/> adds raw measurements to the log, named as in references/signals-and-events.md.</summary>
    public void RecordAttempt(bool cleared, double damageTakenRatio = 0.0, GodotDictionary signals = null)
    {
        double outcome = cleared ? 1.0 - Profile.DamageWeight * Math.Clamp(damageTakenRatio, 0.0, 1.0) : 0.0;
        double expected = Estimator.Expected(Level);
        Estimator.Observe(outcome, Level);
        Estimator.ClampTo(Profile.MinLevel, Profile.MaxLevel, Profile.TargetSuccess);
        _attemptsSinceChange++;
        FailuresInARow = cleared ? 0 : FailuresInARow + 1;
        var measured = new GodotDictionary { ["cleared"] = cleared, ["damage_taken_ratio"] = damageTakenRatio };
        if (signals != null)
        {
            foreach (var (key, value) in signals)
            {
                if (!measured.ContainsKey(key))
                    measured[key] = value;
            }
        }
        Log(new GodotDictionary
        {
            ["event"] = "difficulty_attempt", ["difficulty"] = Level, ["outcome"] = outcome, ["expected"] = expected,
            ["skill"] = Estimator.Skill, ["uncertainty"] = Estimator.Uncertainty, ["signals"] = measured,
        });
        if (Profile.OfferAssistAfter > 0 && FailuresInARow == Profile.OfferAssistAfter)
        {
            Log(new GodotDictionary
            {
                ["event"] = "difficulty_assist_offered", ["difficulty"] = Level, ["failures"] = FailuresInARow,
            });
            EmitSignal(SignalName.AssistSuggested, FailuresInARow);
        }
        if (Adaptive)
            MaybeAdjust();
    }

    /// <summary>The knob's value at the current level, or <paramref name="fallback"/> (with an error)
    /// if the profile lacks it.</summary>
    public double Value(StringName id, double fallback = 0.0)
    {
        foreach (DifficultyKnob knob in Profile.Knobs)
        {
            if (knob.Id == id)
                return knob.ValueAt(Level);
        }
        GD.PushError($"DifficultyDirector: profile '{Profile.Id}' has no knob '{id}'");
        return fallback;
    }

    private void MaybeAdjust()
    {
        if (_attemptsSinceChange < Profile.MinAttemptsBetweenChanges)
            return;
        if (PlayTime - _lastChangeTime < Profile.MinSecondsBetweenChanges)
            return;
        double wanted = Math.Clamp(Estimator.LevelFor(Profile.TargetSuccess), Profile.MinLevel, Profile.MaxLevel);
        double gap = wanted - Level;
        // Hysteresis: raising the level right after lowering it needs a larger gap.
        double needed = gap > 0.0 && _lastDirection < 0 ? Profile.ReboundDeadband : Profile.Deadband;
        if (Mathf.IsZeroApprox(gap) || Math.Abs(gap) < needed)
            return;
        double step = Math.Clamp(gap, -Profile.MaxStepDown, Profile.MaxStepUp);
        ChangeTo(Level + step, step > 0.0 ? "too_easy" : "too_hard");
    }

    private void ChangeTo(double nextLevel, string reason)
    {
        double from = Level;
        Level = Math.Clamp(nextLevel, Profile.MinLevel, Profile.MaxLevel);
        if (!Mathf.IsEqualApprox(Level, from))
            _lastDirection = Math.Sign(Level - from);
        _lastChangeTime = PlayTime;
        _attemptsSinceChange = 0;
        var knobValues = new GodotDictionary();
        foreach (DifficultyKnob knob in Profile.Knobs)
            knobValues[knob.Id.ToString()] = knob.ValueAt(Level);
        Log(new GodotDictionary
        {
            ["event"] = "difficulty_adjusted", ["reason"] = reason, ["from"] = from, ["to"] = Level,
            ["skill"] = Estimator.Skill, ["uncertainty"] = Estimator.Uncertainty,
            ["expected"] = Estimator.Expected(Level), ["knobs"] = knobValues,
        });
        EmitSignal(SignalName.DifficultyChanged, from, Level);
    }

    private void Log(GodotDictionary loggedEvent)
    {
        loggedEvent["profile"] = Profile.Id.ToString();
        loggedEvent["play_ms"] = (long)Math.Round(PlayTime * 1000.0);
        Events.Add(loggedEvent);
        if (Events.Count > MaxEvents)
            Events.RemoveAt(0);
        EmitSignal(SignalName.EventLogged, loggedEvent);
    }
}
