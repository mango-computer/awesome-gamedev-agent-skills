using Godot;

namespace Dialogue;

/// <summary>The dialogue's numbers as a resource (.tres), to adjust them in the Inspector.</summary>
[GlobalClass]
public partial class DialogueTuningResource : Resource
{
    private static readonly DialogueTuning Defaults = new();

    [Export(PropertyHint.Range, "1,200,1,suffix:chars/s")] public double CharsPerSecond { get; set; } = Defaults.CharsPerSecond;
    [Export(PropertyHint.Range, "0,2,0.01,suffix:s")] public double SentencePause { get; set; } = Defaults.SentencePause;
    [Export(PropertyHint.Range, "0,2,0.01,suffix:s")] public double CommaPause { get; set; } = Defaults.CommaPause;
    [Export(PropertyHint.Range, "0,10,0.1,suffix:s")] public double AutoDelay { get; set; } = Defaults.AutoDelay;
    [Export(PropertyHint.Range, "0,1,0.01,suffix:s")] public double Grace { get; set; } = Defaults.Grace;
    [Export(PropertyHint.Range, "0,500,1")] public int Backlog { get; set; } = Defaults.Backlog;

    public DialogueTuning ToTuning() => new()
    {
        CharsPerSecond = CharsPerSecond, SentencePause = SentencePause, CommaPause = CommaPause,
        AutoDelay = AutoDelay, Grace = Grace, Backlog = Backlog,
    };
}
