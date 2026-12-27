using Godot;
using Godot.Collections;

namespace Dialogue;

/// <summary>Who speaks: its id in the dialogues, the name shown, its color and a portrait per mood.</summary>
[GlobalClass]
public partial class SpeakerResource : Resource
{
    [Export] public string Id { get; set; } = "";
    [Export] public string DisplayName { get; set; } = "";
    [Export] public Color NameColor { get; set; } = Colors.White;
    [Export] public Texture2D Portrait { get; set; }
    /// <summary>Portraits per mood ("happy", "angry"…); a missing one uses Portrait.</summary>
    [Export] public Dictionary<string, Texture2D> Moods { get; set; } = new();

    public Texture2D PortraitFor(string mood) =>
        !string.IsNullOrEmpty(mood) && Moods.TryGetValue(mood, out Texture2D texture) && texture != null ? texture : Portrait;
}
