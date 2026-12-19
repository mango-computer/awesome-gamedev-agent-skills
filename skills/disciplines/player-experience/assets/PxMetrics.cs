// Player-experience proxies computed from logged events (Godot 4.8 .NET). No nodes, no I/O.
// Copy to the project. Events are Godot dictionaries in the order they were logged:
// {"event": name, "t": seconds since the session started, ...fields}, as PxLog records them.
// references/signals.md lists every event, field and result. godot-telemetry lines (schema v1)
// become such records with FromTelemetry. Do not sort events by time: two events with the same
// stamp (a death and its attempt_end) would swap.
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using GDict = Godot.Collections.Dictionary;

public static class PxMetrics
{
    public const string NameKey = "event";
    public const string TimeKey = "t";
    public const int TelemetryVersion = 1;

    static readonly string[] Axes = { "x", "y", "z" };

    public sealed class SegmentStats
    {
        public int Attempts { get; set; }
        public int Successes { get; set; }
        public int Fails { get; set; }
        public int Abandons { get; set; }
        public int Deaths { get; set; }
        public int Hints { get; set; }
        public int Retries { get; set; }
        public int Replays { get; set; }
        public int FailStreak { get; set; }
        public int MaxFailStreak { get; set; }
        public double ActiveS { get; set; }
        public int? AttemptsToFirstSuccess { get; set; }
        public double? TimeToFirstSuccessS { get; set; }
        public int? FailsBeforeFirstHint { get; set; }
        public double? ParRatio { get; set; }
    }

    public sealed record QuitPoint(string State, string Segment, double SinceLastS);

    public sealed class SessionReport
    {
        public double SessionS { get; set; }
        public double ActiveS { get; set; }
        public double PausedS { get; set; }
        public double IdleS { get; set; }
        public double IdleRatio { get; set; }
        public bool Ended { get; set; }
        public QuitPoint Quit { get; set; } = new("elsewhere", "", 0.0);
        public Dictionary<string, SegmentStats> Segments { get; } = new();
        public List<string> Problems { get; } = new();
    }

    public sealed record DeathCluster(string Segment, Vector2I Cell, Vector2 Center, int Deaths, double Share);

    public sealed class SurveyItem
    {
        public int Shown { get; set; }
        public int Answered { get; set; }
        public int Skipped { get; set; }
        public double ResponseRate { get; set; }
        public double? Median { get; set; }
        public SortedDictionary<int, int> Counts { get; } = new();
    }

    record struct Gap(double From, double To, string Kind);

