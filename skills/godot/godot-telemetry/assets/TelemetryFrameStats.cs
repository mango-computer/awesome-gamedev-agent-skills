using System;
using System.Collections.Generic;

// Frame times of one perf window: exact percentiles for the window, plus a histogram on fixed
// edges (Edges) so an analyzer can merge windows and sessions without averaging percentiles.
// Plain C# (no Godot base class), so it can be tested without a scene.
public sealed class TelemetryFrameStats
{
    // Upper edges in ms: refresh intervals of 120, 90, 60, 50, 40, 30, 20 and 15 Hz plus 0.1 ms of
    // tolerance, then 100 ms, 250 ms and 1 s. The last bucket counts slower frames.
    public static readonly double[] Edges = { 8.4, 11.2, 16.8, 20.0, 25.0, 33.4, 50.0, 66.8, 100.0, 250.0, 1000.0 };

    public double HitchMs { get; set; } = 50.0;
    public double TotalMs { get; private set; }
    public int Count => _times.Count;

    private readonly List<double> _times = new();
    private readonly long[] _hist = new long[Edges.Length + 1];
    private int _hitches;

    // Returns true when the frame is a hitch.
    public bool Add(double ms)
    {
        _times.Add(ms);
        TotalMs += ms;
        int bucket = Edges.Length;
        for (int i = 0; i < Edges.Length; i++)
        {
            if (ms <= Edges[i])
            {
                bucket = i;
                break;
            }
        }
        _hist[bucket]++;
        if (ms < HitchMs)
            return false;
        _hitches++;
        return true;
    }

    public Godot.Collections.Dictionary Take()
    {
        var sorted = new List<double>(_times);
        sorted.Sort();
        var hist = new Godot.Collections.Array();
        foreach (long count in _hist)
            hist.Add(count);
        var result = new Godot.Collections.Dictionary
        {
            ["window_ms"] = (long)TotalMs,
            ["frames"] = sorted.Count,
            ["fps"] = Math.Round(sorted.Count * 1000.0 / Math.Max(TotalMs, 0.001), 1),
            ["ft_p50"] = Math.Round(Percentile(sorted, 50.0), 2),
            ["ft_p95"] = Math.Round(Percentile(sorted, 95.0), 2),
            ["ft_p99"] = Math.Round(Percentile(sorted, 99.0), 2),
            ["ft_max"] = Math.Round(sorted.Count > 0 ? sorted[^1] : 0.0, 2),
            ["ft_worst1"] = Math.Round(WorstMean(sorted, 1.0), 2),
            ["hitches"] = _hitches,
            ["hist"] = hist,
        };
        _times.Clear();
        Array.Clear(_hist);
        _hitches = 0;
        TotalMs = 0.0;
        return result;
    }

    // Nearest-rank percentile of an ascending list.
    public static double Percentile(IReadOnlyList<double> sorted, double p)
    {
        if (sorted.Count == 0)
            return 0.0;
        int rank = (int)Math.Ceiling(p / 100.0 * sorted.Count);
        return sorted[Math.Clamp(rank - 1, 0, sorted.Count - 1)];
    }

    // Mean of the slowest p percent of frames (at least one): the frame-time form of "1% low" FPS.
    public static double WorstMean(IReadOnlyList<double> sorted, double p)
    {
        if (sorted.Count == 0)
            return 0.0;
        int n = Math.Max(1, (int)Math.Ceiling(p / 100.0 * sorted.Count));
        double total = 0.0;
        for (int i = sorted.Count - n; i < sorted.Count; i++)
            total += sorted[i];
        return total / n;
    }
}
