# godot-audio in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/buses-and-effects.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot
4.8 .NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the
last compiled assembly.

Contents: 1. one-shot SFX · 2. bus volume and mute · 3. crossfade · 4. song time ·
5. variants · AudioServer API · sync-to-beat recipe · the bus check · C# gotchas

Blocks that hold only methods go inside the node's own class, as in the GDScript.

## 1. One-shot SFX that can overlap

```csharp
using Godot;

public partial class HitSounds : Node2D
{
    private AudioStreamPlayer _sfx;                 // stream assigned in the scene

    public override void _Ready()
    {
        _sfx = GetNode<AudioStreamPlayer>("Sfx");
        _sfx.MaxPolyphony = 4;                      // default 1: a retrigger cuts the last play
    }

    public void PlayHit()
    {
        _sfx.PitchScale = (float)GD.RandRange(0.95, 1.05);
        _sfx.Play();
    }
}
```

## 2. Volume slider and mute for a bus

```csharp
public static void SetBusVolume(StringName busName, float value0To1)
{
    int bus = AudioServer.GetBusIndex(busName);
    if (bus == -1)
    {
        GD.PushError($"No audio bus named {busName}");
        return;
    }
    AudioServer.SetBusMute(bus, value0To1 <= 0f);  // mute at 0 instead of -inf dB
    if (value0To1 > 0f)
        AudioServer.SetBusVolumeLinear(bus, value0To1);
}
```

## 3. Crossfade between two music players

```csharp
using Godot;

public partial class MusicPlayer : Node
{
    private AudioStreamPlayer _a;
    private AudioStreamPlayer _b;

    public override void _Ready()
    {
        _a = GetNode<AudioStreamPlayer>("MusicA");
        _b = GetNode<AudioStreamPlayer>("MusicB");
    }

    public void CrossfadeTo(AudioStream stream, double secs = 1.5)
    {
        _b.Stream = stream;
        _b.VolumeDb = -40f;
        _b.Play();
        Tween tw = CreateTween().SetParallel(true);
        tw.TweenProperty(_a, "volume_db", -40f, secs);
        tw.TweenProperty(_b, "volume_db", 0f, secs);
        tw.Chain().TweenCallback(Callable.From(_a.Stop));  // the method group binds today's _a
        (_a, _b) = (_b, _a);
    }
}
```

## 4. Song time for beat sync

```csharp
using Godot;

public partial class SongClock : Node
{
    private AudioStreamPlayer _music;

    public override void _Ready() => _music = GetNode<AudioStreamPlayer>("Music");

    // Playback position only updates once per mix; add the time since then, minus latency.
    public double SongTime() =>
        _music.GetPlaybackPosition() + AudioServer.GetTimeSinceLastMix() - AudioServer.GetOutputLatency();
}
```

## 5. Variants without repeats: AudioStreamRandomizer

```csharp
public static AudioStreamRandomizer MakeVariants(IEnumerable<AudioStream> streams)
{
    var r = new AudioStreamRandomizer();
    foreach (AudioStream s in streams)
        r.AddStream(-1, s);                         // -1 appends; an optional third argument is the weight
    r.PlaybackMode = AudioStreamRandomizer.PlaybackModeEnum.RandomNoRepeats;  // the default
    r.RandomPitch = 1.1f;                           // each play between 1/1.1 and 1.1 times the pitch
    r.RandomVolumeOffsetDb = 2f;                    // each play within +/-2 dB
    return r;
}
```

`IEnumerable<AudioStream>` needs `using System.Collections.Generic;`.

## AudioServer API

```csharp
int i = AudioServer.GetBusIndex("Music");
AudioServer.SetBusVolumeDb(i, Mathf.LinearToDb(0.8f));
AudioServer.SetBusVolumeLinear(i, 0.8f);           // same thing, converts for you
AudioServer.SetBusMute(i, true);
AudioServer.SetBusSolo(i, true);
int buses = AudioServer.BusCount;
AudioServer.AddBus(atPosition);                    // runtime bus creation (-1 appends)
AudioServer.SetBusSend(i, "Master");
AudioServer.AddBusEffect(i, new AudioEffectReverb());
AudioEffect effect = AudioServer.GetBusEffect(i, effectIdx);
AudioServer.SetBusEffectEnabled(i, effectIdx, false);
double latency = AudioServer.GetOutputLatency();
double sinceMix = AudioServer.GetTimeSinceLastMix();
```

Volume helpers: `Mathf.LinearToDb(linear)` and `Mathf.DbToLinear(db)`.

## Sync-to-beat recipe

```csharp
using Godot;

public partial class BeatClock : Node
{
    [Signal] public delegate void BeatEventHandler(int beat);

    private const double Bpm = 120.0;
    private const double SecPerBeat = 60.0 / Bpm;

    private AudioStreamPlayer _music;
    private int _lastBeat = -1;

    public override void _Ready() => _music = GetNode<AudioStreamPlayer>("Music");

    public override void _Process(double delta)
    {
        double t = _music.GetPlaybackPosition() + AudioServer.GetTimeSinceLastMix()
            - AudioServer.GetOutputLatency();
        int beat = (int)(t / SecPerBeat);
        if (beat == _lastBeat)
            return;
        _lastBeat = beat;
        EmitSignal(SignalName.Beat, beat);          // spawn, flash, or step a rhythm on it
    }
}
```

## The bus check

`assets/check_audio_buses.gd` stays GDScript and runs in a C# project after `dotnet build`.
In `.cs` files it reads `Bus = "Name"` (a property or an object initializer) and
`GetBusIndex("Name")`, skipping `//` and `/* */` comments and other string literals. Scenes
keep the engine spelling `bus = &"SFX"`, which it reads as before.

## C# gotchas

- **The crossfade stops the new song instead of the old one** →
  `tw.TweenCallback(Callable.From(() => _a.Stop()))`: the lambda reads the field `_a` when
  the tween ends, after the swap. Pass the method group `Callable.From(_a.Stop)`, which
  binds the player the field holds now, or copy it to a local first.
- **`AudioStreamWAV` is not found (CS0246)** → the C# class is `AudioStreamWav`, while
  scenes keep the engine name (`type="AudioStreamWAV"`). Check acronyms in the C# API
  rather than guessing: `AudioStreamMP3` keeps its capitals.
- **`_sfx.PitchScale = GD.RandRange(0.95, 1.05)` does not compile (CS0266)** → the double
  overload returns `double` and `PitchScale` is a `float`. Cast the result.
