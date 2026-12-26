# godot-animation in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/animation-tree-and-tween.md` in C#, under the
same headings. Read this when the project has a `.csproj` next to `project.godot`. Targets
Godot 4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot
loads the last compiled assembly.

Contents: 1. play and wait · 2. state machine travel · 3. blend space · 4. tween pop-in ·
imported characters · upper-body layer, recoil, a clip made from another · AnimationTree nodes · AnimatedSprite2D · Tween details · the headless check · C# gotchas

Blocks that hold only methods go inside the node's own class, as in the GDScript.

## 1. Play a clip and continue when it ends

```csharp
using System.Threading.Tasks;
using Godot;

public partial class Fighter : Node2D
{
    private AnimationPlayer _anim;

    public override void _Ready() => _anim = GetNode<AnimationPlayer>("AnimationPlayer");

    public async Task Attack()
    {
        _anim.Play("attack");                      // must not loop, or the signal never comes
        await ToSignal(_anim, AnimationPlayer.SignalName.AnimationFinished);
        _anim.Play("idle");
    }
}
```

Call it as `_ = Attack();` from input code, or `await Attack();` from another async method.

## 2. State machine: travel between states

```csharp
using Godot;

public partial class AnimatedPlayer : CharacterBody2D
{
    // Cached: a string argument would build a new StringName on every call.
    private static readonly StringName Idle = "idle";
    private static readonly StringName Run = "run";

    private AnimationNodeStateMachinePlayback _playback;

    public override void _Ready()
    {
        var tree = GetNode<AnimationTree>("AnimationTree");
        _playback = tree.Get("parameters/playback").As<AnimationNodeStateMachinePlayback>();
    }

    public override void _PhysicsProcess(double delta)
    {
        bool moving = Velocity.Length() > 5f;
        _playback.Travel(moving ? Run : Idle);     // follows the graph's transitions
    }
}
```

## 3. Blend space: blend run direction by a 2D parameter

```csharp
// _tree.TreeRoot is an AnimationNodeBlendSpace2D with idle/run points placed in it.
private static readonly StringName BlendPosition = "parameters/blend_position";

public void UpdateLocomotion(Vector2 inputDir) => _tree.Set(BlendPosition, inputDir);
// If the blend space is instead a child named "Move" in a blend tree or state machine,
// its parameter is "parameters/Move/blend_position".
```

## 4. Tween: pop a UI element in

```csharp
public void PopIn(Control node)
{
    node.PivotOffsetRatio = new Vector2(0.5f, 0.5f);   // scale from the centre, even after resizes
    node.Scale = Vector2.Zero;
    node.Modulate = node.Modulate with { A = 0f };      // Color is a struct: assign a whole one
    Tween tw = CreateTween().SetParallel(true);
    tw.TweenProperty(node, "scale", Vector2.One, 0.2)  // the engine's property name, not "Scale"
        .SetTrans(Tween.TransitionType.Back).SetEase(Tween.EaseType.Out);
    tw.TweenProperty(node, "modulate:a", 1f, 0.2);     // sub-property via ":"
}
```

## Imported characters: clips from other files

```csharp
using Godot;

/// <summary>Clips from animation-only scenes on the same rig, and a clip fitted to a state.</summary>
public static class ImportedClips
{
    public static AnimationLibrary Merge(params PackedScene[] sources)
    {
        var clips = new AnimationLibrary();
        foreach (PackedScene scene in sources)
        {
            Node source = scene.Instantiate();
            if (source.FindChild("AnimationPlayer", true, false) is AnimationPlayer player)
                foreach (StringName libraryName in player.GetAnimationLibraryList())
                {
                    AnimationLibrary library = player.GetAnimationLibrary(libraryName);
                    foreach (StringName clip in library.GetAnimationList())
                        if (!clips.HasAnimation(clip))     // the first file wins a duplicate name
                            clips.AddAnimation(clip, (Animation)library.GetAnimation(clip).Duplicate());
                }
            source.Free();
        }
        return clips;
    }

    /// <summary>Plays the clip so it lasts `seconds` (0: at its own speed).</summary>
    public static void PlayFor(AnimationPlayer anim, StringName clip, double seconds, double blend = 0.1)
    {
        anim.Play(clip, blend);
        double length = anim.GetAnimation(clip).Length;
        anim.SpeedScale = seconds > 0.0 && length > 0.0 ? (float)(length / seconds) : 1f;
    }
}
```