    /// <summary>Proxies for one session. parS maps a segment id to the designer's target seconds
    /// for a first clear. A session that ends within quitWindowS of an attempt counts as quitting
    /// right after it.</summary>
    public static SessionReport Session(IReadOnlyList<GDict> events,
        IReadOnlyDictionary<string, double> parS = null, double quitWindowS = 60.0)
    {
        var report = new SessionReport();
        if (events.Count == 0)
            return report;
        double start = Time(events[0]);
        double end = Time(events[^1]);
        foreach (GDict e in events)
        {
            if (Name(e) == "session_start")
                start = Time(e);
            else if (Name(e) == "session_end")
            {
                end = Time(e);
                report.Ended = true;
            }
        }
        List<Gap> gaps = Gaps(events, start, end);
        List<Gap> inactive = Merge(gaps);
        report.SessionS = end - start;
        report.PausedS = gaps.Where(g => g.Kind == "paused").Sum(g => g.To - g.From);
        report.IdleS = gaps.Where(g => g.Kind == "idle").Sum(g => g.To - g.From);
        report.ActiveS = report.SessionS - Overlap(inactive, start, end);
        double awake = report.SessionS - report.PausedS;
        report.IdleRatio = awake > 0.0 ? report.IdleS / awake : 0.0;

        string open = "";                  // segment of the attempt in progress, "" when none
        double openT = 0.0;
        (string Segment, string Outcome, double T)? last = null;
        double latest = start;
        foreach (GDict e in events)
        {
            string name = Name(e);
            double t = Time(e);
            if (t < latest)
                report.Problems.Add($"time goes backwards at {name} (t={t:0.000})");
            latest = Math.Max(latest, t);
            string id = Text(e, "segment", open);
            if (id.Length == 0 || name is not ("attempt_start" or "attempt_end" or "death" or "experience_hint"))
                continue;
            if (!report.Segments.TryGetValue(id, out SegmentStats s))
                report.Segments[id] = s = new SegmentStats();
            switch (name)
            {
                case "attempt_start":
                    if (open.Length > 0)   // a restart without attempt_end abandons the open attempt
                    {
                        Finish(report.Segments[open], "abandon", openT, t, inactive);
                        last = (open, "abandon", t);
                    }
                    s.Attempts++;
                    if (s.Successes > 0)
                        s.Replays++;       // came back to something already cleared
                    else if (e.TryGetValue("retry", out Variant retry) && retry.AsBool())
                        s.Retries++;       // chose to try again; auto-restarts log retry = false
                    open = id;
                    openT = t;
                    break;
                case "attempt_end":
                    if (open != id)
                    {
                        report.Problems.Add($"attempt_end in {id} without its attempt_start");
                        continue;
                    }
                    string outcome = Text(e, "outcome", "");
                    if (outcome is not ("success" or "fail" or "abandon"))
                    {
                        report.Problems.Add($"unknown outcome '{outcome}' in {id}, counted as abandon");
                        outcome = "abandon";
                    }
                    Finish(s, outcome, openT, t, inactive);
                    last = (id, outcome, t);
                    open = "";
                    break;
                case "death":
                    s.Deaths++;
                    break;
                case "experience_hint":
                    s.Hints++;
                    s.FailsBeforeFirstHint ??= s.Fails;
                    break;
            }
        }

        if (open.Length > 0)
        {
            Finish(report.Segments[open], "abandon", openT, end, inactive);
            report.Quit = new QuitPoint("mid_attempt", open, 0.0);
        }
        else if (last is { } l && end - l.T <= quitWindowS)
            report.Quit = new QuitPoint("after_" + l.Outcome, l.Segment, end - l.T);
        else
            report.Quit = new QuitPoint("elsewhere", last?.Segment ?? "", end - (last?.T ?? start));
        foreach ((string id, SegmentStats s) in report.Segments)
        {
            if (parS != null && parS.TryGetValue(id, out double par) && s.TimeToFirstSuccessS is double first)
                s.ParRatio = first / par;
        }
        return report;
    }

    /// <summary>Grid cells where deaths pile up, over any number of sessions: cells with at least
    /// minDeaths, most deaths first. axisX and axisY name the position fields ("x", "z" for a 3D
    /// ground plane).</summary>
    public static List<DeathCluster> DeathClusters(IEnumerable<GDict> events, float cellSize = 64f,
        int minDeaths = 3, string axisX = "x", string axisY = "y")
    {
        var cells = new Dictionary<(string Segment, Vector2I Cell), (int Deaths, Vector2 Sum)>();
        var perSegment = new Dictionary<string, int>();
        foreach (GDict e in events)
        {
            if (Name(e) != "death" || !e.TryGetValue(axisX, out Variant x) || !e.TryGetValue(axisY, out Variant y))
                continue;
            string segment = Text(e, "segment", "");
            var where = new Vector2((float)x.AsDouble(), (float)y.AsDouble());
            var cell = new Vector2I(Mathf.FloorToInt(where.X / cellSize), Mathf.FloorToInt(where.Y / cellSize));
            cells.TryGetValue((segment, cell), out (int Deaths, Vector2 Sum) c);
            cells[(segment, cell)] = (c.Deaths + 1, c.Sum + where);
            perSegment[segment] = perSegment.GetValueOrDefault(segment) + 1;
        }
        return cells
            .Where(pair => pair.Value.Deaths >= minDeaths)
            .Select(pair => new DeathCluster(pair.Key.Segment, pair.Key.Cell, pair.Value.Sum / pair.Value.Deaths,
                pair.Value.Deaths, pair.Value.Deaths / (double)perSegment[pair.Key.Segment]))
            .OrderByDescending(c => c.Deaths)
            .ThenBy(c => c.Segment, StringComparer.Ordinal)
            .ThenBy(c => c.Cell.X)
            .ThenBy(c => c.Cell.Y)
            .ToList();
    }

