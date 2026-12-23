"""Godot 4.8 checks for the Godot text in audio-design, visual-novel and dialogue-systems.

Each test runs a published GDScript snippet, or the Godot behaviour a sentence describes, in a
throwaway headless project. Audio is checked with AudioStreamPlayback.mix_audio where the
result must be exact, and through the Dummy driver (which mixes in real time headless) where
the claim is about players and buses.
"""
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)
from tests.test_godot_examples import ENGINE, ROOT, setUpModule, snippet  # noqa: F401

AUDIO = "skills/disciplines/audio-design/SKILL.md"
MUSIC = "skills/disciplines/audio-design/references/adaptive-music.md"
NOVEL = "skills/genres/visual-novel/SKILL.md"
DIALOGUE = "skills/disciplines/dialogue-systems/SKILL.md"

# Test-only helpers, added to the tree as res://helpers.gd so they can await timers.
HELPERS = """\
extends Node

func pcm(rate: int, frames: int, stereo: bool, sample: Callable) -> AudioStreamWAV:
    var wav := AudioStreamWAV.new()
    wav.format = AudioStreamWAV.FORMAT_16_BITS
    wav.mix_rate = rate
    wav.stereo = stereo
    var channels := 2 if stereo else 1
    var data := PackedByteArray()
    data.resize(frames * channels * 2)
    for i in frames:
        for c in channels:
            data.encode_s16((i * channels + c) * 2, int(clampf(sample.call(i, c), -1.0, 1.0) * 32767.0))
    wav.data = data
    wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
    wav.loop_end = frames
    return wav

# A looping constant level: the mixed value identifies the take and its gain.
func dc_wav(level: float, seconds: float) -> AudioStreamWAV:
    return pcm(44100, int(44100 * seconds), false, func(_i, _c): return level)

func tone_wav(amplitude: float) -> AudioStreamWAV:
    return pcm(44100, 44100, false, func(i, _c): return sin(TAU * 441.0 * i / 44100.0) * amplitude)

# A stereo loop with a short click at its start on one channel only.
func click_wav(rate: int, seconds: float, left: bool) -> AudioStreamWAV:
    var channel := 0 if left else 1
    return pcm(rate, int(rate * seconds), true, func(i, c): return 0.9 if i < 8 and c == channel else 0.0)

func onsets(frames: PackedVector2Array, left: bool) -> Array:
    var found := []
    var previous := 0.0
    for i in frames.size():
        var value: float = frames[i].x if left else frames[i].y
        if value > 0.3 and previous <= 0.3:
            found.append(i)
        previous = value
    return found

func mix(playback: AudioStreamPlayback, seconds: float) -> PackedVector2Array:
    var wanted := int(AudioServer.get_mix_rate() * seconds)
    var frames := PackedVector2Array()
    while frames.size() < wanted:
        var chunk := playback.mix_audio(1.0, mini(4096, wanted - frames.size()))
        assert(chunk.size() > 0)
        frames.append_array(chunk)
    return frames

func add_bus(bus_name: String, send: String) -> int:
    AudioServer.add_bus()
    var index := AudioServer.bus_count - 1
    AudioServer.set_bus_name(index, bus_name)
    AudioServer.set_bus_send(index, send)
    return index

# RMS level in dB of what reached a capture effect, after letting the mix settle.
func level_db(capture: AudioEffectCapture) -> float:
    await get_tree().create_timer(0.3).timeout
    capture.clear_buffer()
    await get_tree().create_timer(0.3).timeout
    var frames := capture.get_buffer(capture.get_frames_available())
    assert(frames.size() > 4410)
    var total := 0.0
    for frame in frames:
        total += frame.x * frame.x
    return linear_to_db(sqrt(total / frames.size()))
"""


def ogg_tone(seconds):
    """Encode a short Ogg Vorbis tone with ffmpeg, or None when no Vorbis encoder exists."""
    if not shutil.which("ffmpeg"):
        return None
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "tone.ogg"
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
             f"sine=frequency=330:duration={seconds}:sample_rate=44100", "-c:a", "libvorbis",
             "-q:a", "0", str(target)],
            capture_output=True, timeout=60,
        )
        return target.read_bytes() if result.returncode == 0 and target.is_file() else None


