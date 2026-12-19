using Godot;

/// <summary>
/// Difficulty settings for one level or mode, saved as a .tres (Godot 4.8 .NET): the bounds the
/// director may move in, how far and how often it may move, and the knobs it turns.
/// </summary>
[GlobalClass]
public partial class DifficultyProfile : Resource
{
    /// <summary>Logged with every event, so play data can be traced back to this tuning.</summary>
    [Export] public StringName Id { get; set; } = "default";
    [Export] public Godot.Collections.Array<DifficultyKnob> Knobs { get; set; } = new();

    /// <summary>Level for a new player, and the bounds the director never leaves (0 = easiest, 1 = hardest).</summary>
    [ExportGroup("Level")]
    [Export(PropertyHint.Range, "0,1,0.01")] public double StartLevel { get; set; } = 0.5;
    [Export(PropertyHint.Range, "0,1,0.01")] public double MinLevel { get; set; } = 0.0;
    [Export(PropertyHint.Range, "0,1,0.01")] public double MaxLevel { get; set; } = 1.0;

    /// <summary>Share of attempts the player should clear, a costly clear counting as partial.</summary>
    [ExportGroup("Target")]
    [Export(PropertyHint.Range, "0.05,0.95,0.01")] public double TargetSuccess { get; set; } = 0.7;
    /// <summary>What damage costs a clear: score = 1 - DamageWeight * damageTakenRatio.</summary>
    [Export(PropertyHint.Range, "0,1,0.01")] public double DamageWeight { get; set; } = 0.5;

    /// <summary>Gaps smaller than this between the wanted level and the current one are ignored.</summary>
    [ExportGroup("Stability")]
    [Export(PropertyHint.Range, "0,0.5,0.01")] public double Deadband { get; set; } = 0.05;
    /// <summary>The larger gap needed to raise the level again after the last change lowered it
    /// (hysteresis). Easing off never waits for it: relief is cheap, tightening is reluctant.</summary>
    [Export(PropertyHint.Range, "0,0.5,0.01")] public double ReboundDeadband { get; set; } = 0.12;
    /// <summary>Largest single change up and down. Easing off faster than tightening is the usual choice.</summary>
    [Export(PropertyHint.Range, "0,1,0.01")] public double MaxStepUp { get; set; } = 0.1;
    [Export(PropertyHint.Range, "0,1,0.01")] public double MaxStepDown { get; set; } = 0.15;
    /// <summary>Play time and attempts that must pass between two changes.</summary>
    [Export] public double MinSecondsBetweenChanges { get; set; } = 30.0;
    [Export] public int MinAttemptsBetweenChanges { get; set; } = 2;

    /// <summary>Failed attempts in a row before the director suggests offering help (0 = never).</summary>
    [ExportGroup("Assists")]
    [Export] public int OfferAssistAfter { get; set; } = 5;
}
