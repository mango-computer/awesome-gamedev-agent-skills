using Godot;

/// <summary>
/// One tunable value that the difficulty level moves between an easy end and a hard end
/// (Godot 4.8 .NET). Knobs live inside a DifficultyProfile .tres. Easy may be larger than Hard,
/// as for a spawn interval or a parry window.
/// </summary>
[GlobalClass]
public partial class DifficultyKnob : Resource
{
    /// <summary>The name game code asks for: director.Value("enemy_damage").</summary>
    [Export] public StringName Id { get; set; } = "";
    /// <summary>Value at level 0 (easiest) and at level 1 (hardest).</summary>
    [Export] public double Easy { get; set; } = 1.0;
    [Export] public double Hard { get; set; } = 1.0;
    /// <summary>Round to this step, 1 for whole numbers such as enemy counts; 0 keeps the exact
    /// value. Put both ends on the step, or the hard end gets clamped off it.</summary>
    [Export] public double Step { get; set; }

    /// <summary>The value at <paramref name="level"/>, never outside the Easy-Hard range.</summary>
    public double ValueAt(double level)
    {
        double value = Mathf.Lerp(Easy, Hard, Mathf.Clamp(level, 0.0, 1.0));
        if (Step > 0.0)
            value = Mathf.Snapped(value, Step);
        return Mathf.Clamp(value, Mathf.Min(Easy, Hard), Mathf.Max(Easy, Hard));
    }
}