Add the player as a child of the instanced body's root, then
`anim.AddAnimationLibrary("", ImportedClips.Merge(files))`. The importer renames clips that start
or end with `loop` or `cycle`: `Idle_Loop` plays as `Idle` (see the reference).

## Upper-body layer, recoil and a clip made from another

```csharp
using System.Collections.Generic;
using Godot;

/// <summary>Two layers: the state's clip below, a weapon clip on `upperFrom` and every bone under it.</summary>
public static class UpperBodyLayer
{
    public static void Build(AnimationTree tree, Skeleton3D skeleton, string[] bodyClips, string[] upperClips, string upperFrom)
    {
        var graph = new AnimationNodeBlendTree();
        AddChoice(graph, "base", bodyClips);
        AddChoice(graph, "upper", upperClips);
        var layer = new AnimationNodeBlend2 { FilterEnabled = true };
        string path = tree.GetNode(tree.RootNode).GetPathTo(skeleton);   // tracks are "Skeleton3D:bone" from the root
        var pending = new Stack<int>(new[] { skeleton.FindBone(upperFrom) });
        while (pending.Count > 0)
        {
            int bone = pending.Pop();
            layer.SetFilterPath($"{path}:{skeleton.GetBoneName(bone)}", true);
            foreach (int child in skeleton.GetBoneChildren(bone))
                pending.Push(child);
        }
        graph.AddNode("layer", layer);
        graph.ConnectNode("layer", 0, "base");
        graph.ConnectNode("layer", 1, "upper");
        graph.ConnectNode("output", 0, "layer");
        tree.TreeRoot = graph;
        tree.Active = true;
    }

    private static void AddChoice(AnimationNodeBlendTree graph, string name, string[] clips)
    {
        var choice = new AnimationNodeTransition { XfadeTime = 0.12 };
        graph.AddNode(name, choice);
        for (int i = 0; i < clips.Length; i++)
        {
            choice.AddInput(clips[i]);
            graph.AddNode($"{name}_{clips[i]}", new AnimationNodeAnimation { Animation = clips[i] });
            graph.ConnectNode(name, i, $"{name}_{clips[i]}");
        }
    }
}

/// <summary>A kick on one bone after the animation, fading by itself (a model facing +Z leans back).</summary>
[GlobalClass]
public partial class Recoil : SkeletonModifier3D
{
    [Export] public string Bone { get; set; } = "spine_03";
    [Export] public float MaxDegrees { get; set; } = 12f;
    [Export] public float Recovery { get; set; } = 10f;
    public float Amount { get; private set; }

    public void Kick(float strength) => Amount = Mathf.Min(Amount + strength, 1f);

    public override void _ProcessModificationWithDelta(double delta)
    {
        Amount *= Mathf.Exp(-Recovery * (float)delta);
        Skeleton3D skeleton = GetSkeleton();
        int bone = skeleton?.FindBone(Bone) ?? -1;
        if (Amount < 1e-3f || bone < 0)
            return;
        Transform3D global = skeleton.GetBoneGlobalPose(bone);
        var back = new Basis(Vector3.Right, -Mathf.DegToRad(MaxDegrees * Amount));
        int parent = skeleton.GetBoneParent(bone);
        Transform3D parentGlobal = parent >= 0 ? skeleton.GetBoneGlobalPose(parent) : Transform3D.Identity;
        Transform3D local = parentGlobal.AffineInverse() * new Transform3D(back * global.Basis, global.Origin);
        skeleton.SetBonePoseRotation(bone, local.Basis.GetRotationQuaternion());
    }
}

public static class MadeClips
{
    /// <summary>A copy of `source` with one bone's rotation keys replaced ({seconds: rotation}).</summary>
    public static Animation WithNewKeys(Animation source, string trackPath, IReadOnlyDictionary<double, Quaternion> keys)
    {
        var clip = (Animation)source.Duplicate();
        int track = clip.FindTrack(trackPath, Animation.TrackType.Rotation3D);
        while (clip.TrackGetKeyCount(track) > 0)
            clip.TrackRemoveKey(track, 0);
        foreach (var (time, rotation) in keys)
            clip.RotationTrackInsertKey(track, time, rotation);
        return clip;
    }
}
```

Drive the layers with the same parameters as in GDScript (`parameters/base/transition_request`,
`parameters/upper/transition_request`, `parameters/layer/blend_amount`) through `tree.Set()`.
Add the `Recoil` node as a child of the `Skeleton3D`.

## AnimationTree nodes

