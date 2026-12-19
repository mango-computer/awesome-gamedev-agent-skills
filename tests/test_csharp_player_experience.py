"""C# versions of player-experience (references/csharp.md and the C# assets)."""
from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet
from tests.test_player_experience import telemetry_files   # the same telemetry fixtures, no test classes

SKILL = "skills/disciplines/player-experience"
CS = SKILL + "/references/csharp.md"
AUTOLOAD = '[autoload]\nPx="*res://PxLog.cs"\n'


def published_files():
    files = {name: (ROOT / SKILL / "assets" / name).read_text(encoding="utf-8")
             for name in ("PxMetrics.cs", "MicroSurvey.cs", "IdleWatch.cs")}
    files["PxLog.cs"] = csharp_snippet(CS, "## 1. Log the events", 0)
    files["Level.cs"] = csharp_snippet(CS, "## 1. Log the events", 1)
    files["tests/PxLevelTests.cs"] = csharp_snippet(CS, "## 2. Read the proxies in a test", 0)
    files["ResultsScreen.cs"] = csharp_snippet(CS, "## 3. Ask one question at a natural break", 0)
    files["Game.cs"] = csharp_snippet(CS, "## 4. Pause and idle", 0)
    files["PxReport.cs"] = csharp_snippet(CS, "## 5. Read a telemetry log", 0)
    files.update(telemetry_files())
    return files


