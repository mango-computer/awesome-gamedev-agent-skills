// PerfProbe.cs (Godot 4.4+ .NET): frame, GPU and stall log for testing on a phone.
// Add it as an autoload named PerfProbe in the build you install, then read the log on the host:
//   adb logcat -s godot:I
// Every Interval seconds it prints one PERF line. Any frame longer than StallMs gets its own
// "PERF stall" line at once, with the pipelines compiled since the previous frame, so a freeze
// can be told apart: shader/pipeline compilation, loading, or script work.
// PerfProbe.Measure("label", () => Step()) times one step (scene load, mesh build) and prints it.
using System;
using System.Globalization;
using Godot;

public partial class PerfProbe : Node
{
    [Export] public double Interval { get; set; } = 2.0;
    [Export] public double StallMs { get; set; } = 500.0;

    // Numbers print as "29.5" on any phone locale; the current culture could give "29,5".
    private static readonly CultureInfo Invariant = CultureInfo.InvariantCulture;

    private double _elapsed;
    private int _frames;
    private double _worstMs;
    private ulong _lastUsec;
    private long _compilesAtLastFrame;

    public override void _Ready()
    {
        ProcessMode = ProcessModeEnum.Always;
        RenderingServer.ViewportSetMeasureRenderTime(GetViewport().GetViewportRid(), true);
        GD.Print(string.Create(Invariant, $"PERF start renderer={RenderingServer.GetCurrentRenderingMethod()} " +
            $"gpu=\"{RenderingServer.GetVideoAdapterName()}\" device=\"{OS.GetModelName()}\""));
        _lastUsec = Time.GetTicksUsec();
        _compilesAtLastFrame = PipelineCompiles();
    }

    public override void _Process(double delta)
    {
        // Wall time between frames: `delta` is clamped and would hide a 20-second freeze.
        ulong now = Time.GetTicksUsec();
        double frameMs = (now - _lastUsec) / 1000.0;
        _lastUsec = now;
        long compiles = PipelineCompiles();
        if (frameMs > StallMs)
            GD.Print(string.Create(Invariant, $"PERF stall {(long)frameMs} ms in {SceneName()}, " +
                $"pipelines compiled meanwhile: {compiles - _compilesAtLastFrame}"));
        _compilesAtLastFrame = compiles;
        _elapsed += frameMs / 1000.0;
        _frames++;
        _worstMs = Math.Max(_worstMs, frameMs);
        if (_elapsed < Interval)
            return;
        Rid vp = GetViewport().GetViewportRid();
        double gpuMs = RenderingServer.ViewportGetMeasuredRenderTimeGpu(vp);
        double cpuMs = RenderingServer.ViewportGetMeasuredRenderTimeCpu(vp) + RenderingServer.GetFrameSetupTimeCpu();
        ulong tris = RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.TotalPrimitivesInFrame) / 1000;
        ulong draws = RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.TotalDrawCallsInFrame);
        ulong vramMb = RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.VideoMemUsed) / 1048576;
        GD.Print(string.Create(Invariant, $"PERF {SceneName()} fps={_frames / _elapsed:F1} worst={(long)_worstMs}ms " +
            $"gpu={gpuMs:F1}ms cpu_render={cpuMs:F1}ms tris={tris}k draws={draws} vram={vramMb}MB " +
            $"pipelines={compiles} scale3d={GetViewport().Scaling3DScale:F2}"));
        _elapsed = 0.0;
        _frames = 0;
        _worstMs = 0.0;
    }

    /// <summary>Runs <paramref name="step"/>, prints how long it took and returns its result.</summary>
    public static T Measure<T>(string label, Func<T> step)
    {
        ulong start = Time.GetTicksUsec();
        T result = step();
        GD.Print($"PERF step {label}: {(Time.GetTicksUsec() - start) / 1000} ms");
        return result;
    }

    /// <summary>The same for a step that returns nothing.</summary>
    public static void Measure(string label, Action step) => Measure(label, () => { step(); return 0; });

    private static long PipelineCompiles()
    {
        // Pipelines compiled so far (Godot 4.4+ monitors). Specializations compile in the background.
        long total = 0;
        foreach (Performance.Monitor monitor in new[] { Performance.Monitor.PipelineCompilationsCanvas,
                     Performance.Monitor.PipelineCompilationsMesh, Performance.Monitor.PipelineCompilationsSurface,
                     Performance.Monitor.PipelineCompilationsDraw })
            total += (long)Performance.GetMonitor(monitor);
        return total;
    }

    private string SceneName()
    {
        Node scene = GetTree().CurrentScene;
        return scene != null ? scene.SceneFilePath.GetFile().GetBaseName() : "-";
    }
}
