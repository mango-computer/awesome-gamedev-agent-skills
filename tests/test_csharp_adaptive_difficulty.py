"""C# versions of adaptive-difficulty (references/csharp.md and the C# templates), with the
telemetry sink writing through godot-telemetry's real C# autoload."""
import tempfile

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet

SKILL = "skills/disciplines/adaptive-difficulty"
CS = SKILL + "/references/csharp.md"
TELEMETRY = ROOT / "skills/godot/godot-telemetry/assets"
AUTOLOAD = ('[autoload]\nTelemetry="*res://Telemetry.cs"\nDifficulty="*res://difficulty/DifficultyDirector.cs"\n'
            "[telemetry]\nrequire_consent.editor=false\n")


def game_files():
    files = {"difficulty/" + name: (ROOT / SKILL / "assets" / name).read_text(encoding="utf-8")
             for name in ("SkillEstimator.cs", "DifficultyKnob.cs", "DifficultyProfile.cs", "DifficultyDirector.cs")}
    files["difficulty/forest_1.tres"] = csharp_snippet(CS, "## 1. A level's profile as a Resource", language="ini")
    files["levels/Forest1.cs"] = csharp_snippet(CS, "## 2. One encounter is one attempt", 0)
    files["levels/Encounter.cs"] = csharp_snippet(CS, "## 2. One encounter is one attempt", 1)
    files["difficulty/DifficultyTelemetry.cs"] = csharp_snippet(CS, "## The telemetry sink")
    for name in ("Telemetry.cs", "TelemetryFrameStats.cs", "TelemetryErrorLogger.cs"):
        files[name] = (TELEMETRY / name).read_text(encoding="utf-8")
    # The GDScript-style keys on the C# scripts: the first C# gotcha.
    files["difficulty/snake_case.tres"] = files["difficulty/forest_1.tres"].replace("MinLevel", "min_level")
    return files