# The same behaviours the GDScript module checks, plus PxLevelTests from the reference: 19 tests.
TESTS = """\
    using System.Collections.Generic;
    using System.Linq;
    using System.Threading.Tasks;
    using Godot;
    using GDict = Godot.Collections.Dictionary;

    public class PxMetricsTests
    {
        public static GDict Ev(string name, double t, GDict fields = null)
        {
            GDict e = fields?.Duplicate() ?? new GDict();
            e["event"] = name;
            e["t"] = t;
            return e;
        }

        [GodotTest]
        public static void TimePauseAndIdle(TestContext t)
        {
            var report = PxMetrics.Session(new List<GDict> {
                Ev("session_start", 0), Ev("experience_pause", 10), Ev("experience_resume", 20),
                Ev("experience_idle_start", 45, new() { ["after_s"] = 15.0 }), Ev("experience_idle_end", 60),
                Ev("session_end", 100) });
            t.Equal(100.0, report.SessionS, "session length");
            t.Equal(10.0, report.PausedS, "paused");
            t.Equal(30.0, report.IdleS, "idle is backdated by after_s");
            t.Equal(60.0, report.ActiveS, "active excludes pause and idle");
            t.Check(Mathf.IsEqualApprox(report.IdleRatio, 30.0 / 90.0), "idle ratio over unpaused time");
            t.Check(report.Ended, "session_end seen");
            var overlap = PxMetrics.Session(new List<GDict> {
                Ev("session_start", 0), Ev("experience_pause", 10),
                Ev("experience_idle_start", 15, new() { ["after_s"] = 10.0 }),
                Ev("experience_resume", 20), Ev("experience_idle_end", 25), Ev("session_end", 100) });
            t.Equal(80.0, overlap.ActiveS, "idle inside a pause is not subtracted twice");
        }

        [GodotTest]
        public static void AttemptsRetriesReplaysAndQuit(TestContext t)
        {
            var report = PxMetrics.Session(new List<GDict> {
                Ev("session_start", 0),
                Ev("attempt_start", 0, new() { ["segment"] = "1-1", ["retry"] = false }),
                Ev("death", 5, new() { ["segment"] = "1-1", ["x"] = 100.0, ["y"] = 50.0 }),
                Ev("attempt_end", 5, new() { ["segment"] = "1-1", ["outcome"] = "fail" }),
                Ev("attempt_start", 8, new() { ["segment"] = "1-1", ["retry"] = true }),
                Ev("experience_hint", 10, new() { ["segment"] = "1-1" }),
                Ev("attempt_end", 12, new() { ["segment"] = "1-1", ["outcome"] = "fail" }),
                Ev("attempt_start", 13, new() { ["segment"] = "1-1", ["retry"] = true }),
                Ev("experience_pause", 14), Ev("experience_resume", 24),
                Ev("attempt_end", 30, new() { ["segment"] = "1-1", ["outcome"] = "success" }),
                Ev("attempt_start", 40, new() { ["segment"] = "1-1", ["retry"] = true }),
                Ev("attempt_end", 50, new() { ["segment"] = "1-1", ["outcome"] = "success" }),
                Ev("attempt_start", 55, new() { ["segment"] = "1-2" }),
                Ev("attempt_end", 60, new() { ["segment"] = "1-2", ["outcome"] = "fail" }),
                Ev("session_end", 70) }, new Dictionary<string, double> { ["1-1"] = 32.0 });
            PxMetrics.SegmentStats a = report.Segments["1-1"];
            t.Equal("4 2 2 0", $"{a.Attempts} {a.Successes} {a.Fails} {a.Abandons}", "attempt outcomes");
            t.Equal("2 1", $"{a.Retries} {a.Replays}", "retries before the clear, replays after it");
            t.Equal("1 1 1", $"{a.Deaths} {a.Hints} {a.FailsBeforeFirstHint}", "deaths and hints");
            t.Equal("2 0", $"{a.MaxFailStreak} {a.FailStreak}", "fail streaks");
            t.Equal(26.0, a.ActiveS, "active seconds inside attempts, pause excluded");
            t.Equal<int?>(3, a.AttemptsToFirstSuccess, "attempts to first success");
            t.Equal<double?>(16.0, a.TimeToFirstSuccessS, "active seconds to first success");
            t.Equal<double?>(0.5, a.ParRatio, "pace against the par time");
            PxMetrics.SegmentStats b = report.Segments["1-2"];
            t.Check(b.Fails == 1 && b.FailStreak == 1 && b.AttemptsToFirstSuccess == null && b.ParRatio == null, "uncleared segment");
            t.Equal(new PxMetrics.QuitPoint("after_fail", "1-2", 10.0), report.Quit, "quit right after a fail");
            t.Equal(0, report.Problems.Count, "clean stream");
        }

        [GodotTest]
        public static void QuitMidAttemptWithoutSessionEnd(TestContext t)
        {
            var report = PxMetrics.Session(new List<GDict> {
                Ev("session_start", 0), Ev("attempt_start", 2, new() { ["segment"] = "boss" }),
                Ev("death", 3, new() { ["segment"] = "boss" }) });
            t.Check(!report.Ended, "no session_end: crash or kill");
            t.Equal("mid_attempt", report.Quit.State, "quit inside an attempt");
            t.Equal(1, report.Segments["boss"].Abandons, "the open attempt counts as abandoned");
            t.Equal(3.0, report.SessionS, "the last event ends the session");
            var later = PxMetrics.Session(new List<GDict> {
                Ev("session_start", 0), Ev("attempt_start", 1, new() { ["segment"] = "a" }),
                Ev("attempt_end", 2, new() { ["segment"] = "a", ["outcome"] = "success" }), Ev("session_end", 500) });
            t.Equal("elsewhere", later.Quit.State, "a quit long after the last attempt");
        }

        [GodotTest]
        public static void ProblemsAreReported(TestContext t)
        {
            var report = PxMetrics.Session(new List<GDict> {
                Ev("session_start", 0),
                Ev("attempt_end", 1, new() { ["segment"] = "a", ["outcome"] = "fail" }),
                Ev("attempt_start", 2, new() { ["segment"] = "a" }),
                Ev("attempt_end", 1.5, new() { ["segment"] = "a", ["outcome"] = "win" }),
                Ev("attempt_start", 3, new() { ["segment"] = "a" }),
                Ev("attempt_start", 4, new() { ["segment"] = "a", ["retry"] = true }) });
            t.Equal(3, report.Problems.Count, "three data problems: " + string.Join("; ", report.Problems));
            t.Equal(3, report.Segments["a"].Abandons, "unknown outcome, restart without end, open at the end");
        }

        [GodotTest]
        public static void DeathClusters(TestContext t)
        {
            var events = new List<GDict> {
                Ev("death", 1, new() { ["segment"] = "A", ["x"] = 10.0, ["y"] = 10.0 }),
                Ev("death", 2, new() { ["segment"] = "A", ["x"] = 20.0, ["y"] = 30.0 }),
                Ev("death", 3, new() { ["segment"] = "A", ["x"] = 60.0, ["y"] = 60.0 }),
                Ev("death", 4, new() { ["segment"] = "A", ["x"] = 70.0, ["y"] = 10.0 }),
                Ev("death", 5, new() { ["segment"] = "B", ["x"] = -10.0, ["y"] = -10.0 }),
                Ev("death", 6, new() { ["segment"] = "B", ["x"] = -20.0, ["y"] = -5.0 }),
                Ev("death", 7, new() { ["segment"] = "B", ["x"] = -1.0, ["y"] = -60.0 }),
                Ev("death", 8, new() { ["segment"] = "B" }) };
            List<PxMetrics.DeathCluster> clusters = PxMetrics.DeathClusters(events, 64f, 3);
            t.Equal(2, clusters.Count, "two cells reach three deaths");
            t.Equal("A (0, 0) 3 0.75", $"{clusters[0].Segment} {clusters[0].Cell} {clusters[0].Deaths} {clusters[0].Share}", "first cluster");
            t.Check(clusters[0].Center.IsEqualApprox(new Vector2(30f, 100f / 3f)), "center is the mean death position");
            t.Equal("B (-1, -1) 1", $"{clusters[1].Segment} {clusters[1].Cell} {clusters[1].Share}", "negative positions floor down");
            List<PxMetrics.DeathCluster> ground = PxMetrics.DeathClusters(new List<GDict> {
                Ev("death", 1, new() { ["x"] = 1.0, ["y"] = 50.0, ["z"] = 2.0 }),
                Ev("death", 2, new() { ["x"] = 3.0, ["y"] = 0.0, ["z"] = 4.0 }) }, 10f, 2, "x", "z");
            t.Equal(new Vector2I(0, 0), ground[0].Cell, "3D deaths cluster on the x/z ground plane");
        }

        [GodotTest]
        public static void SurveySummary(TestContext t)
        {
            Dictionary<string, PxMetrics.SurveyItem> items = PxMetrics.Survey(new List<GDict> {
                Ev("experience_survey_shown", 1, new() { ["item"] = "fair" }),
                Ev("experience_survey_answer", 2, new() { ["item"] = "fair", ["value"] = 2 }),
                Ev("experience_survey_shown", 3, new() { ["item"] = "fair" }),
                Ev("experience_survey_answer", 4, new() { ["item"] = "fair", ["value"] = 4.0 }),
                Ev("experience_survey_shown", 5, new() { ["item"] = "fair" }),
                Ev("experience_survey_skipped", 6, new() { ["item"] = "fair" }),
                Ev("experience_survey_shown", 7, new() { ["item"] = "fun" }),
                Ev("experience_survey_answer", 8, new() { ["item"] = "fun", ["value"] = 5 }) });
            PxMetrics.SurveyItem fair = items["fair"];
            t.Equal("3 2 1", $"{fair.Shown} {fair.Answered} {fair.Skipped}", "counts");
            t.Check(Mathf.IsEqualApprox(fair.ResponseRate, 2.0 / 3.0), "response rate");
            t.Equal<double?>(3.0, fair.Median, "median of 2 and 4");
            t.Equal("2:1 4:1", string.Join(" ", fair.Counts.Select(p => $"{p.Key}:{p.Value}")), "answers per value; JSON floats become ints");
            t.Equal<double?>(5.0, items["fun"].Median, "one answer");
        }
    }

    public class MicroSurveyTests
    {
        static GDict Item() => new() { ["id"] = "fair", ["text"] = "How fair did that feel?", ["low"] = "Unfair", ["high"] = "Fair" };

        static MicroSurvey Make(TestContext t, List<(string Name, GDict Fields)> log)
        {
            var survey = new MicroSurvey { ArmDelayS = 0.1, MinGapS = 0.0 };
            survey.Observed += (name, fields) => log.Add((name, fields));
            t.Scratch.AddChild(survey);
            return survey;
        }

        public static async Task Press(TestContext t, string action)
        {
            foreach (bool pressed in new[] { true, false })
                t.Tree.Root.PushInput(new InputEventAction { Action = action, Pressed = pressed });
            await t.ProcessFrames(1);
        }

        [GodotTest]
        public static async Task ArmsLateFocusesSkipAndRecordsAnAnswer(TestContext t)
        {
            var log = new List<(string Name, GDict Fields)>();
            MicroSurvey survey = Make(t, log);
            t.Check(!survey.Visible, "hidden until asked");
            t.Check(survey.Ask(Item(), new GDict { ["segment"] = "1-3" }), "asks at a break");
            t.Equal("experience_survey_shown 1-3 fair", $"{log[0].Name} {log[0].Fields["segment"]} {log[0].Fields["item"]}", "shown event carries the context");
            var four = survey.FindChild("Value4", true, false) as Button;
            var skip = survey.FindChild("Skip", true, false) as Button;
            t.Check(four.Disabled && skip.Disabled, "disabled while arming");
            four.GrabFocus();
            await Press(t, "ui_accept");
            t.Equal(1, log.Count, "a mashed confirm during arming answers nothing");
            await t.Seconds(0.2);
            t.Check(!four.Disabled && skip.HasFocus(), "armed, with Skip focused");
            var closed = new List<string>();
            survey.Closed += (id, value) => closed.Add($"{id}={value}");
            four.GrabFocus();
            await Press(t, "ui_accept");
            GDict answer = log[1].Fields;
            t.Equal("experience_survey_answer", log[1].Name, "answer event");
            t.Equal("4 5 fair 1-3", $"{answer["value"]} {answer["scale"]} {answer["item"]} {answer["segment"]}", "answer fields");
            t.Check(answer["latency_s"].AsDouble() >= 0.1, "latency includes the arming delay");
            t.Equal("fair=4", string.Join(",", closed), "closed with the value");
            t.Check(!survey.Visible, "hidden after answering");
        }

        [GodotTest]
        public static async Task GapCapSamplingAndOptOut(TestContext t)
        {
            var log = new List<(string Name, GDict Fields)>();
            MicroSurvey survey = Make(t, log);
            survey.MaxPerSession = 2;
            for (int i = 0; i < 2; i++)
            {
                t.Check(survey.Ask(Item()), $"ask {i}");
                await t.Seconds(0.15);
                await Press(t, "ui_cancel");
            }
            t.Equal("experience_survey_shown experience_survey_skipped experience_survey_shown experience_survey_skipped",
                string.Join(" ", log.Select(e => e.Name)), "back skips");
            t.Check(!survey.Ask(Item()), "the session cap stops a third prompt");
            MicroSurvey gapped = Make(t, new());
            gapped.MinGapS = 100.0;
            t.Check(gapped.Ask(Item()), "first prompt");
            gapped.Hide();
            t.Check(!gapped.Ask(Item()), "the gap stops the next one");
            MicroSurvey never = Make(t, log);
            never.SampleRate = 0.0;
            t.Check(!never.Ask(Item()) && log.Count == 4, "sampled out: nothing shown or logged");
            var stopLog = new List<(string Name, GDict Fields)>();
            MicroSurvey stopper = Make(t, stopLog);
            stopper.Ask(Item());
            await t.Seconds(0.15);
            (stopper.FindChild("Stop", true, false) as Button).GrabFocus();
            await Press(t, "ui_accept");
            t.Check(stopper.OptedOut && stopLog[^1].Name == "experience_survey_opt_out", "opt-out is recorded");
            t.Check(!stopper.CanAsk(), "and respected");
        }

        [GodotTest]
        public static async Task WorksWhilePaused(TestContext t)
        {
            var log = new List<(string Name, GDict Fields)>();
            MicroSurvey survey = Make(t, log);
            t.Tree.Paused = true;
            survey.Ask(Item());
            await t.Seconds(0.2);
            (survey.FindChild("Value2", true, false) as Button).GrabFocus();
            await Press(t, "ui_accept");
            t.Tree.Paused = false;
            t.Equal("experience_survey_answer 2", $"{log[^1].Name} {log[^1].Fields["value"]}", "answered during a pause");
        }
    }

    public class IdleWatchTests
    {
        static IdleWatch Make(TestContext t, List<string> log)
        {
            var watch = new IdleWatch { IdleAfterS = 0.2 };
            watch.Observed += (name, _) => log.Add(name);
            t.Scratch.AddChild(watch);
            return watch;
        }

        static void Space(bool pressed) =>
            Input.ParseInputEvent(new InputEventKey { Keycode = Key.Space, PhysicalKeycode = Key.Space, Pressed = pressed });

        static void Stick(float value) =>
            Input.ParseInputEvent(new InputEventJoypadMotion { Axis = JoyAxis.LeftX, AxisValue = value });

        [GodotTest]
        public static async Task IdleAfterQuietEndsOnInputAndHeldKeysCount(TestContext t)
        {
            var log = new List<string>();
            IdleWatch watch = Make(t, log);
            await t.Seconds(0.35);
            t.Equal("experience_idle_start", string.Join(" ", log), "idle after the quiet time");
            t.Check(watch.Idle, "idle flag");
            Space(true);
            await t.ProcessFrames(2);
            t.Equal("experience_idle_start experience_idle_end", string.Join(" ", log), "the next input ends it");
            await t.Seconds(0.35);
            t.Equal(2, log.Count, "a held key is play, not idle");
            Space(false);
            await t.Seconds(0.35);
            t.Equal("experience_idle_start", log[^1], "idle again after release");
        }

        [GodotTest]
        public static async Task StickDriftIsNotInputButAHeldStickIs(TestContext t)
        {
            var log = new List<string>();
            Make(t, log);
            for (int i = 0; i < 8; i++)
            {
                Stick(0.05f);
                await t.Seconds(0.05);
            }
            t.Equal("experience_idle_start", string.Join(" ", log), "drift below the deadzone does not count");
            Stick(0.9f);
            await t.Seconds(0.35);
            t.Equal("experience_idle_start experience_idle_end", string.Join(" ", log), "a held stick keeps the player active");
            Stick(0f);
            await t.Seconds(0.35);
            t.Equal("experience_idle_start", log[^1], "released stick goes idle");
        }

        [GodotTest]
        public static async Task PauseAndCutscenesAreNotIdle(TestContext t)
        {
            var log = new List<string>();
            IdleWatch watch = Make(t, log);
            t.Tree.Paused = true;
            await t.Seconds(0.35);
            t.Tree.Paused = false;
            t.Equal(0, log.Count, "no idle while the tree is paused");
            watch.Suspended = true;
            await t.Seconds(0.35);
            t.Equal(0, log.Count, "no idle while suspended");
            watch.Suspended = false;
            await t.Seconds(0.35);
            t.Equal("experience_idle_start", string.Join(" ", log), "counts again afterwards");
        }
    }

    public class PxPatternTests
    {
        static string Names(IEnumerable<GDict> events) => string.Join(" ", events.Select(e => e["event"].AsString()));

        [GodotTest]
        public static async Task ResultsScreenAsksOnceThenFocusesContinue(TestContext t)
        {
            var px = t.Tree.Root.GetNode<PxLog>("Px");
            int first = px.Events.Count;
            var screen = new ResultsScreen();
            var survey = new MicroSurvey { Name = "MicroSurvey", ArmDelayS = 0.1 };
            screen.AddChild(survey);
            var proceed = new Button { Name = "Continue" };
            screen.AddChild(proceed);
            t.Scratch.AddChild(screen);
            Task shown = screen.ShowResults("1-3", "success");
            await t.Seconds(0.2);
            t.Check(!proceed.HasFocus(), "Continue waits for the question");
            (survey.FindChild("Value5", true, false) as Button).GrabFocus();
            await MicroSurveyTests.Press(t, "ui_accept");
            await shown;
            t.Check(proceed.HasFocus(), "Continue focused after the answer");
            List<GDict> logged = px.Events.Skip(first).ToList();
            t.Equal("experience_survey_shown experience_survey_answer", Names(logged), "logged through Px");
            t.Equal("1-3 success 5", $"{logged[1]["segment"]} {logged[1]["outcome"]} {logged[1]["value"]}", "context and value");
            await screen.ShowResults("1-4", "fail");
            t.Check(proceed.HasFocus() && px.Events.Count == first + 2, "inside the gap: no second question");
        }

        [GodotTest]
        public static async Task PauseIsLoggedOnceAndIdleReachesTheLog(TestContext t)
        {
            var px = t.Tree.Root.GetNode<PxLog>("Px");
            int first = px.Events.Count;
            var game = new Game();
            game.AddChild(new IdleWatch { Name = "IdleWatch", IdleAfterS = 0.2 });
            t.Scratch.AddChild(game);
            game.SetPaused(true);
            game.SetPaused(true);
            await t.Seconds(0.3);
            game.SetPaused(false);
            await t.Seconds(0.35);
            List<GDict> logged = px.Events.Skip(first).ToList();
            t.Equal("experience_pause experience_resume experience_idle_start", Names(logged), "one pause, then idle once unpaused");
            PxMetrics.SessionReport report = PxMetrics.Session(logged);
            t.Check(report.PausedS > 0.25 && report.PausedS < 0.6, $"paused seconds from the log: {report.PausedS}");
        }
    }

    public class PxTelemetryTests
    {
        static List<GDict> Lines(string path) =>
            FileAccess.GetFileAsString(path).Split('\\n', System.StringSplitOptions.RemoveEmptyEntries)
                .Select(text => Json.ParseString(text).AsGodotDictionary()).ToList();

        static GDict Line(string name, long tMs, string level, GDict data = null, int v = 1)
        {
            var line = new GDict { ["v"] = v, ["event"] = name, ["seq"] = 0, ["session"] = "s1", ["t_ms"] = tMs,
                ["level"] = default(Variant), ["data"] = data ?? new GDict() };
            if (level != null)
                line["level"] = level;
            return line;
        }

        static string Names(IEnumerable<GDict> records) => string.Join(" ", records.Select(e => e["event"].AsString()));

        static bool Near(double?[] actual, params double[] expected) =>
            actual.Length == expected.Length && actual.Zip(expected).All(p => p.First is double a && Mathf.IsEqualApprox(a, p.Second));

        [GodotTest]
        public static void SchemaExampleSession(TestContext t)
        {
            var problems = new List<string>();
            List<GDict> records = PxMetrics.FromTelemetry(Lines("res://tests/schema_example.jsonl"), problems);
            t.Equal("session_start attempt_start death attempt_end session_end", Names(records), "level lines become attempts");
            t.Equal(0, problems.Count, "every line is schema v1");
            GDict death = records[2];
            t.Check(death["segment"].AsString() == "forest_1" && death["x"].AsDouble() == 412.3 && death["y"].AsDouble() == -96.0
                && death["cause"].AsString() == "enemy:slime", "level is the segment, pos is x and y");
            t.Check(!death.ContainsKey("pos") && !death.ContainsKey("data"), "flat record");
            t.Equal("1.2.0 success", $"{records[0]["build"]} {records[3]["outcome"]}", "build from the envelope, complete is success");
            PxMetrics.SessionReport report = PxMetrics.Session(records);
            PxMetrics.SegmentStats s = report.Segments["forest_1"];
            t.Equal("1 1 0 1", $"{s.Attempts} {s.Successes} {s.Fails} {s.Deaths}", "one attempt, cleared after a death that respawned");
            t.Check(Near(new double?[] { report.SessionS, s.ActiveS }, 41.2, 38.018), $"seconds from t_ms: {report.SessionS} {s.ActiveS}");
            t.Equal("after_success forest_1 0", $"{report.Quit.State} {report.Quit.Segment} {report.Problems.Count}", "quit after the clear");
        }

        [GodotTest]
        public static void RestartHesitationPauseAndSurveyFromAFile(TestContext t)
        {
            PxMetrics.SessionReport report = PxReport.FromFile("res://tests/telemetry_session.jsonl",
                new Dictionary<string, double> { ["forest_1"] = 94.0 });
            t.Equal("", string.Join("; ", report.Problems), "a clean v1 file");
            double?[] totals = { report.SessionS, report.PausedS, report.IdleS, report.ActiveS, report.IdleRatio };
            t.Check(Near(totals, 75.0, 15.0, 6.0, 54.0, 0.1), "session, paused, idle, active, idle ratio: " + string.Join(" ", totals));
            PxMetrics.SegmentStats s = report.Segments["forest_1"];
            t.Equal("3 1 1 1 2 1", $"{s.Attempts} {s.Successes} {s.Fails} {s.Abandons} {s.Deaths} {s.Hints}", "restart is abandon, fail is fail");
            t.Equal("2 0 1 0", $"{s.Retries} {s.Replays} {s.MaxFailStreak} {s.FailStreak}", "after a restart and with data.retry: chosen");
            t.Equal("3 1", $"{s.AttemptsToFirstSuccess} {s.FailsBeforeFirstHint}", "first clear, hint after one fail");
            double?[] paces = { s.ActiveS, s.TimeToFirstSuccessS, s.ParRatio };
            t.Check(Near(paces, 47.0, 47.0, 0.5), "hesitation and pause left out of attempt time: " + string.Join(" ", paces));
            t.Equal("after_success forest_1", $"{report.Quit.State} {report.Quit.Segment}", "quit after the clear");
        }

        [GodotTest]
        public static void RecordsFeedClustersAndSurvey(TestContext t)
        {
            List<GDict> records = PxMetrics.FromTelemetry(Lines("res://tests/telemetry_session.jsonl"));
            t.Equal("experience_idle_start experience_idle_end", Names(records.Skip(3).Take(2)), "a hesitation becomes an idle pair");
            t.Check(Near(new double?[] { records[3]["t"].AsDouble(), records[3]["after_s"].AsDouble() }, 15.31, 6.0),
                "at the hesitation line, backdated by idle_ms");
            t.Equal("1 1", $"{records.Count(e => e["event"].AsString() == "experience_pause")} {records.Count(e => e["event"].AsString() == "experience_resume")}",
                "the pause menu and the app background inside it are one pause");
            List<PxMetrics.DeathCluster> clusters = PxMetrics.DeathClusters(records, 64f, 2);
            t.Equal(1, clusters.Count, "both deaths in one cell");
            t.Equal("forest_1 (6, -2) 2", $"{clusters[0].Segment} {clusters[0].Cell} {clusters[0].Deaths}", "the cluster");
            PxMetrics.SurveyItem fair = PxMetrics.Survey(records)["fair"];
            t.Equal("1 1 4 forest_1", $"{fair.Shown} {fair.Answered} {fair.Median} {records[^2]["segment"]}",
                "survey lines read under their telemetry names, segment from their context");
        }

        [GodotTest]
        public static void SkipsUnknownLinesAndKeepsHesitationBesideIdleWatch(TestContext t)
        {
            var problems = new List<string>();
            List<GDict> records = PxMetrics.FromTelemetry(new List<GDict> {
                Line("session_start", 0, null),
                null,
                Line("level_start", 10, "a", new() { ["attempt"] = 1 }),
                Line("death", 20, "a", new() { ["cause"] = "fall", ["pos"] = new Godot.Collections.Array { 1.0, 2.0 } }, 2),
                Line("experience_idle_start", 30000, "a", new() { ["after_s"] = 30.0 }),
                Line("experience_idle_end", 31000, "a"),
                Line("hesitation", 31000, "a", new() { ["idle_ms"] = 31000 }),
                Line("level_end", 32000, "a", new() { ["result"] = "won" }) }, problems);
            t.Equal(2, problems.Count, "a torn line and a v2 line are skipped and reported: " + string.Join("; ", problems));
            t.Equal("session_start attempt_start experience_idle_start experience_idle_end hesitation attempt_end", Names(records),
                "with IdleWatch lines, hesitation stays a plain record");
            PxMetrics.SessionReport report = PxMetrics.Session(records);
            t.Check(Mathf.IsEqualApprox(report.IdleS, 31.0), $"the same silence counted once: {report.IdleS}");
            t.Equal("1 1", $"{report.Problems.Count} {report.Segments["a"].Abandons}", "an unknown result is reported, counted as abandon");
        }
    }
"""
TEST_COUNT = 19


class PlayerExperienceCSharpExamples(DotnetExampleCase):
    def test_published_csharp_passes(self):
        self.run_csharp(published_files(), TESTS, expect_passed=TEST_COUNT, project_settings=AUTOLOAD, timeout=300)