```csharp
public static void DriveTree(AnimationTree tree)
{
    var sm = tree.Get("parameters/playback").As<AnimationNodeStateMachinePlayback>();
    sm.Travel("attack");                               // finds a path through transitions
    sm.Start("idle");                                  // jump immediately, ignoring transitions
    GD.Print(sm.GetCurrentNode());                     // current state name
    tree.Set("parameters/conditions/is_dead", true);   // an advance condition
    // A OneShot node named "Shot" inside a blend tree. Enums need a cast to become a Variant.
    tree.Set("parameters/Shot/request", (int)AnimationNodeOneShot.OneShotRequest.Fire);
}
```

Parameter paths are the same strings as in GDScript: `"parameters/"`, then each named child,
then the property.

## AnimatedSprite2D (sprite sheets)

```csharp
using Godot;

public partial class Walker : Node2D
{
    private AnimatedSprite2D _sprite;                  // uses a SpriteFrames resource

    public override void _Ready() => _sprite = GetNode<AnimatedSprite2D>("AnimatedSprite2D");

    public void Face(float dir)
    {
        _sprite.FlipH = dir < 0f;
        _sprite.Play("walk");                          // names from the SpriteFrames editor
        // Also: _sprite.Frame, _sprite.SpeedScale, events AnimationFinished and FrameChanged.
    }
}
```

## Tween (create_tween) details

```csharp
public float Progress { get; private set; }

public async Task TweenTour(Node2D obj, Vector2 target, Signal closed)
{
    Tween tw = CreateTween();
    tw.TweenProperty(obj, "position", target, 0.5);              // interpolate a property
    tw.TweenProperty(obj, "modulate:a", 0f, 0.3);                // sub-property
    tw.TweenInterval(0.2);                                       // wait
    tw.TweenCallback(Callable.From(() => GD.Print("done")));     // call a method
    tw.TweenMethod(Callable.From<float>(SetProgress), 0f, 1f, 1.0);  // call a setter over time
    tw.TweenAwait(closed).SetTimeout(5.0);                       // 4.7+: pause until a signal fires
    // closed is, for example, new Signal(dialog, Dialog.SignalName.Closed).

    tw.SetParallel(true);          // later steps run together (default is sequential)
    tw.SetLoops(3);                // repeat (0 = infinite)
    tw.SetTrans(Tween.TransitionType.Sine);
    tw.SetEase(Tween.EaseType.InOut);
    await ToSignal(tw, Tween.SignalName.Finished);
    tw.Kill();                     // cancel early (here it has already finished)
}

private void SetProgress(float value) => Progress = value;
```

`PropertyTweener` chains the same calls in PascalCase: `.SetDelay(0.1)`, `.From(start)`,
`.FromCurrent()`, `.AsRelative()`. `CreateTween()` binds the tween to the node it is called
on; `GetTree().CreateTween()` makes an unbound one.

## The headless check

`assets/test_animation_states.gd` stays GDScript and runs unchanged in a C# project after
`dotnet build`: it instantiates the scene, so a C# script that builds the player or tree in
`_Ready()` is covered, and it only reads engine nodes.

## C# gotchas

- **`The tweened property "Scale" does not exist in object`, then a
  `NullReferenceException` on the chained `.SetTrans()`** → `TweenProperty()` takes the
  engine's property path, not the C# property name, and returns null when it is wrong.
  Write `"scale"`, `"modulate:a"`. `Control.PropertyName.Scale` is a `StringName` and does
  not convert to the `NodePath` parameter (CS1503).
- **`node.Modulate.A = 0f` does not compile (CS1612)** → `Modulate` returns a copy of a
  struct. Assign a whole value: `node.Modulate = node.Modulate with { A = 0f };`.
- **`tree.Set("parameters/Shot/request", AnimationNodeOneShot.OneShotRequest.Fire)` does
  not compile (CS1503)** → C# enums have no implicit conversion to `Variant`. Cast to `int`.
- **`NullReferenceException` on `_playback.Travel()`** → `tree.Get()` returned a nil
  `Variant`, and `.As<AnimationNodeStateMachinePlayback>()` turns that into null: the path is
  wrong or the tree root is not a state machine. Check the path in the tree's Parameters
  list.
- **A character stays in its rest pose and nothing logs an error** → a state-to-clip map used
  the names in the file (`Idle_Loop`), the importer renamed them (`Idle`), and the code skipped
  clips that `HasAnimation()` did not find. Assert in a test that every state's clip exists.
- **A clip change does nothing in a headless run** → Godot loaded the previous assembly.
  Run `dotnet build` first; `--headless` never compiles C#.