# Mirrors the GDScript contract checks in tests/test_adaptive_difficulty.py.
CONTRACT = """\
    using System;
    using System.Collections.Generic;
    using System.Linq;
    using Godot;
    using GodotDictionary = Godot.Collections.Dictionary;

    public class DirectorContractTests
    {
        private const string ProfilePath = "res://difficulty/forest_1.tres";
        // Keys of godot-telemetry's envelope (references/event-schema.md), besides "event".
        private static readonly string[] Envelope = { "v", "seq", "session", "run", "build", "ts", "t_ms", "game_ms", "level", "data" };

        private static DifficultyDirector Make(TestContext t)
        {
            var director = new DifficultyDirector();
            t.Scratch.AddChild(director);
            director.SetProcess(false);
            director.Start((DifficultyProfile)t.Load<DifficultyProfile>(ProfilePath).Duplicate());
            return director;
        }

        private static List<GodotDictionary> OfType(DifficultyDirector director, string type) =>
            director.Events.Where(e => (string)e["event"] == type).ToList();

        private static void Near(TestContext t, double expected, double actual, string label) =>
            t.Check(Mathf.IsEqualApprox(expected, actual), $"{label}: expected {expected}, got {actual}");

        [GodotTest]
        public static void ChangesWaitForPlayTimeAndAttempts(TestContext t)
        {
            foreach (double seconds in new[] { 10.0, 60.0 })
            {
                DifficultyDirector director = Make(t);
                for (int i = 0; i < 60; i++)
                {
                    director.Advance(seconds);
                    director.RecordAttempt(i < 30);
                }
                int attemptsSeen = 0, changes = 0;
                double lastMs = double.NegativeInfinity;
                foreach (GodotDictionary e in director.Events)
                {
                    if ((string)e["event"] == "difficulty_attempt")
                        attemptsSeen++;
                    else if ((string)e["event"] == "difficulty_adjusted")
                    {
                        changes++;
                        t.Check((long)e["play_ms"] - lastMs >= 30000, $"{seconds} s attempts: change {(long)e["play_ms"] - lastMs} ms after the last");
                        t.Check(attemptsSeen >= 2, $"{seconds} s attempts: change after {attemptsSeen} attempts");
                        attemptsSeen = 0;
                        lastMs = (long)e["play_ms"];
                    }
                }
                t.Check(changes >= 4, $"{seconds} s attempts: the level moved up and down ({changes} changes)");
            }
        }

        [GodotTest]
        public static void EveryChangeIsLoggedAndSignalled(TestContext t)
        {
            DifficultyDirector director = Make(t);
            var signalled = new List<double>();
            var logged = new List<GodotDictionary>();
            director.DifficultyChanged += (from, to) => signalled.Add(to);
            director.EventLogged += e => logged.Add(e);
            int changes = 0;
            for (int i = 0; i < 80; i++)
            {
                double before = director.Level;
                director.Advance(15.0);
                director.RecordAttempt(i < 40);
                if (!Mathf.IsEqualApprox(before, director.Level))
                    changes++;
            }
            List<GodotDictionary> adjusted = OfType(director, "difficulty_adjusted");
            t.Check(changes >= 4, $"the run moved the level ({changes} changes)");
            t.Equal(changes, adjusted.Count, "one difficulty_adjusted per change");
            t.Equal(changes, signalled.Count, "one DifficultyChanged per change");
            t.Equal(director.Events.Count, logged.Count, "every event went out through EventLogged");
            foreach (GodotDictionary e in adjusted)
            {
                foreach (string key in new[] { "event", "reason", "from", "to", "skill", "uncertainty", "expected", "knobs", "profile", "play_ms" })
                    t.Check(e.ContainsKey(key), $"difficulty_adjusted has {key}");
                t.Check((string)e["reason"] is "too_easy" or "too_hard", $"reason {e["reason"]}");
                t.Equal("forest_1", (string)e["profile"], "profile id is a string");
                t.Equal(4, e["knobs"].AsGodotDictionary().Count, "every knob value is logged");
                t.Check(Json.ParseString(Json.Stringify(e)).VariantType == Variant.Type.Dictionary, "event survives JSON");
            }
        }

        [GodotTest]
        public static void ProfileResourceAndKnobValues(TestContext t)
        {
            var profile = t.Load<DifficultyProfile>(ProfilePath);
            t.Equal("forest_1", profile.Id.ToString(), "id from the .tres");
            t.Equal(4, profile.Knobs.Count, "knobs from the .tres");
            t.Equal(0.9, profile.MaxLevel, "bounds from the .tres");
            t.Equal(0.0, t.Load<DifficultyProfile>("res://difficulty/snake_case.tres").MinLevel, "GDScript keys leave C# defaults");
            DifficultyDirector director = Make(t);
            director.Level = 0.0;
            t.Equal(0.6, director.Value("enemy_damage"), "easy end");
            t.Equal(2.0, director.Value("pack_size"), "count at the easy end");
            director.Level = 0.5;
            t.Equal(4.5, director.Value("spawn_interval"), "easy may be larger than hard");
            t.Equal(4.0, director.Value("pack_size"), "count snapped to its step");
            director.Level = 1.0;
            Near(t, 1.3, director.Value("enemy_damage"), "hard end");
            t.Equal(5.0, director.Value("pack_size"), "count at the hard end");
            var knob = new DifficultyKnob { Easy = 1.0, Hard = 2.6, Step = 1.0 };
            t.Equal(2.6, knob.ValueAt(1.0), "snapping never leaves the range");
            t.Equal(1.0, knob.ValueAt(-3.0), "levels below 0 read the easy end");
            t.Equal(7.0, director.Value("missing", 7.0), "a missing knob returns the fallback");
        }

        [GodotTest]
        public static void NextLevelKeepsTheEstimateInsideItsOwnBounds(TestContext t)
        {
            DifficultyDirector director = Make(t);
            for (int i = 0; i < 30; i++)
            {
                director.Advance(15.0);
                director.RecordAttempt(true);
            }
            double skill = director.Estimator.Skill;
            t.Check(director.Level > 0.6, $"a strong start climbed ({director.Level:F2})");
            var next = (DifficultyProfile)t.Load<DifficultyProfile>(ProfilePath).Duplicate();
            next.Id = "forest_2";
            next.MaxLevel = 0.6;
            director.UseProfile(next);
            t.Equal(skill, director.Estimator.Skill, "the estimate carries over");
            t.Equal(0.6, director.Level, "the level is inside the new bounds");
            t.Equal("profile", (string)director.Events[^1]["reason"], "logged as a profile change");
            t.Equal("forest_2", (string)director.Events[^1]["profile"], "with the new profile id");
        }

        [GodotTest]
        public static void OffersHelpOncePerStreakOfFailures(TestContext t)
        {
            DifficultyDirector director = Make(t);
            var offers = new List<int>();
            director.AssistSuggested += failures => offers.Add(failures);
            for (int i = 0; i < 12; i++)
                director.RecordAttempt(false);
            t.Equal(1, offers.Count, "one offer for one streak");
            t.Equal(5, offers[0], "after OfferAssistAfter failures");
            director.RecordAttempt(true);
            for (int i = 0; i < 5; i++)
                director.RecordAttempt(false);
            t.Equal(2, offers.Count, "a clear starts a new streak");
            t.Equal(2, OfType(director, "difficulty_assist_offered").Count, "each offer is logged");
        }

        [GodotTest]
        public static void FixedDifficultyLogsButNeverMoves(TestContext t)
        {
            DifficultyDirector director = Make(t);
            director.Adaptive = false;
            director.Level = 0.3;
            for (int i = 0; i < 40; i++)
            {
                director.Advance(15.0);
                director.RecordAttempt(true);
            }
            t.Equal(0.3, director.Level, "the chosen level holds");
            t.Equal(0, OfType(director, "difficulty_adjusted").Count, "no adjustments");
            t.Equal(40, OfType(director, "difficulty_attempt").Count, "attempts still logged");
        }

        [GodotTest]
        public static void AStrongPlayerWhoStartsFailingGetsReliefQuickly(TestContext t)
        {
            DifficultyDirector director = Make(t);
            for (int i = 0; i < 60; i++)
            {
                director.Advance(15.0);
                director.RecordAttempt(true);
            }
            double top = director.Level;
            int failures = 0;
            while (director.Level >= top && failures < 30)
            {
                director.Advance(15.0);
                director.RecordAttempt(false);
                failures++;
            }
            t.Check(failures <= 4, $"eased off after {failures} failures");
        }

        [GodotTest]
        public static void EstimatorCalibratesLearnsAndForgets(TestContext t)
        {
            var e = new SkillEstimator();
            e.Calibrate(0.4, 0.7);
            Near(t, 0.4, e.LevelFor(0.7), "LevelFor undoes Calibrate");
            Near(t, 0.7, e.Expected(0.4), "Expected matches the target there");
            double before = e.Skill;
            e.Observe(1.0, 0.4);
            double firstStep = e.Skill - before;
            t.Check(firstStep > 0.0, "a clear raises the estimate");
            for (int i = 0; i < 20; i++)
                e.Observe(i % 2, 0.4);
            before = e.Skill;
            e.Observe(1.0, 0.4);
            t.Check(e.Skill - before < firstStep * 0.5, "steps shrink as evidence builds up");
            e.Forget(0.5);
            t.Check(e.Uncertainty > 0.5 && e.Uncertainty < 0.6, "Forget raises uncertainty");
            e.Forget(5.0);
            t.Equal(1.0, e.Uncertainty, "uncertainty stays at most 1");
        }

        [GodotTest]
        public static void EncounterReadsKnobsAtBeginAndReportsSignals(TestContext t)
        {
            var difficulty = t.Scratch.GetNode<DifficultyDirector>("/root/Difficulty");
            difficulty.Start(t.Load<DifficultyProfile>(ProfilePath));
            t.Scratch.AddChild(new Forest1());
            t.Equal("profile", (string)difficulty.Events[^1]["reason"], "the level handed over its profile");
            var encounter = new Encounter();
            t.Scratch.AddChild(encounter);
            difficulty.Level = 0.5;
            encounter.Begin();
            t.Equal(4, encounter.EnemyCount, "pack_size at level 0.5");
            Near(t, 0.95, encounter.EnemyDamage, "enemy_damage at level 0.5");
            difficulty.Level = 0.9;
            Near(t, 0.95, encounter.EnemyDamage, "values read at Begin() do not change mid-fight");
            encounter.OnPlayerHurt(25.0);
            difficulty.Advance(12.0);
            encounter.End(true);
            GodotDictionary e = difficulty.Events.Last(x => (string)x["event"] == "difficulty_attempt");
            GodotDictionary signals = e["signals"].AsGodotDictionary();
            t.Equal(0.25, (double)signals["damage_taken_ratio"], "damage as a share of max health");
            t.Equal(0.875, (double)e["outcome"], "a costly clear scores below 1");
            Near(t, 0.9, (double)e["difficulty"], "logged at the difficulty it was played at");
            t.Equal(12000L, (long)signals["duration_ms"], "duration in ms on the director's clock");
            t.Equal(4, (int)signals["enemy_count"], "extra signals are logged");
        }

        [GodotTest]
        public static void EventsFitTheTelemetryContract(TestContext t)
        {
            DifficultyDirector director = Make(t);
            for (int i = 0; i < 12; i++)
            {
                director.Advance(15.0);
                director.RecordAttempt(i >= 6);
            }
            var names = new HashSet<string>();
            foreach (GodotDictionary e in director.Events)
            {
                string name = (string)e["event"];
                names.Add(name);
                t.Check(name.StartsWith("difficulty_"), $"{name} keeps the skill's prefix");
                foreach (string key in Envelope)
                    t.Check(!e.ContainsKey(key), $"{name} has no envelope key {key}");
                t.Check(e.ContainsKey("play_ms") && e["play_ms"].VariantType == Variant.Type.Int, $"{name} logs play_ms as integer milliseconds");
                if (name == "difficulty_adjusted")
                    continue;
                bool inBounds = e.ContainsKey("difficulty") && (double)e["difficulty"] >= director.Profile.MinLevel
                    && (double)e["difficulty"] <= director.Profile.MaxLevel;
                t.Check(inBounds, $"{name} logs its difficulty within the bounds");
            }
            t.Equal(3, names.Count, "attempts, changes and an offer were logged");
        }

        [GodotTest]
        public static void TheSinkWritesOneTelemetryLinePerEvent(TestContext t)
        {
            Telemetry telemetry = Telemetry.Instance;
            t.Check(telemetry.IsRecording, "telemetry records in editor runs");
            var difficulty = t.Scratch.GetNode<DifficultyDirector>("/root/Difficulty");
            t.Scratch.AddChild(new DifficultyTelemetry());
            telemetry.StartLevel("forest_1");
            difficulty.Start(t.Load<DifficultyProfile>(ProfilePath));
            int first = difficulty.Events.Count;
            for (int i = 0; i < 8; i++)
            {
                difficulty.Advance(15.0);
                difficulty.RecordAttempt(i >= 5, 0.25);
            }
            telemetry.EndLevel("quit");
            telemetry.Flush();
            List<GodotDictionary> lines = FileAccess.GetFileAsString(telemetry.FilePath)
                .Split('\\n', StringSplitOptions.RemoveEmptyEntries)
                .Select(text => Json.ParseString(text).AsGodotDictionary())
                .Where(line => ((string)line["event"]).StartsWith("difficulty_"))
                .ToList();
            List<GodotDictionary> sent = difficulty.Events.Skip(first).ToList();
            t.Equal(sent.Count, lines.Count, "one telemetry line per director event");
            t.Check(sent.Count >= 9, $"attempts, a change and an offer were sent ({sent.Count})");
            for (int i = 0; i < Math.Min(sent.Count, lines.Count); i++)
            {
                GodotDictionary data = lines[i]["data"].AsGodotDictionary();
                t.Equal((string)sent[i]["event"], (string)lines[i]["event"], "the name keeps its prefix");
                t.Equal("forest_1", (string)lines[i]["level"], "the envelope's level is the level id");
                t.Check(!data.ContainsKey("event") && !data.ContainsKey("level"), $"{lines[i]["event"]}: no envelope keys in data");
                t.Check(sent[i].ContainsKey("event"), "the director's own copy keeps its name");
                t.Equal((string)sent[i]["profile"], (string)data["profile"], "the fields go into data");
                if (sent[i].ContainsKey("difficulty"))
                    t.Check(Math.Abs((double)sent[i]["difficulty"] - (double)data["difficulty"]) < 1e-4, "difficulty in data");
            }
        }
    }
"""


class AdaptiveDifficultyCSharpExamples(DotnetExampleCase):
    def test_published_simulation_and_template_contract(self):
        files = game_files()
        files["tests/DifficultyDirectorTests.cs"] = csharp_snippet(CS, "## 3. Prove it with simulated players")
        with tempfile.TemporaryDirectory() as logs:
            self.run_csharp(files, CONTRACT, expect_passed=14,
                            project_settings=AUTOLOAD + f'directory="{logs}"\n', allowed_errors="has no knob")


if __name__ == "__main__":
    import unittest
    unittest.main()