    /// <summary>Micro-survey results per item over any number of sessions. Answers are ordinal,
    /// so the summary is a median and the count of each value, not a mean.</summary>
    public static Dictionary<string, SurveyItem> Survey(IEnumerable<GDict> events)
    {
        var items = new Dictionary<string, SurveyItem>();
        foreach (GDict e in events)
        {
            string name = Name(e);
            if (name is not ("experience_survey_shown" or "experience_survey_answer" or "experience_survey_skipped"))
                continue;
            string id = Text(e, "item", "");
            if (!items.TryGetValue(id, out SurveyItem s))
                items[id] = s = new SurveyItem();
            if (name == "experience_survey_shown")
                s.Shown++;
            else if (name == "experience_survey_skipped")
                s.Skipped++;
            else
            {
                s.Answered++;
                int value = e["value"].AsInt32();
                s.Counts[value] = s.Counts.GetValueOrDefault(value) + 1;
            }
        }
        foreach (SurveyItem s in items.Values)
        {
            s.ResponseRate = s.Shown > 0 ? s.Answered / (double)s.Shown : 0.0;
            List<int> values = s.Counts.SelectMany(pair => Enumerable.Repeat(pair.Key, pair.Value)).ToList();
            if (values.Count > 0)
                s.Median = (values[(values.Count - 1) / 2] + values[values.Count / 2]) / 2.0;
        }
        return items;
    }

    /// <summary>Records for Session, DeathClusters and Survey from godot-telemetry lines (schema v1),
    /// each parsed from one JSONL line, in file order. data is flattened, t = t_ms / 1000 and the
    /// envelope's level becomes segment; level_start/level_end become attempt_start/attempt_end;
    /// death pos becomes x, y (and z); a hesitation becomes an experience_idle_start/_end pair
    /// (unless IdleWatch lines are present) and app_background/app_foreground a pause. Lines that are not schema v1 events are skipped and
    /// described in problems.</summary>
    public static List<GDict> FromTelemetry(IEnumerable<GDict> lines, List<string> problems = null)
    {
        var valid = new List<GDict>();
        int number = 0;
        foreach (GDict line in lines)
        {
            number++;
            if (line == null || !Is(line, "event", Variant.Type.String) || !IsNumber(line, "t_ms")
                || !IsNumber(line, "v"))
                problems?.Add($"line {number} is not a telemetry event: skipped");
            else if (line["v"].AsDouble() != TelemetryVersion)
                problems?.Add($"line {number} has schema v{line["v"].AsInt32()}, not v{TelemetryVersion}: skipped");
            else
                valid.Add(line);
        }
        // With IdleWatch lines in the stream, hesitation stays a plain record: no silence counted twice.
        bool idleWatch = valid.Any(line => line["event"].AsString() == "experience_idle_start");
        var records = new List<GDict>();
        string session = null;
        var holds = new HashSet<string>();         // what keeps the game paused: "game" (pause menu), "app"
        var restarted = new HashSet<string>();     // levels whose last attempt ended in "restart"
        foreach (GDict line in valid)
        {
            string current = Text(line, "session", "");
            if (current != session)                // a new session starts with nothing paused
            {
                session = current;
                holds.Clear();
                restarted.Clear();
            }
            string name = line["event"].AsString();
            double t = line["t_ms"].AsDouble() / 1000.0;
            GDict record = Is(line, "data", Variant.Type.Dictionary)
                ? line["data"].AsGodotDictionary().Duplicate() : new GDict();
            if (Is(line, "level", Variant.Type.String))
                record["segment"] = line["level"];  // outside a level, data.segment (survey context) stays
            string segment = Text(record, "segment", "");
            switch (name)
            {
                case "session_start":
                    record["build"] = Text(line, "build", "");
                    break;
                case "level_start":
                    name = "attempt_start";
                    // The schema has no "player chose this" flag: data.retry when the game passed it,
                    // else a start right after the player restarted the same level.
                    if (!record.ContainsKey("retry"))
                        record["retry"] = restarted.Contains(segment);
                    restarted.Remove(segment);
                    break;
                case "level_end":
                    name = "attempt_end";
                    string result = Text(record, "result", "");
                    record["outcome"] = result switch      // Session reports any other value
                    {
                        "complete" => "success",
                        "fail" => "fail",
                        "quit" or "restart" => "abandon",
                        _ => result,
                    };
                    if (result == "restart")
                        restarted.Add(segment);
                    break;
                case "death":
                    if (Is(record, "pos", Variant.Type.Array))
                    {
                        Godot.Collections.Array pos = record["pos"].AsGodotArray();
                        for (int axis = 0; axis < Math.Min(pos.Count, 3); axis++)
                        {
                            if (pos[axis].VariantType is Variant.Type.Int or Variant.Type.Float)   // null when not finite
                                record[Axes[axis]] = pos[axis];
                        }
                    }
                    record.Remove("pos");
                    break;
                case "hesitation" when !idleWatch:
                    // Written when the silence ends: the start is backdated by the whole silence.
                    GDict start = record.Duplicate();
                    start["after_s"] = (IsNumber(record, "idle_ms") ? record["idle_ms"].AsDouble() : 0.0) / 1000.0;
                    records.Add(Record("experience_idle_start", t, start));
                    name = "experience_idle_end";
                    break;
                case "app_background" or "app_foreground" or "experience_pause" or "experience_resume":
                    bool wasPaused = holds.Count > 0;
                    string source = name.StartsWith("app_") ? "app" : "game";
                    if (name is "app_background" or "experience_pause")
                        holds.Add(source);
                    else
                        holds.Remove(source);
                    if (wasPaused == holds.Count > 0)
                        continue;                  // no change: still held, or nothing was paused
                    name = wasPaused ? "experience_resume" : "experience_pause";
                    break;
            }
            records.Add(Record(name, t, record));
        }
        return records;
    }

