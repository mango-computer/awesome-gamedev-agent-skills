"""C# versions of the presentation skills: animation, audio, UI, particles, shaders, localization."""
import base64
import json
import re
import struct
import textwrap
from pathlib import Path

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet

ANIMATION = "skills/godot/godot-animation"
AUDIO = "skills/godot/godot-audio"
UI = "skills/godot/godot-ui-control"
PARTICLES = "skills/godot/godot-particles"
SHADERS = "skills/godot/godot-shaders"
LOCALIZATION = "skills/godot/godot-localization"


def cs(skill):
    return skill + "/references/csharp.md"


def asset(skill, name):
    return (ROOT / skill / "assets" / name).read_text(encoding="utf-8")


def clips_gltf(*names):
    """A glTF with one node and a one-second clip per name, as a character kit's animation file."""
    data = struct.pack("<2f", 0, 1) + struct.pack("<6f", 0, 0, 0, 0, 1, 0)
    uri = "data:application/octet-stream;base64," + base64.b64encode(data).decode()
    return json.dumps({
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "Box"}],
        "buffers": [{"byteLength": len(data), "uri": uri}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8},
                        {"buffer": 0, "byteOffset": 8, "byteLength": 24}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR", "min": [0], "max": [1]},
                      {"bufferView": 1, "componentType": 5126, "count": 2, "type": "VEC3"}],
        "animations": [{"name": name, "samplers": [{"input": 0, "output": 1}],
                        "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}
                       for name in names],
    })


def wrap(name, base, body, members=""):
    """A method-only block placed in a class, as a project would hold it."""
    inner = textwrap.indent(textwrap.dedent(members) + body, "    ")
    return ("using System.Collections.Generic;\nusing System.Threading.Tasks;\nusing Godot;\n\n"
            f"public partial class {name} : {base}\n{{\n{inner}}}\n")