@unittest.skipUnless(ENGINE, "Godot required; set GODOT_BIN to run the Godot 4.8 checks")
class Godot48AudioTextTests(unittest.TestCase):
    def run_godot(self, files, body, timeout=40):
        """Run body in an isolated project; fail on a non-zero exit or any engine error line.

        A failed assert stops _run but not the engine, so a watchdog quits with code 1.
        _run starts on the first process frame, never inside a physics step.
        """
        runner = ("extends SceneTree\n\nfunc _initialize():\n"
                  f"    create_timer({timeout // 2}).timeout.connect(func(): quit(1))\n"
                  "    process_frame.connect(_run, CONNECT_ONE_SHOT)\n\nfunc _run():\n"
                  "    var H = load(\"res://helpers.gd\").new()\n    root.add_child(H)\n")
        runner += textwrap.indent(textwrap.dedent(body).strip() + "\n", "    ")
        runner += '    print("GODOT48_TEXT_COMPLETE")\n    quit(0)\n'
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/name="Godot 4.8 text checks"\n'
                '[rendering]\nrenderer/rendering_method="gl_compatibility"\n', encoding="utf-8")
            for name, content in {**files, "helpers.gd": HELPERS, "runner.gd": runner}.items():
                target = project / name
                if isinstance(content, bytes):
                    target.write_bytes(content)
                else:
                    target.write_text(content, encoding="utf-8")
            try:
                result = subprocess.run(
                    [ENGINE, "--headless", "--path", directory, "--script", "runner.gd"],
                    capture_output=True, text=True, timeout=timeout,
                )
            except subprocess.TimeoutExpired as error:
                self.fail(f"Godot timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("GODOT48_TEXT_COMPLETE", result.stdout, output)
        self.assertNotRegex(output, r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Parse Error:)")
        return output

    # audio-design SKILL.md

    def test_bus_slider_routes_players_squares_gain_and_mutes_at_zero(self):
        source = snippet(AUDIO, "### 1. Bus routing and slider-to-gain mapping")
        self.run_godot({"audio.gd": "extends Node\n" + source}, """
            var music = H.add_bus("Music", "Master")
            var sfx = H.add_bus("SFX", "Master")
            var node = load("res://audio.gd").new()
            node.sfx_player = AudioStreamPlayer.new()
            node.music_player = AudioStreamPlayer.new()
            node.add_child(node.sfx_player)
            node.add_child(node.music_player)
            root.add_child(node)
            assert(node.sfx_player.bus == &"SFX" and node.music_player.bus == &"Music")
            node.set_bus_volume(&"Music", 0.5)
            assert(not AudioServer.is_bus_mute(music))
            assert(is_equal_approx(AudioServer.get_bus_volume_linear(music), 0.25))
            assert(absf(AudioServer.get_bus_volume_db(music) - linear_to_db(0.25)) < 0.001)
            node.set_bus_volume(&"Music", 0.0)
            assert(AudioServer.is_bus_mute(music))
            node.set_bus_volume(&"Music", 1.5)
            assert(not AudioServer.is_bus_mute(music) and is_zero_approx(AudioServer.get_bus_volume_db(music)))
            # The WRONG line: a 0..1 slider value used as dB is gain at or above unity.
            AudioServer.set_bus_volume_db(sfx, 0.5)
            assert(AudioServer.get_bus_volume_linear(sfx) > 1.0)
            node.free()
        """)

    def test_sidechain_compressor_ducks_music_while_voice_plays(self):
        source = snippet(AUDIO, "### 2. Ducking via sidechain")
        output = self.run_godot({"audio.gd": "extends Node\n" + source}, """
            var ranges := {}
            for property in ClassDB.class_get_property_list("AudioEffectCompressor", true):
                ranges[property.name] = property.hint_string
            assert(ranges["threshold"].begins_with("-60,0,") and ranges["ratio"].begins_with("1,48,"))
            assert(ranges["attack_us"].begins_with("20,2000,") and ranges["attack_us"].ends_with("µs"))
            assert(ranges["release_ms"].begins_with("20,2000,") and ranges["release_ms"].ends_with("ms"))
            var music = H.add_bus("Music", "Master")
            H.add_bus("Voice", "Master")
            root.add_child(load("res://audio.gd").new())     # _ready adds the compressor
            var capture := AudioEffectCapture.new()
            capture.buffer_length = 2.0
            AudioServer.add_bus_effect(music, capture)         # measures after the compressor
            var bed := AudioStreamPlayer.new()
            bed.stream = H.tone_wav(0.25)
            bed.bus = &"Music"
            var line := AudioStreamPlayer.new()
            line.stream = H.tone_wav(0.5)                      # peaks at -6 dBFS
            line.bus = &"Voice"
            root.add_child(bed)
            root.add_child(line)
            bed.play()
            var alone = await H.level_db(capture)
            line.play()
            var ducked = await H.level_db(capture)
            line.stop()
            await create_timer(1.0).timeout                    # release_ms = 400
            var released = await H.level_db(capture)
            print("DUCK_DB ", alone - ducked, " RELEASED_DB ", released - alone)
            assert(alone - ducked > 38.0 and alone - ducked < 48.0)
            assert(absf(released - alone) < 2.0)
        """)
        self.assertIn("DUCK_DB", output)

    def test_duck_bus_tween_leaves_the_music_slider_alone(self):
        source = snippet(AUDIO, "### 2. Ducking via sidechain")
        self.run_godot({"audio.gd": "extends Node\n" + source}, """
            var music = H.add_bus("Music", "MusicDuck")       # Music -> MusicDuck -> Master
            H.add_bus("Voice", "Master")
            var duck = H.add_bus("MusicDuck", "Master")
            AudioServer.set_bus_volume_db(music, -6.0)        # the player's slider
            var node = load("res://audio.gd").new()
            root.add_child(node)
            node.duck_music(true)
            await create_timer(0.1).timeout
            var halfway := AudioServer.get_bus_volume_db(duck)
            assert(halfway < -0.5 and halfway > -11.5)        # a tween, not a jump
            await create_timer(0.4).timeout
            assert(is_equal_approx(AudioServer.get_bus_volume_db(duck), -12.0))
            assert(is_equal_approx(AudioServer.get_bus_volume_db(music), -6.0))
            node.duck_music(false)
            await create_timer(0.5).timeout
            assert(is_zero_approx(AudioServer.get_bus_volume_db(duck)))
            assert(is_equal_approx(AudioServer.get_bus_volume_db(music), -6.0))
        """)

    def test_footstep_randomizer_avoids_repeats_and_varies_pitch_and_volume(self):
        source = snippet(AUDIO, "### 3. SFX variation")
        output = self.run_godot({"audio.gd": "extends Node\n" + source}, """
            var node = load("res://audio.gd").new()
            var player := AudioStreamPlayer.new()
            player.name = "Footsteps"
            node.add_child(player)
            root.add_child(node)
            var levels := [0.05, 0.2, 0.8]                    # 12 dB apart, beyond the +/-2 dB offset
            var takes: Array[AudioStream] = []
            for level in levels:
                takes.append(H.dc_wav(level, 2.0))
            node.make_footsteps(takes)
            var randomizer: AudioStreamRandomizer = player.stream
            assert(randomizer.streams_count == 3 and player.max_polyphony == 4)
            assert(randomizer.playback_mode == AudioStreamRandomizer.PLAYBACK_RANDOM_NO_REPEATS)
            var picks := []
            var pitches := []
            var offsets := []
            for shot in 60:                                    # one playback per play() call
                var playback := randomizer.instantiate_playback()
                playback.start(0.0)
                var frames: PackedVector2Array = H.mix(playback, 1.0)
                var level := absf(frames[2000].x)
                var take := 0
                for t in levels.size():
                    if absf(linear_to_db(level / levels[t])) < absf(linear_to_db(level / levels[take])):
                        take = t
                picks.append(take)
                offsets.append(linear_to_db(level / levels[take]))
                pitches.append(playback.get_playback_position())   # source seconds per mixed second
            print("PITCH ", pitches.min(), " ", pitches.max(), " OFFSET_DB ", offsets.min(), " ", offsets.max())
            for i in range(1, picks.size()):
                assert(picks[i] != picks[i - 1])
            assert(picks.has(0) and picks.has(1) and picks.has(2))
            var semitone := pow(2.0, 1.0 / 12.0)              # about 6%
            for pitch in pitches:                             # the position moves in 128-frame steps
                assert(pitch > 1.0 / semitone - 0.004 and pitch < semitone + 0.004)
            assert(pitches.max() - pitches.min() > 0.05)
            for offset in offsets:
                assert(absf(offset) <= 2.05)
            assert(offsets.max() - offsets.min() > 1.0)
        """)
        self.assertIn("PITCH", output)

    def test_song_time_moves_between_mixes_and_follows_the_clock(self):
        source = snippet(AUDIO, "### 4. Beat-synced events")
        output = self.run_godot({"audio.gd": "extends Node\n" + source}, """
            var node = load("res://audio.gd").new()
            var player := AudioStreamPlayer.new()
            player.name = "Music"
            player.stream = H.dc_wav(0.1, 4.0)
            node.add_child(player)
            root.add_child(node)
            player.play()
            await create_timer(0.2).timeout
            # Sample every 0.5 ms; the audio thread only updates the position once per mixed chunk.
            var first: float = node.song_time()
            var clock := Time.get_ticks_usec()
            var last := first
            var samples := 0
            var moved := 0
            while Time.get_ticks_usec() - clock < 500000:
                OS.delay_usec(500)
                var now: float = node.song_time()
                samples += 1
                if now != last:
                    moved += 1
                last = now
            var elapsed := (Time.get_ticks_usec() - clock) / 1000000.0
            print("SONG_TIME samples ", samples, " moved ", moved, " drift ", last - first - elapsed)
            assert(absf(last - first - elapsed) < 0.03)          # follows the wall clock
            assert(samples > 300 and moved > samples * 0.8)      # moves between mixes, not in steps
        """)
        self.assertIn("SONG_TIME", output)

    def test_wav_clips_carry_no_beat_data_so_next_bar_switches_at_once(self):
        gotcha = (ROOT / AUDIO).read_text(encoding="utf-8")
        named = re.search(r"\*\*Bar-quantized switches on `(\w+)`\*\* never quantize", gotcha)[1]
        self.run_godot({}, f"""
            var owners := []
            for name in ClassDB.get_class_list():
                for property in ClassDB.class_get_property_list(name, true):
                    if property.name in ["bpm", "bar_beats"] and not owners.has(name):
                        owners.append(name)
            owners.sort()
            assert(owners == ["AudioStreamMP3", "AudioStreamOggVorbis"])
            assert(not owners.has("{named}"))
            var music := AudioStreamInteractive.new()
            music.clip_count = 2
            music.set_clip_name(0, &"calm")
            music.set_clip_stream(0, H.dc_wav(0.1, 4.0))
            music.set_clip_name(1, &"combat")
            music.set_clip_stream(1, H.dc_wav(0.4, 4.0))
            music.add_transition(0, 1, AudioStreamInteractive.TRANSITION_FROM_TIME_NEXT_BAR,
                    AudioStreamInteractive.TRANSITION_TO_TIME_START, AudioStreamInteractive.FADE_DISABLED, 1.0)
            var playback: AudioStreamPlaybackInteractive = music.instantiate_playback()
            playback.start(0.0)
            H.mix(playback, 0.3)
            playback.switch_to_clip_by_name(&"combat")
            H.mix(playback, 0.02)
            assert(playback.get_current_clip_index() == 1)    # no bpm: no bar to wait for
        """)

    # references/adaptive-music.md

    def test_vertical_layers_start_together_and_fade_by_intensity(self):
        source = snippet(MUSIC, "## Vertical layering")
        self.run_godot({"layers.gd": "extends Node\n" + source}, """
            var node = load("res://layers.gd").new()
            for layer in ["Base", "Drums", "Tension"]:
                var player := AudioStreamPlayer.new()
                player.name = layer
                player.stream = H.dc_wav(0.1, 2.0)
                node.add_child(player)
            root.add_child(node)
            node.start_layers()
            for player in node.layers.values():
                assert(player.playing)
            assert(node.layers["base"].volume_db == 0.0)
            assert(node.layers["drums"].volume_db == -80.0 and node.layers["tension"].volume_db == -80.0)
            node.set_intensity(1)
            await create_timer(0.3).timeout
            var fading: float = node.layers["drums"].volume_db
            assert(fading > -79.0 and fading < -1.0)
            await create_timer(0.8).timeout
            assert(is_zero_approx(node.layers["drums"].volume_db) and node.layers["tension"].volume_db == -80.0)
            node.set_intensity(2)
            await create_timer(1.0).timeout
            assert(is_zero_approx(node.layers["tension"].volume_db))
            node.set_intensity(0)
            await create_timer(1.0).timeout
            assert(is_equal_approx(node.layers["drums"].volume_db, -80.0))
            assert(is_equal_approx(node.layers["tension"].volume_db, -80.0))
            assert(is_zero_approx(node.layers["base"].volume_db))
        """)

    def test_synchronized_stream_limit_alignment_and_live_layer_volume(self):
        text = (ROOT / MUSIC).read_text(encoding="utf-8")
        limit = int(re.search(r"`AudioStreamSynchronized` holds up to (\d+) sub-streams", text)[1])
        self.run_godot({}, f"""
            assert(AudioStreamSynchronized.MAX_STREAMS == {limit})
            var sync := AudioStreamSynchronized.new()
            sync.stream_count = {limit}
            assert(sync.stream_count == {limit})
            sync.stream_count = 2
            sync.set_sync_stream(0, H.click_wav(44100, 1.0, true))
            sync.set_sync_stream(1, H.click_wav(48000, 1.0, false))   # a different source rate
            var playback := sync.instantiate_playback()
            playback.start(0.0)
            var frames: PackedVector2Array = H.mix(playback, 4.5)
            var left: Array = H.onsets(frames, true)
            var right: Array = H.onsets(frames, false)
            assert(left.size() == 5 and right.size() == 5)
            for i in left.size():
                assert(absi(left[i] - right[i]) <= 1)               # same start, no drift
            sync.set_sync_stream_volume(1, -80.0)                    # while it plays
            frames = H.mix(playback, 1.0)
            assert(H.onsets(frames, true).size() == 1 and H.onsets(frames, false).is_empty())
            var fade := create_tween()
            fade.tween_method(func(db: float) -> void: sync.set_sync_stream_volume(1, db), -80.0, 0.0, 0.2)
            await fade.finished
            assert(is_zero_approx(sync.get_sync_stream_volume(1)))
            frames = H.mix(playback, 1.0)
            assert(H.onsets(frames, true).size() == 1 and H.onsets(frames, false).size() == 1)
        """)

    def test_section_switch_waits_for_the_next_bar(self):
        stubs = ("extends Node\nvar now := 0.0\nvar switches := []\n"
                 "func song_time() -> float:\n    return now\n"
                 "func crossfade_to(section: String, seconds: float) -> void:\n"
                 "    switches.append([section, seconds])\n\n")
        source = snippet(MUSIC, "## Horizontal re-sequencing")
        self.run_godot({"sections.gd": stubs + source}, """
            var music = load("res://sections.gd").new()
            music.now = 0.1
            music._process(0.016)                       # first frame, bar 0
            music.request_section("combat")
            for time in [0.5, 1.0, 1.99]:
                music.now = time
                music._process(0.016)
            assert(music.switches.is_empty())            # mid-bar: only queued
            music.now = 2.01                             # bar 1 starts at 2 s (120 BPM, 4/4)
            music._process(0.016)
            assert(music.switches == [["combat", 0.2]])
            music.now = 4.01
            music._process(0.016)
            assert(music.switches.size() == 1)           # one request, one switch
            music.free()
        """)

    def test_interactive_ogg_clips_switch_on_the_next_bar(self):
        ogg = ogg_tone(4)
        if ogg is None:
            self.skipTest("ffmpeg with libvorbis is needed to make an Ogg Vorbis clip")
        text = (ROOT / MUSIC).read_text(encoding="utf-8")
        transition = re.search(r"add_transition\(from, to, (TRANSITION_FROM_TIME_\w+)", text)[1]
        self.run_godot({"calm.ogg": ogg}, f"""
            var music := AudioStreamInteractive.new()
            music.clip_count = 2
            for clip in 2:
                var ogg := AudioStreamOggVorbis.load_from_file("res://calm.ogg")
                ogg.bpm = 240.0                           # one bar = 4 beats = 1 s
                ogg.bar_beats = 4
                ogg.beat_count = 16
                ogg.loop = true
                music.set_clip_stream(clip, ogg)
            music.set_clip_name(0, &"calm")
            music.set_clip_name(1, &"combat")
            music.add_transition(0, 1, AudioStreamInteractive.{transition},
                    AudioStreamInteractive.TRANSITION_TO_TIME_START, AudioStreamInteractive.FADE_DISABLED, 1.0)
            # Exact timing on a bare playback.
            var playback: AudioStreamPlaybackInteractive = music.instantiate_playback()
            playback.start(0.0)
            H.mix(playback, 0.3)
            playback.switch_to_clip_by_name(&"combat")
            H.mix(playback, 0.6)
            assert(playback.get_current_clip_index() == 0)    # 0.9 s: still the first bar
            H.mix(playback, 0.2)
            assert(playback.get_current_clip_index() == 1)    # 1.1 s: switched on the bar line
            # The same call through a playing AudioStreamPlayer (real time on the Dummy driver).
            var player := AudioStreamPlayer.new()
            player.stream = music
            root.add_child(player)
            player.play()
            await create_timer(0.2).timeout
            assert(player.get_stream_playback() is AudioStreamPlaybackInteractive)
            player.get_stream_playback().switch_to_clip_by_name(&"combat")
            await create_timer(0.4).timeout
            assert(player.get_stream_playback().get_current_clip_index() == 0)
            await create_timer(0.8).timeout
            assert(player.get_stream_playback().get_current_clip_index() == 1)
        """)

    def test_intensity_smoothing_is_frame_rate_independent_with_hysteresis(self):
        source = snippet(MUSIC, "## Mapping gameplay to intensity")
        self.run_godot({"intensity.gd": "extends Node\n" + source}, """
            var at60 = load("res://intensity.gd").new()
            var at120 = load("res://intensity.gd").new()
            for frame in 60:
                at60.intensity_from_state(5, 0.0, 1.0 / 60.0)
            for frame in 120:
                at120.intensity_from_state(5, 0.0, 1.0 / 120.0)
            assert(absf(at60.intensity - at120.intensity) < 0.0001)   # same second, same value
            assert(absf(at60.intensity - (1.0 - exp(-3.0))) < 0.0001)
            var level := 0
            for step in [[0.5, 0], [0.61, 1], [0.5, 1], [0.41, 1], [0.39, 0], [0.55, 0]]:
                level = at60.level_from_intensity(step[0], level)
                assert(level == step[1])
            at60.free()
            at120.free()
        """)

    # visual-novel SKILL.md

    def test_typewriter_reveal_after_shaping_keeps_words_on_their_line(self):
        text = (ROOT / NOVEL).read_text(encoding="utf-8")
        behavior = re.search(r"visible_characters_behavior =\s*TextServer\.(VC_\w+)", text)[1]
        self.run_godot({}, f"""
            var line := "The guard looks at you and says nothing extraordinary today."
            var word := line.find("extraordinary")
            var bodies := {{}}
            for mode in ["default", "skill"]:
                var body := RichTextLabel.new()
                body.text = line                          # the full text, set once
                if mode == "skill":
                    body.visible_characters_behavior = TextServer.{behavior}
                root.add_child(body)
                bodies[mode] = body
            assert(bodies["default"].visible_characters_behavior == TextServer.VC_CHARS_BEFORE_SHAPING)
            var jumps := {{"default": 0, "skill": 0}}
            for width in range(120, 400, 4):
                for mode in bodies:
                    var body: RichTextLabel = bodies[mode]
                    body.size = Vector2(width, 400)
                    var bottoms := []
                    for shown in [word + 2, word + 13]:   # part of the word, then all of it
                        body.visible_characters = shown
                        body.queue_redraw()
                        await process_frame
                        await process_frame
                        bottoms.append(body.get_visible_content_rect().end.y)
                    if bottoms[0] != bottoms[1]:
                        jumps[mode] += 1                  # the word moved down a line
            print("JUMPS ", jumps)
            assert(jumps["default"] > 0 and jumps["skill"] == 0)
            var skill_body: RichTextLabel = bodies["skill"]
            skill_body.visible_characters = -1            # completes the line
            assert(skill_body.visible_ratio == 1.0 and skill_body.get_total_character_count() == line.length())
        """, timeout=60)

    # dialogue-systems SKILL.md

    def test_dialogue_runner_step_gates_choices_and_charges_on_the_transition(self):
        harness = """\
extends Node
var graph: Dictionary
var current: Dictionary
var vars := {}
var ui

func localize(id: String) -> String:
    return "text:" + id

func eval_cond(condition: String) -> bool:
    return condition == "" or bool(_evaluate(condition))

func apply_set(changes: Dictionary) -> void:
    for key in changes:
        var value = changes[key]
        vars[key] = _evaluate(value) if value is String else value

func _evaluate(source: String) -> Variant:
    var expression := Expression.new()
    assert(expression.parse(source, PackedStringArray(vars.keys())) == OK)
    return expression.execute(vars.values())

"""
        ui = """\
extends RefCounted
var line := []
var choices := []
var advance := Callable()
var closed := false

func show_line(speaker: String, text: String) -> void:
    line = [speaker, text]

func show_choices(shown: Array) -> void:
    choices = shown

func show_continue(callback: Callable) -> void:
    advance = callback

func close() -> void:
    closed = true
"""
        self.run_godot({
            "runner_step.gd": harness + snippet(DIALOGUE, "### 2. Runner step"),
            "ui.gd": ui,
            "graph.json": snippet(DIALOGUE, "### 1. Engine-neutral dialogue graph", "json"),
        }, """
            var graph: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://graph.json"))
            for gold in [0, 60]:
                var runner = load("res://runner_step.gd").new()
                var ui = load("res://ui.gd").new()
                runner.ui = ui
                runner.graph = graph
                runner.vars = graph.vars.duplicate()
                runner.vars.gold = gold
                runner.goto(graph.start)
                assert(ui.line == ["Guard", "text:DLG_GUARD_001"])
                var options = ui.choices.map(func(choice): return choice.text)
                if gold < 50:
                    assert(options == ["DLG_OPT_LEAVE"])
                    runner.choose(ui.choices[0])
                    assert(ui.closed and runner.vars.gold == 0)
                else:
                    assert(options == ["DLG_OPT_BRIBE", "DLG_OPT_LEAVE"])
                    runner.choose(ui.choices[0])
                    assert(runner.vars.gold == 10 and runner.vars.gate_open == true)
                    assert(ui.line == ["Guard", "text:DLG_GUARD_BRIBED"] and not ui.closed)
                    runner.goto("bribe")                       # revisiting the node is free
                    assert(runner.vars.gold == 10)
                    ui.advance.call()                          # the player continues
                    assert(ui.closed)
                runner.free()
        """)


if __name__ == "__main__":
    unittest.main()
