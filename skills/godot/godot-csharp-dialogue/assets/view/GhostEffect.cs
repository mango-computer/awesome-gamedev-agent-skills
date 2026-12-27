using Godot;

namespace Dialogue;

/// <summary>
/// A sample custom effect, `[ghost]…[/ghost]`: letters fade out and back, each at its own pace. To use
/// it, add it to DialogueBoxView.Effects: the view installs it in its text and tells the controller
/// that `ghost` is markup (the core does not count it). Any other effect works the same way: a
/// RichTextEffect with [Tool] and a public `bbcode` field holding its tag name.
/// </summary>
[Tool]
[GlobalClass]
public partial class GhostEffect : RichTextEffect
{
    public string bbcode = "ghost";

    public override bool _ProcessCustomFX(CharFXTransform charFX)
    {
        float speed = charFX.Env.TryGetValue("speed", out Variant value) ? (float)value.AsDouble() : 2f;
        float alpha = 0.35f + 0.65f * Mathf.Abs(Mathf.Sin((float)charFX.ElapsedTime * speed + charFX.RelativeIndex * 0.6f));
        charFX.Color = new Color(charFX.Color, charFX.Color.A * alpha);
        return true;
    }
}