    static GDict Record(string name, double t, GDict fields)
    {
        fields[NameKey] = name;
        fields[TimeKey] = t;
        return fields;
    }

    static bool Is(GDict d, string key, Variant.Type type) =>
        d.TryGetValue(key, out Variant value) && value.VariantType == type;

    static bool IsNumber(GDict d, string key) => Is(d, key, Variant.Type.Int) || Is(d, key, Variant.Type.Float);

    static string Name(GDict e) => e[NameKey].AsString();

    static double Time(GDict e) => e[TimeKey].AsDouble();

    static string Text(GDict e, string key, string fallback) =>
        e.TryGetValue(key, out Variant value) ? value.AsString() : fallback;

    static void Finish(SegmentStats s, string outcome, double from, double to, List<Gap> inactive)
    {
        s.ActiveS += to - from - Overlap(inactive, from, to);
        if (outcome == "success")
        {
            s.Successes++;
            s.FailStreak = 0;
            if (s.AttemptsToFirstSuccess == null)
            {
                s.AttemptsToFirstSuccess = s.Attempts;
                s.TimeToFirstSuccessS = s.ActiveS;
            }
        }
        else if (outcome == "fail")
        {
            s.Fails++;
            s.FailStreak++;
            s.MaxFailStreak = Math.Max(s.MaxFailStreak, s.FailStreak);
        }
        else
            s.Abandons++;
    }

    /// <summary>Every pause and idle stretch, clipped to the session; open ones end with it.</summary>
    static List<Gap> Gaps(IReadOnlyList<GDict> events, double start, double end)
    {
        var gaps = new List<Gap>();
        var open = new Dictionary<string, double>();
        foreach (GDict e in events)
        {
            string name = Name(e);
            double t = Time(e);
            string starts = name switch { "experience_pause" => "paused", "experience_idle_start" => "idle", _ => null };
            string ends = name switch { "experience_resume" => "paused", "experience_idle_end" => "idle", _ => null };
            if (starts != null && !open.ContainsKey(starts))
            {
                // experience_idle_start is logged after_s seconds into the quiet stretch, so it starts earlier
                double afterS = e.TryGetValue("after_s", out Variant after) ? after.AsDouble() : 0.0;
                open[starts] = Math.Max(start, t - afterS);
            }
            else if (ends != null && open.Remove(ends, out double from))
                gaps.Add(new Gap(from, Math.Min(t, end), ends));
        }
        foreach ((string kind, double from) in open)
            gaps.Add(new Gap(from, end, kind));
        return gaps;
    }

    /// <summary>Overlapping gaps (idle inside a pause) joined, so no second is subtracted twice.</summary>
    static List<Gap> Merge(List<Gap> gaps)
    {
        var merged = new List<Gap>();
        foreach (Gap gap in gaps.OrderBy(g => g.From))
        {
            if (merged.Count > 0 && gap.From <= merged[^1].To)
                merged[^1] = merged[^1] with { To = Math.Max(merged[^1].To, gap.To) };
            else
                merged.Add(gap);
        }
        return merged;
    }

    static double Overlap(List<Gap> merged, double from, double to) =>
        merged.Sum(gap => Math.Max(0.0, Math.Min(to, gap.To) - Math.Max(from, gap.From)));
}
