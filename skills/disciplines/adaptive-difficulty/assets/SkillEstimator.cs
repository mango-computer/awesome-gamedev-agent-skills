using System;

/// <summary>
/// Estimates the player's skill on the same 0-1 scale as the difficulty level (Godot 4.8 .NET).
/// Each attempt is scored like an Elo match between the player and the level they faced: a
/// result the model expected moves the estimate a little, a surprise moves it a lot, and the
/// step shrinks as evidence builds up. A plain C# class: nothing on the engine side holds it.
/// </summary>
public class SkillEstimator
{
    /// <summary>Level gap that turns an even chance into about 73 %. It sets how fast the
    /// estimate moves, not where the director settles; the profile's TargetSuccess decides that.</summary>
    public double Scale { get; set; } = 0.1;
    /// <summary>Step size with no evidence (Uncertainty 1) and once the estimate has settled.</summary>
    public double GainNew { get; set; } = 0.2;
    public double GainSettled { get; set; } = 0.03;
    /// <summary>Uncertainty is multiplied by this after every attempt.</summary>
    public double SettleRate { get; set; } = 0.85;

    /// <summary>The estimate, in level units. Save it with the player's profile.</summary>
    public double Skill { get; set; } = 0.5;
    /// <summary>1 = no evidence yet, 0 = well known. Save it too.</summary>
    public double Uncertainty { get; set; } = 1.0;
    public int Attempts { get; private set; }

    /// <summary>Chance the model gives this player of clearing an attempt at <paramref name="level"/>.</summary>
    public double Expected(double level) => 1.0 / (1.0 + Math.Exp((level - Skill) / Scale));

    /// <summary>Updates the estimate from one attempt. outcome: 1 = clean clear, 0 = failed,
    /// in between for a clear that cost a lot.</summary>
    public void Observe(double outcome, double level)
    {
        double gain = GainSettled + (GainNew - GainSettled) * Uncertainty;
        Skill += gain * (Math.Clamp(outcome, 0.0, 1.0) - Expected(level));
        Uncertainty *= SettleRate;
        Attempts++;
    }

    /// <summary>The level at which this player clears attempts with chance <paramref name="target"/>.</summary>
    public double LevelFor(double target) => Skill - Scale * Math.Log(target / (1.0 - target));

    /// <summary>Sets the estimate so that LevelFor(target) is <paramref name="level"/>, with no evidence behind it.</summary>
    public void Calibrate(double level, double target)
    {
        Skill = level + Scale * Math.Log(target / (1.0 - target));
        Uncertainty = 1.0;
        Attempts = 0;
    }

    /// <summary>Keeps LevelFor(target) inside [low, high]. A player pinned at a bound then banks
    /// no surplus skill that a long losing streak must spend before the level can move.</summary>
    public void ClampTo(double low, double high, double target)
    {
        double offset = Scale * Math.Log(target / (1.0 - target));
        Skill = Math.Clamp(Skill, low + offset, high + offset);
    }

    /// <summary>Lets the estimate move fast again: after a long break, or when a new mechanic appears.</summary>
    public void Forget(double amount) => Uncertainty = Math.Clamp(Uncertainty + amount, 0.0, 1.0);
}