class AnimationCSharpExamples(DotnetExampleCase):
    def test_play_travel_blend_tween_and_sprite(self):
        files = {
            "Fighter.cs": csharp_snippet(cs(ANIMATION), "## 1. Play a clip"),
            "AnimatedPlayer.cs": csharp_snippet(cs(ANIMATION), "## 2. State machine"),
            "Locomotion.cs": wrap("Locomotion", "Node", csharp_snippet(cs(ANIMATION), "## 3. Blend space"),
                                  "public AnimationTree _tree;\n"),
            "Hud.cs": wrap("Hud", "Control", csharp_snippet(cs(ANIMATION), "## 4. Tween")),
            "TreeDriver.cs": wrap("TreeDriver", "Node", csharp_snippet(cs(ANIMATION), "## AnimationTree nodes")),
            "Walker.cs": csharp_snippet(cs(ANIMATION), "## AnimatedSprite2D"),
            "TweenSteps.cs": wrap("TweenSteps", "Node2D", csharp_snippet(cs(ANIMATION), "## Tween (create_tween) details")),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class AnimationTests
            {
                static AnimationPlayer Clips(params (string name, float length, bool loop)[] clips)
                {
                    var library = new AnimationLibrary();
                    foreach (var (name, length, loop) in clips)
                        library.AddAnimation(name, new Animation
                        {
                            Length = length,
                            LoopMode = loop ? Animation.LoopModeEnum.Linear : Animation.LoopModeEnum.None,
                        });
                    var anim = new AnimationPlayer { Name = "AnimationPlayer" };
                    anim.AddAnimationLibrary("", library);
                    return anim;
                }

                static AnimationNodeStateMachine Graph(params string[] states)
                {
                    var graph = new AnimationNodeStateMachine();
                    foreach (string state in states)
                        graph.AddNode(state, new AnimationNodeAnimation { Animation = state });
                    return graph;
                }

                [GodotTest]
                public static async Task AttackWaitsForTheClip(TestContext t)
                {
                    var fighter = new Fighter();
                    var anim = Clips(("attack", 0.2f, false), ("idle", 1f, true));
                    fighter.AddChild(anim);
                    t.Scratch.AddChild(fighter);
                    ulong start = Time.GetTicksMsec();
                    Task attack = fighter.Attack();
                    t.Equal("attack", (string)anim.CurrentAnimation, "attack plays first");
                    await attack;
                    t.Equal("idle", (string)anim.CurrentAnimation, "idle after the attack");
                    t.Check(Time.GetTicksMsec() - start >= 150, "waited for the clip to end");
                }

                [GodotTest]
                public static async Task TravelsByVelocity(TestContext t)
                {
                    var player = new AnimatedPlayer();
                    player.AddChild(Clips(("idle", 1f, true), ("run", 1f, true)));
                    var graph = Graph("idle", "run");
                    graph.AddTransition("Start", "idle", new AnimationNodeStateMachineTransition());
                    graph.AddTransition("idle", "run", new AnimationNodeStateMachineTransition());
                    graph.AddTransition("run", "idle", new AnimationNodeStateMachineTransition());
                    var tree = new AnimationTree { Name = "AnimationTree", AnimPlayer = "../AnimationPlayer", TreeRoot = graph };
                    player.AddChild(tree);
                    tree.Active = true;
                    t.Scratch.AddChild(player);
                    var playback = tree.Get("parameters/playback").As<AnimationNodeStateMachinePlayback>();
                    await t.PhysicsFrames(5);
                    t.Equal("idle", (string)playback.GetCurrentNode(), "idle while still");
                    player.Velocity = new Vector2(100, 0);
                    await t.PhysicsFrames(5);
                    t.Equal("run", (string)playback.GetCurrentNode(), "run while moving");
                    player.Velocity = Vector2.Zero;
                    await t.PhysicsFrames(5);
                    t.Equal("idle", (string)playback.GetCurrentNode(), "back to idle");
                }

                [GodotTest]
                public static void RootAndNamedChildParameters(TestContext t)
                {
                    var example = new Locomotion();
                    var tree = new AnimationTree { TreeRoot = new AnimationNodeBlendSpace2D() };
                    example._tree = tree;
                    example.AddChild(tree);
                    t.Scratch.AddChild(example);
                    example.UpdateLocomotion(new Vector2(0.25f, -0.5f));
                    t.Equal(new Vector2(0.25f, -0.5f), tree.Get("parameters/blend_position").AsVector2(), "root blend position");
                    var nested = new AnimationNodeBlendTree();
                    nested.AddNode("Move", new AnimationNodeBlendSpace2D());
                    tree.TreeRoot = nested;
                    tree.Set("parameters/Move/blend_position", new Vector2(-0.75f, 0.5f));
                    t.Equal(new Vector2(-0.75f, 0.5f), tree.Get("parameters/Move/blend_position").AsVector2(), "named child");
                }

                [GodotTest]
                public static async Task PopInScalesAndFades(TestContext t)
                {
                    var hud = new Hud();
                    var panel = new Panel { Size = new Vector2(100, 40) };
                    hud.AddChild(panel);
                    t.Scratch.AddChild(hud);
                    hud.PopIn(panel);
                    t.Check(panel.Scale.Length() < 0.001f && panel.Modulate.A == 0f, $"starts hidden: {panel.Scale} {panel.Modulate.A}");
                    t.Equal(new Vector2(0.5f, 0.5f), panel.PivotOffsetRatio, "pivot at the centre");
                    await t.Seconds(0.35);
                    t.Check(panel.Scale.IsEqualApprox(Vector2.One) && Mathf.IsEqualApprox(panel.Modulate.A, 1f),
                        $"popped in: {panel.Scale} {panel.Modulate.A}");
                }

                [GodotTest]
                public static async Task DriveTreeStartsAndSetsConditions(TestContext t)
                {
                    var actor = new Node();
                    actor.AddChild(Clips(("idle", 1f, true), ("attack", 0.5f, false), ("dead", 1f, false)));
                    var graph = Graph("idle", "attack", "dead");
                    graph.AddTransition("idle", "attack", new AnimationNodeStateMachineTransition());
                    graph.AddTransition("idle", "dead", new AnimationNodeStateMachineTransition
                    {
                        AdvanceCondition = "is_dead",
                        AdvanceMode = AnimationNodeStateMachineTransition.AdvanceModeEnum.Auto,
                    });
                    var tree = new AnimationTree { AnimPlayer = "../AnimationPlayer", TreeRoot = graph };
                    actor.AddChild(tree);
                    tree.Active = true;
                    t.Scratch.AddChild(actor);
                    TreeDriver.DriveTree(tree);
                    t.Check(tree.Get("parameters/conditions/is_dead").AsBool(), "advance condition set");
                    await t.ProcessFrames(5);
                    var playback = tree.Get("parameters/playback").As<AnimationNodeStateMachinePlayback>();
                    t.Equal("dead", (string)playback.GetCurrentNode(), "started in idle, the condition led to dead");
                }

                [GodotTest]
                public static void WalkerFacesAndPlays(TestContext t)
                {
                    var frames = new SpriteFrames();
                    frames.AddAnimation("walk");
                    frames.AddFrame("walk", new PlaceholderTexture2D { Size = new Vector2(8, 8) });
                    var walker = new Walker();
                    walker.AddChild(new AnimatedSprite2D { Name = "AnimatedSprite2D", SpriteFrames = frames });
                    t.Scratch.AddChild(walker);
                    walker.Face(-1f);
                    var sprite = walker.GetNode<AnimatedSprite2D>("AnimatedSprite2D");
                    t.Check(sprite.FlipH && sprite.IsPlaying() && sprite.Animation == "walk", "faces left and walks");
                    walker.Face(1f);
                    t.Check(!sprite.FlipH, "faces right");
                }

                [GodotTest]
                public static async Task TweenTourRunsEveryStep(TestContext t)
                {
                    var steps = new TweenSteps();
                    var obj = new Node2D();
                    var dialog = new Node();
                    dialog.AddUserSignal("closed");
                    steps.AddChild(obj);
                    steps.AddChild(dialog);
                    t.Scratch.AddChild(steps);
                    Engine.TimeScale = 20.0;                 // 3 loops of ~7 s, with the await timing out
                    try
                    {
                        await steps.TweenTour(obj, new Vector2(30, 40), new Signal(dialog, "closed"));
                    }
                    finally
                    {
                        Engine.TimeScale = 1.0;
                    }
                    t.Check(obj.Position.IsEqualApprox(new Vector2(30, 40)) && obj.Modulate.A == 0f, "moved and faded");
                    t.Check(Mathf.IsEqualApprox(steps.Progress, 1f), $"method tweener reached 1: {steps.Progress}");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=7)

    def test_imported_clips_merge_renamed_and_fitted_to_a_state(self):
        files = {
            "ImportedClips.cs": csharp_snippet(cs(ANIMATION), "## Imported characters"),
            "anim/base.gltf": clips_gltf("Idle_Loop", "Roll", "LoopWave"),
            "anim/extra.gltf": clips_gltf("Roll", "Walk-loop", "Spin_cycle"),
        }
        tests = """\
            using System.Linq;
            using System.Threading.Tasks;
            using Godot;

            public class ImportedClipTests
            {
                [GodotTest]
                public static async Task MergedRenamedAndFitted(TestContext t)
                {
                    var body = GD.Load<PackedScene>("res://anim/base.gltf").Instantiate<Node3D>();
                    t.Scratch.AddChild(body);
                    AnimationLibrary clips = ImportedClips.Merge(GD.Load<PackedScene>("res://anim/base.gltf"),
                        GD.Load<PackedScene>("res://anim/extra.gltf"));
                    string names = string.Join(",", clips.GetAnimationList().Select(n => n.ToString()).OrderBy(n => n));
                    t.Equal("Idle,LoopWave,Roll,Spin,Walk", names, "suffixes cut, a duplicate kept once");
                    t.Check(clips.GetAnimation("Idle").LoopMode == Animation.LoopModeEnum.Linear, "Idle_Loop loops");
                    t.Check(clips.GetAnimation("LoopWave").LoopMode == Animation.LoopModeEnum.Linear, "a loop prefix loops");
                    t.Check(clips.GetAnimation("Roll").LoopMode == Animation.LoopModeEnum.None, "Roll does not");
                    var anim = new AnimationPlayer { Name = "Clips" };
                    body.AddChild(anim);                        // tracks resolve from the body's root
                    anim.AddAnimationLibrary("", clips);
                    ImportedClips.PlayFor(anim, "Roll", 0.25);
                    t.Equal(4f, anim.SpeedScale, "a 1 s clip in a 0.25 s state");
                    await t.ProcessFrames(3);
                    Vector3 moved = body.GetNode<Node3D>("Box").Position;
                    t.Check(moved.Y > 0f, $"the clip moves the imported node: {moved}");
                    ImportedClips.PlayFor(anim, "Idle", 0.0);
                    t.Equal(1f, anim.SpeedScale, "no duration: its own speed");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1)

    def test_upper_body_layer_recoil_and_a_made_clip(self):
        files = {"Layers.cs": csharp_snippet(cs(ANIMATION), "## Upper-body layer, recoil")}
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class LayerTests
            {
                static Quaternion Rot(float degrees) => new Quaternion(Vector3.Right, Mathf.DegToRad(degrees));

                // Constant poses: the leg and the arm at fixed angles.
                static Animation Clip(float leg, float arm)
                {
                    var clip = new Animation { Length = 1f, LoopMode = Animation.LoopModeEnum.Linear };
                    foreach (var (bone, degrees) in new[] { ("leg", leg), ("arm", arm) })
                    {
                        int track = clip.AddTrack(Animation.TrackType.Rotation3D);
                        clip.TrackSetPath(track, $"Skeleton3D:{bone}");
                        clip.RotationTrackInsertKey(track, 0.0, Rot(degrees));
                    }
                    return clip;
                }

                static float Degrees(Skeleton3D skeleton, string bone)
                {
                    Quaternion q = skeleton.GetBonePoseRotation(skeleton.FindBone(bone));
                    return Mathf.RadToDeg(q.GetAngle()) * Mathf.Sign(q.X);
                }

                [GodotTest]
                public static async Task LegsBelowArmsAboveAKickAndANewClip(TestContext t)
                {
                    var body = new Node3D();
                    t.Scratch.AddChild(body);
                    var skeleton = new Skeleton3D { Name = "Skeleton3D" };
                    body.AddChild(skeleton);
                    foreach (string bone in new[] { "root", "leg", "spine", "arm" })
                        skeleton.AddBone(bone);
                    skeleton.SetBoneParent(1, 0);
                    skeleton.SetBoneParent(2, 0);
                    skeleton.SetBoneParent(3, 2);
                    var clips = new AnimationLibrary();
                    clips.AddAnimation("Walk", Clip(30f, 40f));
                    clips.AddAnimation("Hold", Clip(-50f, -60f));
                    clips.AddAnimation("Step", MadeClips.WithNewKeys(clips.GetAnimation("Walk"), "Skeleton3D:leg",
                        new Dictionary<double, Quaternion> { [0.0] = Rot(5f), [0.5] = Rot(25f) }));
                    var tree = new AnimationTree();
                    body.AddChild(tree);
                    tree.AddAnimationLibrary("", clips);
                    UpperBodyLayer.Build(tree, skeleton, new[] { "Walk", "Step" }, new[] { "Hold" }, "spine");
                    tree.Set("parameters/base/transition_request", "Walk");
                    tree.Set("parameters/upper/transition_request", "Hold");
                    tree.Set("parameters/layer/blend_amount", 1f);
                    await t.ProcessFrames(5);
                    t.Check(Mathf.Abs(Degrees(skeleton, "leg") - 30f) < 0.5f, $"the leg walks: {Degrees(skeleton, "leg"):0.0}");
                    t.Check(Mathf.Abs(Degrees(skeleton, "arm") + 60f) < 0.5f, $"the arm holds: {Degrees(skeleton, "arm"):0.0}");
                    tree.Set("parameters/layer/blend_amount", 0f);
                    await t.ProcessFrames(2);
                    t.Check(Mathf.Abs(Degrees(skeleton, "arm") - 40f) < 0.5f, $"without the layer the arm walks: {Degrees(skeleton, "arm"):0.0}");
                    var recoil = new Recoil { Bone = "spine" };
                    skeleton.AddChild(recoil);
                    float leaned = 0f;
                    skeleton.SkeletonUpdated += () => leaned = Mathf.Min(leaned, skeleton.GetBoneGlobalPose(2).Basis.Y.Z);
                    recoil.Kick(1f);
                    await t.ProcessFrames(3);
                    t.Check(leaned < -0.1f, $"the kick leans the spine back: {leaned:0.000}");
                    // Real time: a headless run without --fixed-fps draws frames as fast as it can.
                    await body.ToSignal(body.GetTree().CreateTimer(1.0), SceneTreeTimer.SignalName.Timeout);
                    t.Check(recoil.Amount < 0.01f, $"and fades: {recoil.Amount:0.000}");
                    Animation step = clips.GetAnimation("Step");
                    t.Equal(2, step.TrackGetKeyCount(step.FindTrack("Skeleton3D:leg", Animation.TrackType.Rotation3D)), "the leg has its new keys");
                    t.Check(step.FindTrack("Skeleton3D:arm", Animation.TrackType.Rotation3D) >= 0, "the arm keeps its track");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1)

    def test_animation_check_reads_a_csharp_scene(self):
        player = """\
            using Godot;

            public partial class Player : Node
            {
                public override void _Ready()
                {
                    var anim = new AnimationPlayer { Name = "AnimationPlayer" };
                    var library = new AnimationLibrary();
                    foreach (string clip in new[] { "idle", "run", "attack" })
                        library.AddAnimation(clip, new Animation());
                    anim.AddAnimationLibrary("", library);
                    AddChild(anim);
                    var graph = new AnimationNodeStateMachine();
                    foreach (string state in new[] { "idle", "run" })
                        graph.AddNode(state, new AnimationNodeAnimation { Animation = state });
                    graph.AddTransition("idle", "run", new AnimationNodeStateMachineTransition());
                    var tree = new AnimationTree { Name = "AnimationTree", AnimPlayer = "../AnimationPlayer", TreeRoot = graph };
                    AddChild(tree);
                    tree.Active = true;
                }
            }
        """
        files = {
            "Player.cs": textwrap.dedent(player),
            "player.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://Player.cs" id="1"]\n'
                           '[node name="Player" type="Node"]\nscript = ExtResource("1")\n',
            "tests/test_animation_states.gd": asset(ANIMATION, "test_animation_states.gd"),
        }
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", "res://tests/test_animation_states.gd")
            self.assertEqual(code, 0, log)
            self.assertIn("animation checks failed: 0", log)
        files["Player.cs"] = files["Player.cs"].replace("graph.AddTransition", "// graph.AddTransition")
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", "res://tests/test_animation_states.gd")
            self.assertEqual(code, 1, log)
            self.assertIn("FAIL enabled path from 'idle' to 'run'", log)


AUDIO_HELPERS = """\
    static AudioStreamWav Tone(double seconds) => new AudioStreamWav
    {
        Format = AudioStreamWav.FormatEnum.Format16Bits,
        MixRate = 22050,
        Data = new byte[(int)(22050 * seconds) * 2],
        LoopMode = AudioStreamWav.LoopModeEnum.Forward,
        LoopEnd = (int)(22050 * seconds),
    };

    static AudioStreamPlayer Player(string name, AudioStream stream = null) =>
        new AudioStreamPlayer { Name = name, Stream = stream ?? Tone(2.0) };
"""


class AudioCSharpExamples(DotnetExampleCase):
    def test_patterns_and_reference(self):
        files = {
            "HitSounds.cs": csharp_snippet(cs(AUDIO), "## 1. One-shot SFX"),
            "BusVolume.cs": wrap("BusVolume", "Node", csharp_snippet(cs(AUDIO), "## 2. Volume slider")),
            "MusicPlayer.cs": csharp_snippet(cs(AUDIO), "## 3. Crossfade"),
            "SongClock.cs": csharp_snippet(cs(AUDIO), "## 4. Song time"),
            "Variants.cs": wrap("Variants", "Node", csharp_snippet(cs(AUDIO), "## 5. Variants")),
            "BusTour.cs": wrap("BusTour", "Node", "public static void Tour(int atPosition, int effectIdx)\n{\n"
                               + textwrap.indent(csharp_snippet(cs(AUDIO), "## AudioServer API"), "    ") + "}\n"),
            "BeatClock.cs": csharp_snippet(cs(AUDIO), "## Sync-to-beat recipe"),
        }
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class AudioTests
            {
        """ + AUDIO_HELPERS + """
                [GodotTest]
                public static void HitsOverlapWithPitchVariation(TestContext t)
                {
                    var sounds = new HitSounds();
                    var sfx = Player("Sfx");
                    sounds.AddChild(sfx);
                    t.Scratch.AddChild(sounds);
                    t.Equal(4, sfx.MaxPolyphony, "polyphony raised in _Ready");
                    for (int i = 0; i < 3; i++)
                    {
                        sounds.PlayHit();
                        t.Check(sfx.PitchScale >= 0.95f && sfx.PitchScale <= 1.05f, $"pitch {sfx.PitchScale}");
                    }
                    t.Check(sfx.Playing, "playing");
                }

                [GodotTest]
                public static void BusVolumeMutesAtZero(TestContext t)
                {
                    AudioServer.AddBus();
                    int bus = AudioServer.BusCount - 1;
                    AudioServer.SetBusName(bus, "TestMusic");
                    BusVolume.SetBusVolume("TestMusic", 0.5f);
                    t.Check(Mathf.IsEqualApprox(AudioServer.GetBusVolumeLinear(bus), 0.5f) && !AudioServer.IsBusMute(bus), "half volume");
                    BusVolume.SetBusVolume("TestMusic", 0f);
                    t.Check(AudioServer.IsBusMute(bus) && Mathf.IsEqualApprox(AudioServer.GetBusVolumeLinear(bus), 0.5f), "muted, volume kept");
                    BusVolume.SetBusVolume("TestMusic", 1f);
                    t.Check(!AudioServer.IsBusMute(bus) && Mathf.IsEqualApprox(AudioServer.GetBusVolumeDb(bus), 0f), "full volume");
                    BusVolume.SetBusVolume("Nope", 0.5f);   // reports an error and changes nothing
                    AudioServer.RemoveBus(bus);
                }

                [GodotTest]
                public static async Task CrossfadeStopsTheOldSong(TestContext t)
                {
                    var music = new MusicPlayer();
                    AudioStreamPlayer first = Player("MusicA"), second = Player("MusicB");
                    music.AddChild(first);
                    music.AddChild(second);
                    t.Scratch.AddChild(music);
                    first.Play();
                    var next = Tone(1.0);
                    music.CrossfadeTo(next, 0.2);
                    t.Check(second.Playing && second.Stream == next && second.VolumeDb == -40f, "new song starts quiet");
                    await t.Seconds(0.4);
                    t.Check(!first.Playing && second.Playing && Mathf.IsEqualApprox(second.VolumeDb, 0f),
                        $"old stopped, new at full volume: {first.Playing} {second.Playing} {second.VolumeDb}");
                    var third = Tone(1.5);
                    music.CrossfadeTo(third, 0.2);
                    await t.Seconds(0.4);
                    t.Check(first.Playing && first.Stream == third && !second.Playing, "the players swapped roles");
                }

                [GodotTest]
                public static async Task SongTimeAdvances(TestContext t)
                {
                    var clock = new SongClock();
                    var music = Player("Music");
                    clock.AddChild(music);
                    t.Scratch.AddChild(clock);
                    music.Play();
                    await t.ProcessFrames(2);
                    double start = clock.SongTime();
                    await t.Seconds(0.3);
                    double moved = clock.SongTime() - start;
                    t.Check(moved > 0.2 && moved < 0.45, $"song time moved {moved}");
                }

                [GodotTest]
                public static void VariantsAvoidRepeats(TestContext t)
                {
                    var randomizer = Variants.MakeVariants(new AudioStream[] { Tone(0.1), Tone(0.1), Tone(0.1) });
                    t.Equal(3, randomizer.StreamsCount, "three streams");
                    t.Equal(AudioStreamRandomizer.PlaybackModeEnum.RandomNoRepeats, randomizer.PlaybackMode, "no repeats");
                    t.Check(Mathf.IsEqualApprox(randomizer.RandomPitch, 1.1f) && Mathf.IsEqualApprox(randomizer.RandomVolumeOffsetDb, 2f), "ranges");
                }

                [GodotTest]
                public static void AudioServerTour(TestContext t)
                {
                    int before = AudioServer.BusCount;
                    AudioServer.AddBus();
                    int music = AudioServer.BusCount - 1;
                    AudioServer.SetBusName(music, "Music");
                    BusTour.Tour(-1, 0);
                    t.Check(AudioServer.IsBusMute(music) && AudioServer.IsBusSolo(music), "mute and solo");
                    t.Check(Mathf.IsEqualApprox(AudioServer.GetBusVolumeLinear(music), 0.8f), "volume 0.8");
                    t.Check(AudioServer.GetBusEffectCount(music) == 1 && !AudioServer.IsBusEffectEnabled(music, 0), "reverb added, disabled");
                    t.Equal("Master", (string)AudioServer.GetBusSend(music), "sends to Master");
                    t.Equal(before + 2, AudioServer.BusCount, "the tour added a bus");
                    AudioServer.RemoveBus(AudioServer.BusCount - 1);
                    AudioServer.RemoveBus(music);
                }

                [GodotTest]
                public static async Task BeatsArriveInOrder(TestContext t)
                {
                    var clock = new BeatClock();
                    var music = Player("Music");
                    clock.AddChild(music);
                    var beats = new List<int>();
                    clock.Beat += beat => beats.Add(beat);
                    t.Scratch.AddChild(clock);
                    music.Play();
                    await t.Seconds(1.3);
                    t.Equal("0,1,2", string.Join(",", beats), "one signal per beat at 120 BPM");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=7, allowed_errors="No audio bus named Nope")

    def test_bus_check_reads_csharp_sources(self):
        files = {
            "default_bus_layout.tres": ('[gd_resource type="AudioBusLayout" format=3]\n\n[resource]\n'
                                        'bus/1/name = &"SFX"\nbus/1/solo = false\nbus/1/mute = false\n'
                                        'bus/1/bypass_fx = false\nbus/1/volume_db = 0.0\nbus/1/send = &"Master"\n'),
            "Sfx.cs": textwrap.dedent("""\
                using Godot;

                public partial class Sfx : Node
                {
                    // Bus = "Nothing"
                    /* GetBusIndex("Nope")
                       Bus = "AlsoNothing" */
                    private const string Note = "Bus = \\"Example\\"";
                    private const char Quote = '"';

                    public override void _Ready()
                    {
                        var player = new AudioStreamPlayer { Bus = "SFX" };  // Bus = "Missing"
                        AddChild(player);
                        GD.Print(AudioServer.GetBusIndex("Master"), Note, Quote);
                    }
                }
            """),
            "sfx.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://Sfx.cs" id="1"]\n'
                        '[node name="Sfx" type="Node"]\nscript = ExtResource("1")\n'
                        '[node name="Player" type="AudioStreamPlayer" parent="."]\nbus = &"SFX"\n',
            "tests/check_audio_buses.gd": asset(AUDIO, "check_audio_buses.gd"),
        }
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", "res://tests/check_audio_buses.gd")
            self.assertEqual(code, 0, log)
            self.assertIn("buses in layout: Master, SFX; unknown bus references: 0", log)
        files["Other.cs"] = textwrap.dedent("""\
            using Godot;

            public partial class Other : Node
            {
                public void Route(AudioStreamPlayer player)
                {
                    player.Bus = "Music";
                    GD.Print(AudioServer.GetBusIndex( "Voice"));
                }
            }
        """)
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", "res://tests/check_audio_buses.gd")
            self.assertEqual(code, 1, log)
            self.assertIn("unknown bus references: 2", log)
            self.assertIn('res://Other.cs:7: unknown audio bus "Music"', log)
            self.assertIn('res://Other.cs:8: unknown audio bus "Voice"', log)


def menu_scene(offset_left=100, script=True):
    """ui/main_menu.tscn: a Full Rect root holding Pattern 2's menu."""
    menu_script = 'script = ExtResource("menu")\n' if script else ""
    return (
        '[gd_scene format=3]\n'
        '[ext_resource type="Script" path="res://FullRectPanel.cs" id="panel"]\n'
        '[ext_resource type="Script" path="res://MainMenu.cs" id="menu"]\n'
        '[node name="Root" type="Control"]\nscript = ExtResource("panel")\n'
        f'[node name="Menu" type="VBoxContainer" parent="."]\noffset_left = {offset_left}.0\noffset_top = 100.0\n'
        f'offset_right = {offset_left + 200}.0\noffset_bottom = 200.0\n{menu_script}'
        '[node name="PlayButton" type="Button" parent="Menu"]\ntext = "Play"\n'
        '[node name="QuitButton" type="Button" parent="Menu"]\ntext = "Quit"\n')


class UiControlCSharpExamples(DotnetExampleCase):
    def ui_files(self):
        return {
            "FullRectPanel.cs": csharp_snippet(cs(UI), "## 1. Full Rect"),
            "MainMenu.cs": csharp_snippet(cs(UI), "## 2. A menu"),
            "Toolbar.cs": wrap("Toolbar", "HBoxContainer", csharp_snippet(cs(UI), "## 3. One child")),
            "tests/UiLayoutTests.cs": csharp_snippet(cs(UI), "## 4. Headless layout test"),
            "ui/main_menu.tscn": menu_scene(),
            "game.tscn": '[gd_scene format=3]\n[node name="Game" type="Node"]\n',
        }

    def test_patterns_and_reference(self):
        files = self.ui_files()
        files.update({
            "SizeFlagsSheet.cs": wrap("SizeFlagsSheet", "Node", "public static void Apply(Control control)\n{\n"
                                      + textwrap.indent(csharp_snippet(cs(UI), "## Size flags"), "    ") + "}\n"),
            "ThemeSheet.cs": wrap("ThemeSheet", "Node", "public static void Style(Control control)\n{\n"
                                  + textwrap.indent(csharp_snippet(cs(UI), "## Theme and StyleBox"), "    ") + "}\n"),
            "Overrides.cs": wrap("Overrides", "VBoxContainer", "public void Apply(StyleBox myStylebox)\n{\n"
                                 + textwrap.indent(csharp_snippet(cs(UI), "## Theme and StyleBox", 1), "    ") + "}\n"),
            "FocusSheet.cs": wrap("FocusSheet", "Node", "public static void Wire(Control control, Control nextButton, Control other)\n{\n"
                                  + textwrap.indent(csharp_snippet(cs(UI), "## Focus navigation"), "    ") + "}\n"),
        })
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class UiTests
            {
                [GodotTest]
                public static void FullRectResetsOffsets(TestContext t)
                {
                    var parent = new Control { Size = new Vector2(400, 300) };
                    var panel = new FullRectPanel { Position = new Vector2(10, 20), Size = new Vector2(50, 50) };
                    parent.AddChild(panel);
                    t.Scratch.AddChild(parent);
                    t.Check(panel.AnchorLeft == 0f && panel.AnchorTop == 0f && panel.AnchorRight == 1f && panel.AnchorBottom == 1f, "anchors 0..1");
                    t.Check(panel.OffsetLeft == 0f && panel.OffsetTop == 0f && panel.OffsetRight == 0f && panel.OffsetBottom == 0f, "offsets reset");
                    t.Equal(new Vector2(400, 300), panel.Size, "fills the parent");
                }

                [GodotTest]
                public static async Task MenuFocusesFirstAndStartsTheGame(TestContext t)
                {
                    var menu = new MainMenu();
                    var play = new Button { Name = "PlayButton", Text = "Play" };
                    menu.AddChild(play);
                    menu.AddChild(new Button { Name = "QuitButton", Text = "Quit" });
                    t.Scratch.AddChild(menu);
                    t.Check(menu.GetViewport().GuiGetFocusOwner() == play, "first button has focus");
                    play.EmitSignal(BaseButton.SignalName.Pressed);
                    await t.ProcessFrames(2);
                    t.Check(t.Tree.CurrentScene?.Name == "Game", "Play changes the scene");
                    t.Tree.UnloadCurrentScene();
                }

                [GodotTest]
                public static async Task SpacerTakesTheLeftoverSpace(TestContext t)
                {
                    var bar = new Toolbar { Size = new Vector2(300, 30) };
                    var label = new Label { Name = "Label", Text = "Hi" };
                    var spacer = new Control { Name = "Spacer" };
                    bar.AddChild(label);
                    bar.AddChild(spacer);
                    t.Scratch.AddChild(bar);
                    await t.ProcessFrames(2);
                    t.Equal(label.GetCombinedMinimumSize().X, label.Size.X, "label keeps its minimum width");
                    t.Check(Mathf.IsEqualApprox(spacer.Position.X + spacer.Size.X, 300f) && spacer.Size.X > 200f,
                        $"spacer fills the rest: {spacer.Position} {spacer.Size}");
                }

                [GodotTest]
                public static void SizeFlagsSheetSetsFlags(TestContext t)
                {
                    var control = new Control();
                    SizeFlagsSheet.Apply(control);
                    t.Equal(Control.SizeFlags.ShrinkCenter, control.SizeFlagsHorizontal, "last horizontal flag");
                    t.Equal(Control.SizeFlags.ShrinkEnd, control.SizeFlagsVertical, "vertical flag");
                    t.Equal(2f, control.SizeFlagsStretchRatio, "stretch ratio");
                    control.Free();
                }

                [GodotTest]
                public static void ThemeReachesChildren(TestContext t)
                {
                    var root = new Control();
                    var button = new Button();
                    root.AddChild(button);
                    t.Scratch.AddChild(root);
                    ThemeSheet.Style(root);
                    t.Equal(Colors.White, button.GetThemeColor("font_color"), "font colour");
                    t.Equal(18, button.GetThemeFontSize("font_size"), "font size");
                    var normal = button.GetThemeStylebox("normal") as StyleBoxFlat;
                    t.Check(normal != null && normal.BgColor == new Color(0.1f, 0.1f, 0.15f) && normal.CornerRadiusTopLeft == 8
                        && normal.ContentMarginLeft == 12f, "stylebox");
                }

                [GodotTest]
                public static void OverridesWinAndCanBeRemoved(TestContext t)
                {
                    var box = new Overrides();
                    t.Scratch.AddChild(box);
                    var flat = new StyleBoxFlat();
                    box.Apply(flat);
                    t.Equal(24, box.GetThemeFontSize("font_size"), "font size override");
                    t.Equal(16, box.GetThemeConstant("separation"), "separation override");
                    t.Check(box.GetThemeStylebox("panel") == flat, "stylebox override");
                    t.Check(!box.HasThemeColorOverride("font_color"), "colour override removed");
                }

                [GodotTest]
                public static async Task ExplicitNeighboursWin(TestContext t)
                {
                    var box = new VBoxContainer();
                    var buttons = new Button[4];
                    for (int i = 0; i < 4; i++)
                        box.AddChild(buttons[i] = new Button { Text = $"{i}", FocusMode = Control.FocusModeEnum.Click });
                    t.Scratch.AddChild(box);
                    await t.ProcessFrames(1);
                    for (int i = 1; i < 4; i++)
                        buttons[i].FocusMode = Control.FocusModeEnum.All;
                    FocusSheet.Wire(buttons[0], buttons[2], buttons[3]);
                    t.Check(buttons[0].FocusMode == Control.FocusModeEnum.All && buttons[0].HasFocus(), "focusable and focused");
                    Input.ParseInputEvent(new InputEventAction { Action = "ui_down", Pressed = true });
                    await t.ProcessFrames(2);
                    t.Check(buttons[2].HasFocus(), "ui_down follows FocusNeighborBottom past the button below");
                    buttons[0].GrabFocus();
                    Input.ParseInputEvent(new InputEventAction { Action = "ui_focus_next", Pressed = true });
                    await t.ProcessFrames(2);
                    t.Check(buttons[3].HasFocus(), "Tab follows FocusNext");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=8)  # 7 here + the published UiLayoutTests

    def test_layout_test_reports_off_screen_controls_and_missing_focus(self):
        files = self.ui_files()
        files["ui/main_menu.tscn"] = menu_scene(offset_left=1100, script=False)
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", "res://tests/GodotTestRunner.cs", "--", "--filter", "UiLayoutTests")
        self.assertEqual(code, 1, log)
        self.assertIn("Menu off-screen at (1152, 648)", log)
        self.assertIn("Menu/QuitButton off-screen at (1152, 864)", log)
        self.assertIn("nothing has focus at (1536, 648)", log)


PARTICLE_SCENE = """\
    [gd_scene format=3]
    [ext_resource type="Script" path="res://Fx.cs" id="fx"]
    [ext_resource type="Script" path="res://HitSparks.cs" id="sparks"]
    [ext_resource type="Script" path="res://Smoke.cs" id="smoke"]
    [sub_resource type="ParticleProcessMaterial" id="spark"]
    gravity = Vector3(0, 98, 0)
    initial_velocity_min = 40.0
    initial_velocity_max = 60.0
    [sub_resource type="ParticleProcessMaterial" id="smoke"]
    gravity = Vector3(0, -2, 0)
    color = Color(0.5, 0.5, 0.5, 1)
    [sub_resource type="StandardMaterial3D" id="mat"]
    vertex_color_use_as_albedo = true
    billboard_mode = 3
    [sub_resource type="QuadMesh" id="quad"]
    material = SubResource("mat")
    [node name="FX" type="Node3D"]
    script = ExtResource("fx")
    [node name="Sparks" type="GPUParticles2D" parent="."]
    one_shot = true
    explosiveness = 1.0
    process_material = SubResource("spark")
    script = ExtResource("sparks")
    [node name="Smoke" type="GPUParticles3D" parent="."]
    process_material = SubResource("smoke")
    draw_pass_1 = SubResource("quad")
    script = ExtResource("smoke")
"""


class ParticlesCSharpExamples(DotnetExampleCase):
    def test_burst_spawn_pool_intensity_dust_and_conversion(self):
        files = {
            "HitSparks.cs": csharp_snippet(cs(PARTICLES), "## 1. A one-shot burst", 0),
            "SparkSpawner.cs": csharp_snippet(cs(PARTICLES), "## 1. A one-shot burst", 1),
            "FxPool.cs": csharp_snippet(cs(PARTICLES), "## 2. A small pool"),
            "ParticleUtils.cs": wrap("ParticleUtils", "Node", "\n".join(csharp_snippet(cs(PARTICLES), heading) for heading in (
                "## 3. Change intensity", "## 4. A 3D emitter", "## 5. Swap a GPU emitter"))),
            "fx/hit_sparks.tscn": (
                '[gd_scene format=3]\n[ext_resource type="Script" path="res://HitSparks.cs" id="1"]\n'
                '[sub_resource type="ParticleProcessMaterial" id="spark"]\n'
                '[node name="HitSparks" type="GPUParticles2D"]\nemitting = false\none_shot = true\n'
                'explosiveness = 1.0\nlifetime = 0.2\nprocess_material = SubResource("spark")\nscript = ExtResource("1")\n'),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class ParticleTests
            {
                [GodotTest]
                public static async Task BurstStartsAndFreesItself(TestContext t)
                {
                    var burst = new HitSparks
                    {
                        OneShot = true, Explosiveness = 1f, Lifetime = 0.2, Emitting = false,
                        ProcessMaterial = new ParticleProcessMaterial(),
                    };
                    t.Scratch.AddChild(burst);
                    t.Check(burst.Emitting, "burst started in _Ready()");
                    for (int i = 0; i < 120 && GodotObject.IsInstanceValid(burst); i++)
                        await t.ProcessFrames(1);
                    t.Check(!GodotObject.IsInstanceValid(burst), "one-shot burst freed itself on Finished");
                }

                [GodotTest]
                public static async Task SparksGoToTheLevelNotTheEnemy(TestContext t)
                {
                    var level = new Node2D { Name = "Level" };
                    t.Tree.Root.AddChild(level);
                    t.Tree.CurrentScene = level;
                    var enemy = new SparkSpawner { Position = new Vector2(100, 0) };
                    level.AddChild(enemy);
                    enemy.SpawnSparks(new Vector2(5, 6));
                    var fx = level.GetChild(1) as HitSparks;
                    t.Check(fx != null && fx.GlobalPosition == new Vector2(5, 6) && fx.Emitting, "spawned in the level at the hit");
                    enemy.QueueFree();
                    await t.ProcessFrames(2);
                    t.Check(GodotObject.IsInstanceValid(fx), "the effect outlives the enemy");
                    t.Tree.CurrentScene = null;
                    level.Free();
                }

                [GodotTest]
                public static void PoolReusesItsCopies(TestContext t)
                {
                    var template = new GpuParticles2D { OneShot = true, ProcessMaterial = new ParticleProcessMaterial() };
                    var effect = new PackedScene();
                    effect.Pack(template);
                    template.Free();
                    var pool = new FxPool { Effect = effect, Size = 2 };
                    t.Scratch.AddChild(pool);
                    t.Check(pool.GetChildCount() == 2 && !pool.GetChild<GpuParticles2D>(0).Emitting, "idle copies prepared");
                    pool.Play(new Vector2(10, 20));
                    pool.Play(new Vector2(30, 40));
                    pool.Play(new Vector2(50, 60));
                    var first = pool.GetChild<GpuParticles2D>(0);
                    t.Check(first.GlobalPosition == new Vector2(50, 60) && first.Emitting, $"reused the first copy: {first.GlobalPosition}");
                }

                [GodotTest]
                public static async Task IntensityDustAndConversion(TestContext t)
                {
                    var utils = new ParticleUtils();
                    var rain = new GpuParticles2D { Name = "Rain", Amount = 200 };
                    utils.AddChild(rain);
                    t.Scratch.AddChild(utils);
                    utils.SetRain(1.5f);
                    utils.SetRain(0.25f);
                    t.Check(rain.AmountRatio == 0.25f && rain.Amount == 200, $"SetRain changed {rain.AmountRatio} / {rain.Amount}");
                    GpuParticles3D dust = ParticleUtils.MakeDust();
                    var draw = dust.DrawPass1.SurfaceGetMaterial(0) as StandardMaterial3D;
                    t.Check(draw != null && draw.VertexColorUseAsAlbedo && draw.BillboardMode == BaseMaterial3D.BillboardModeEnum.Particles,
                        "dust draw material is set up for particle colour");
                    t.Check(((ParticleProcessMaterial)dust.ProcessMaterial).Color == new Color(0.8f, 0.7f, 0.6f) && dust.Amount == 32, "dust settings");
                    dust.Free();
                    var gpu = new GpuParticles2D
                    {
                        Name = "Sparks", Position = new Vector2(30, 40), Amount = 40,
                        ProcessMaterial = new ParticleProcessMaterial { InitialVelocityMax = 120f },
                    };
                    utils.AddChild(gpu);
                    CpuParticles2D cpu = ParticleUtils.ToCpu(gpu);
                    await t.ProcessFrames(1);
                    t.Check(cpu.Position == new Vector2(30, 40) && cpu.Name == "Sparks" && cpu.Amount == 40 && cpu.GetParent() == utils,
                        $"ToCpu lost {cpu.Position} {cpu.Name} {cpu.Amount}");
                    t.Check(cpu.GetParamMax(CpuParticles2D.Parameter.InitialLinearVelocity) == 120f && !GodotObject.IsInstanceValid(gpu),
                        "copied the velocity and freed the GPU emitter");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=4)

    def test_particle_check_reads_emitters_with_csharp_scripts(self):
        scripts = {
            "Fx.cs": "using Godot;\n\npublic partial class Fx : Node3D\n{\n}\n",
            "Smoke.cs": "using Godot;\n\npublic partial class Smoke : GpuParticles3D\n{\n}\n",
            "HitSparks.cs": csharp_snippet(cs(PARTICLES), "## 1. A one-shot burst", 0),
            "tests/check_particles.gd": asset(PARTICLES, "check_particles.gd"),
        }
        scene = textwrap.dedent(PARTICLE_SCENE)
        with self.dotnet_project(dict(scripts, **{"fx.tscn": scene})) as project:
            code, log = project.godot("--script", "res://tests/check_particles.gd", "--", "res://fx.tscn")
            self.assertEqual(code, 0, log)
            self.assertIn("particle problems: 0, warnings: 0 (emitters: 2)", log)
        broken = scene.replace('process_material = SubResource("spark")\n', "")
        self.assertNotEqual(broken, scene)
        with self.dotnet_project(dict(scripts, **{"fx.tscn": broken})) as project:
            code, log = project.godot("--script", "res://tests/check_particles.gd", "--", "res://fx.tscn")
            self.assertEqual(code, 1, log)
            self.assertIn("Sparks (GPUParticles2D) emits nothing", log)


def published_shaders():
    """Every ```glsl block of godot-shaders; reference fragments get a spatial header."""
    shaders = {}
    for doc in ("SKILL.md", "references/shading-language.md"):
        text = (ROOT / SHADERS / doc).read_text(encoding="utf-8")
        for index, block in enumerate(re.findall(r"```glsl\n(.*?)```", text, re.S)):
            if not block.startswith("shader_type"):
                block = "shader_type spatial;\n" + block
            shaders[f"shaders/{Path(doc).stem}_{index}.gdshader"] = block
    return shaders


class ShadersCSharpExamples(DotnetExampleCase):
    def test_uniforms_from_code(self):
        files = {
            "Water.cs": wrap("Water", "Sprite2D", csharp_snippet(cs(SHADERS), "## Core workflow")),
            "fx/scroll.gdshader": published_shaders()["shaders/SKILL_0.gdshader"],
        }
        tests = """\
            using Godot;

            public class ShaderParameterTests
            {
                [GodotTest]
                public static void SetAndReadScrollSpeed(TestContext t)
                {
                    var material = new ShaderMaterial { Shader = t.Load<Shader>("res://fx/scroll.gdshader") };
                    var water = new Water { Material = material };
                    t.Scratch.AddChild(water);
                    water.SetScrollSpeed(0.5f);
                    t.Equal(0.5f, water.ScrollSpeed(), "read back through the helper");
                    t.Equal(0.5f, material.GetShaderParameter("scroll_speed").AsSingle(), "stored under the uniform's name");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1)

    def test_compile_check_compiles_every_published_shader_and_reports_a_broken_one(self):
        files = published_shaders()
        files["tests/CompileShaders.cs"] = csharp_snippet(cs(SHADERS), "## 4. Headless compile check")
        # hint_normal_roughness_texture exists only on Forward+; the harness defaults to Compatibility.
        forward_plus = '[rendering]\nrenderer/rendering_method="forward_plus"\n'
        with self.dotnet_project(files, forward_plus) as project:
            code, log = project.godot("--script", "res://tests/CompileShaders.cs")
        self.assertEqual(code, 0, log)
        self.assertIn(f"Compiled {len(published_shaders())} shaders", log)
        self.assertIn("compiling res://shaders/SKILL_2.gdshader", log)
        self.assertNotRegex(log, "SHADER ERROR|Shader compilation failed")
        files["shaders/sub/broken.gdshader"] = "shader_type spatial;\nvoid fragment() { COLOR = vec4(1.0); }\n"
        with self.dotnet_project(files, forward_plus) as project:
            code, log = project.godot("--script", "res://tests/CompileShaders.cs")
        self.assertIn("compiling res://shaders/sub/broken.gdshader", log)
        self.assertIn("SHADER ERROR", log)
        self.assertIn(f"Compiled {len(published_shaders()) + 1} shaders", log)


TRANSLATIONS = {
    "i18n/text.csv": """\
        keys,?plural,?context,en,es,_notes
        GREET,,,"Hello, {name}!","¡Hola, {name}!",shown on the title screen
        COIN,COINS,,{n} coin,{n} moneda,
        ,,,{n} coins,{n} monedas,
        CLOSE,,Door,Close,Cerrar,
        MENU_PLAY,,,Play,Jugar,
    """,
    "i18n/fr.po": """\
        msgid ""
        msgstr ""
        "Language: fr\\n"
        "Plural-Forms: nplurals=2; plural=(n > 1);\\n"

        msgid "GREET"
        msgstr "Bonjour, {name} !"

        msgid "COIN"
        msgid_plural "COINS"
        msgstr[0] "{n} pièce"
        msgstr[1] "{n} pièces"

        msgctxt "Door"
        msgid "CLOSE"
        msgstr "Fermer"

        msgid "MENU_PLAY"
        msgstr "Jouer"
    """,
    "Main.cs": """\
        using Godot;

        public partial class Main : Node
        {
            public override void _Ready()
            {
                GD.Print(Tr("GREET").Replace("{name}", "Ana"));
                GD.Print(TrN("COIN", "COINS", GetChildCount()).Replace("{n}", "2"));
                GD.Print(Tr("CLOSE", "Door"));
            }
        }
    """,
    "ui/menu.tscn": """\
        [gd_scene format=3]
        [node name="Menu" type="Control"]
        [node name="Play" type="Button" parent="."]
        text = "MENU_PLAY"
    """,
}
REGISTERED = ('[internationalization]\nlocale/translations=PackedStringArray("res://i18n/text.en.translation", '
              '"res://i18n/text.es.translation", "res://i18n/fr.po")\n')


class LocalizationCSharpExamples(DotnetExampleCase):
    def test_reading_keys_language_label_and_pseudolocalization(self):
        language = csharp_snippet(cs(LOCALIZATION), "## 2. A language setting")
        self.assertIn('"user://settings.cfg"', language)
        files = {
            "KeyReader.cs": wrap("KeyReader", "Node", "public string[] Read(int count)\n{\n"
                                 + textwrap.indent(csharp_snippet(cs(LOCALIZATION), "## 1. A CSV"), "    ")
                                 + "    return new[] { coins, close };\n}\n"),
            "Language.cs": language.replace('"user://settings.cfg"', '"res://settings.cfg"'),
            "CoinLabel.cs": csharp_snippet(cs(LOCALIZATION), "## 3. Text built in code"),
            "DebugKeys.cs": wrap("DebugKeys", "Node", csharp_snippet(cs(LOCALIZATION), "## 4. Pseudolocalization")),
        }
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class LocalizationTests
            {
                [GodotTest]
                public static async Task LanguageLabelAndPseudolocalization(TestContext t)
                {
                    var catalogs = new List<Translation>();
                    foreach (string locale in new[] { "en", "es" })
                    {
                        var catalog = new Translation { Locale = locale };
                        catalog.AddPluralMessage("COIN", locale == "en" ? new[] { "{n} coin", "{n} coins" } : new[] { "{n} moneda", "{n} monedas" });
                        catalog.AddMessage("CLOSE", locale == "en" ? "Close" : "Cerrar", "Door");
                        TranslationServer.AddTranslation(catalog);
                        catalogs.Add(catalog);
                    }
                    try
                    {
                        TranslationServer.SetLocale("es");
                        var reader = new KeyReader();
                        t.Scratch.AddChild(reader);
                        t.Equal("3 monedas|Cerrar", string.Join("|", reader.Read(3)), "plural and context keys");
                        TranslationServer.SetLocale("en");
                        var language = new Language();
                        t.Scratch.AddChild(language);
                        t.Equal("en,es", string.Join(",", language.Options()), "loaded locales, sorted");
                        var label = new CoinLabel();
                        t.Scratch.AddChild(label);
                        label.SetCoins(3);
                        t.Equal("3 coins", label.Text, "label text");
                        language.Choose("es");
                        await t.ProcessFrames(1);
                        t.Equal("3 monedas", label.Text, "label follows the language");
                        TranslationServer.SetLocale("en");
                        t.Scratch.AddChild(new Language());
                        t.Equal("es", TranslationServer.GetLocale(), "saved language restored");
                        var keys = new DebugKeys();
                        t.Scratch.AddChild(keys);
                        var press = new InputEventKey { Keycode = Key.F9, Pressed = true };
                        keys._UnhandledInput(press);
                        t.Check(TranslationServer.PseudolocalizationEnabled && label.Tr("COIN").StartsWith("["), "F9 turns pseudolocalization on");
                        keys._UnhandledInput(press);
                        t.Check(!TranslationServer.PseudolocalizationEnabled, "F9 turns it off");
                    }
                    finally
                    {
                        TranslationServer.PseudolocalizationEnabled = false;
                        TranslationServer.SetLocale("en");
                        foreach (Translation catalog in catalogs)
                            TranslationServer.RemoveTranslation(catalog);
                    }
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1)

    def test_translation_check_reads_csharp_keys(self):
        files = {name: textwrap.dedent(text) for name, text in TRANSLATIONS.items()}
        files["tests/check_translations.gd"] = asset(LOCALIZATION, "check_translations.gd")
        with self.dotnet_project(files, REGISTERED) as project:
            code, log = project.godot("--script", "res://tests/check_translations.gd")
        self.assertEqual(code, 0, log)
        self.assertIn("translation problems: 0, warnings: 0 (locales: en, es, fr, messages: 4, keys used: 4)", log)
        files["Main.cs"] = files["Main.cs"].replace('        GD.Print(Tr("CLOSE", "Door"));\n', (
            '        GD.Print(Tr("CLOSE", "Door"));\n'
            '        GD.Print(Atr("MISSING_KEY"));\n'
            '        GD.Print(TranslationServer.Translate("LOST_KEY"));\n'
            '        GD.Print(TrN("GONE", "GONES", 2), Tr("CLOSE", "Window"));\n'))
        with self.dotnet_project(files, REGISTERED) as project:
            code, log = project.godot("--script", "res://tests/check_translations.gd")
        self.assertEqual(code, 1, log)
        self.assertIn('res://Main.cs:10: Tr("MISSING_KEY") has no translation in any registered file', log)
        self.assertIn('res://Main.cs:11: Tr("LOST_KEY") has no translation', log)
        self.assertIn('res://Main.cs:12: Tr("GONE") has no translation', log)
        self.assertIn('res://Main.cs:12: Tr("CLOSE") has no translation in any registered file (context Window)', log)
        self.assertIn("translation problems: 4", log)
