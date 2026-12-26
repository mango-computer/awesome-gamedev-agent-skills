// Telemetry.cs (Godot 4.5+ .NET): local-first gameplay telemetry written as versioned JSON Lines.
// Register it as an autoload named "Telemetry" (Project Settings > Globals > Autoload) together
// with TelemetryFrameStats.cs and TelemetryErrorLogger.cs; C# code reaches it as Telemetry.Instance.
//
// Each session (one launch) writes user://telemetry/<UTC start>_<session>.jsonl, one JSON object
// per line, the same lines as telemetry.gd (godot-telemetry's references/event-schema.md,
// schema 1). Nothing is recorded until the player consents (telemetry/require_consent), and a
// sampled-out session records nothing at all. Settings are read from project settings named
// telemetry/<name>, for example telemetry/sample_rate=0.25. `-- --telemetry-dir=/abs/path` on
// the command line writes to another folder (automated playtests).
using System;
using System.Buffers;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;
using IO = System.IO;

public partial class Telemetry : Node
{
    public enum Detail { Core, Standard, Verbose }

    public const int SchemaVersion = 1;
    public const string Writer = "Telemetry.cs/1";
    // Written to disk at once, so a crash or a killed app loses as little as possible.
    private static readonly HashSet<string> Urgent = new()
        { "session_start", "session_end", "level_end", "run_end", "app_background", "error" };

    public static Telemetry Instance { get; private set; }

    public bool Enabled { get; set; } = true;
    public bool RequireConsent { get; set; } = true;
    public double SampleRate { get; set; } = 1.0;          // share of sessions recorded, decided once per session
    public Detail DetailLevel { get; set; } = Detail.Standard; // events above this level are not recorded
    public string Directory { get; set; } = "user://telemetry";
    public double FlushIntervalS { get; set; } = 5.0;
    public int FlushEvents { get; set; } = 50;
    public long MaxSessionBytes { get; set; } = 4 * 1024 * 1024;
    public int KeepFiles { get; set; } = 30;               // newest session files kept; older ones are deleted
    public double PerfWindowS { get; set; } = 10.0;        // one perf event per window; 0 turns the sampler off
    public double HitchMs { get; set; } = 50.0;            // a frame at least this long is a hitch (3 frames at 60 Hz)
    public double HesitationS { get; set; } = 5.0;         // nothing pressed, held or moved this long during play; 0 = off
    public int MaxErrorEvents { get; set; } = 50;
    public bool ExpectInput { get; set; } = true;          // set false in cutscenes so silence is not hesitation

    public string SessionId { get; private set; } = "";
    public string RunId { get; private set; } = "";
    public string LevelId { get; private set; } = "";
    public string FilePath { get; private set; } = "";
    public bool IsRecording { get; private set; }
    public string ConsentState { get; private set; } = "unknown"; // "unknown", "granted" or "denied"

    private static readonly JsonWriterOptions JsonOptions = new()
        { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping }; // keep "é" readable, as JSON.stringify does
    private readonly ArrayBufferWriter<byte> _lineBuffer = new();
    private readonly List<string> _buffer = new();
    private readonly Dictionary<string, int> _attempts = new();
    private readonly Dictionary<string, int> _errorSeen = new();
    private readonly HashSet<string> _presentSettings = new();
    private readonly TelemetryErrorLogger _tap = new();
    private TelemetryFrameStats _frames = new();
    private string _build = "dev";
    private long _seq;
    private long _bytes;
    private long _dropped;
    private ulong _startUsec;
    private double _gameMs;
    private double _sinceFlush;
    private string _endReason = "quit";
    private double _runStartMs;
    private double _levelStartMs;
    private ulong _levelStartUsec;
    private int _levelDeaths;
    private string _checkpointId = "";
    private double _checkpointMs;
    private ulong _lastInputUsec;
    private readonly HashSet<(int Device, JoyAxis Axis)> _heldAxes = new();   // sticks pushed past 0.5
    private double _idleSinceMs = -1.0;
    private ulong _backgroundUsec;
    private ulong _lastFrameUsec;
    private long _compiles;
    private int _windowHitchEvents;
    private int _errorTotal;
    private int _errorEvents;

    public override void _EnterTree() => Instance = this;

    public override void _Ready()
    {
        ProcessMode = ProcessModeEnum.Always;
        // GetSetting() ignores feature-tag overrides such as require_consent.editor=false, and
        // GetSettingWithOverride() warns about keys that do not exist: read only the keys present.
        foreach (GodotDictionary property in ProjectSettings.Singleton.GetPropertyList())
        {
            string name = property["name"].AsString();
            if (name.StartsWith("telemetry/", StringComparison.Ordinal))
                _presentSettings.Add(name.Split('.')[0]);
        }
        Enabled = ReadSetting("enabled", Enabled).AsBool();
        RequireConsent = ReadSetting("require_consent", RequireConsent).AsBool();
        SampleRate = ReadSetting("sample_rate", SampleRate).AsDouble();
        DetailLevel = (Detail)ReadSetting("detail", (int)DetailLevel).AsInt32();
        Directory = ReadSetting("directory", Directory).AsString();
        FlushIntervalS = ReadSetting("flush_interval_s", FlushIntervalS).AsDouble();
        FlushEvents = ReadSetting("flush_events", FlushEvents).AsInt32();
        MaxSessionBytes = ReadSetting("max_session_bytes", MaxSessionBytes).AsInt64();
        KeepFiles = ReadSetting("keep_files", KeepFiles).AsInt32();
        PerfWindowS = ReadSetting("perf_window_s", PerfWindowS).AsDouble();
        HitchMs = ReadSetting("hitch_ms", HitchMs).AsDouble();
        HesitationS = ReadSetting("hesitation_s", HesitationS).AsDouble();
        MaxErrorEvents = ReadSetting("max_error_events", MaxErrorEvents).AsInt32();
        foreach (string arg in OS.GetCmdlineUserArgs())
        {
            if (arg.StartsWith("--telemetry-dir=", StringComparison.Ordinal))
                Directory = arg["--telemetry-dir=".Length..];
        }
        string version = ProjectSettings.GetSetting("application/config/version", "").AsString();
        _build = string.IsNullOrEmpty(version) ? "dev" : version;
        var config = new ConfigFile();
        if (config.Load(Directory.PathJoin("consent.cfg")) == Error.Ok)
            ConsentState = config.GetValue("telemetry", "consent", "unknown").AsString();
        OS.AddLogger(_tap);
        StartSession();
    }

    public override void _ExitTree()
    {
        EndSession(_endReason);
        OS.RemoveLogger(_tap);
        if (Instance == this)
            Instance = null;
    }

    public override void _Notification(int what)
    {
        switch ((long)what)
        {
            case NotificationWMCloseRequest:
                _endReason = "window_closed";   // the game may still cancel; the session ends on exit
                Flush();
                break;
            case NotificationApplicationFocusOut:
                Flush();
                break;
            case NotificationApplicationPaused:
                // Mobile: the OS may kill a suspended app without another callback.
                _backgroundUsec = Time.GetTicksUsec();
                Track("app_background", null, Detail.Core);
                break;
            case NotificationApplicationResumed:
                if (_backgroundUsec > 0)
                    Track("app_foreground", new GodotDictionary
                        { ["background_ms"] = (long)(Time.GetTicksUsec() - _backgroundUsec) / 1000 }, Detail.Core);
                _backgroundUsec = 0;
                _lastFrameUsec = 0;                 // the time away is not a frame
                break;
            case NotificationCrash:
                EndSession("crash");
                break;
        }
    }

    public override void _Process(double delta)
    {
        if (!IsRecording)
            return;
        ulong now = Time.GetTicksUsec();
        if (GetTree().Paused)
        {
            _lastInputUsec = now;                   // time in a pause menu is not hesitation
        }
        else
        {
            _gameMs += delta * 1000.0;              // delta already follows Engine.TimeScale
            if (Input.IsAnythingPressed() || _heldAxes.Count > 0)
                _lastInputUsec = now;               // holding a key, button or stick is play, not hesitation
        }
        DrainErrors();
        SampleFrame(now);
        WatchHesitation(now);
        _sinceFlush += delta;
        if (_sinceFlush >= FlushIntervalS)
            Flush();
    }

    public override void _Input(InputEvent @event)
    {
        if (@event is InputEventJoypadMotion stick)
        {
            if (Mathf.Abs(stick.AxisValue) > 0.5f)
                _heldAxes.Add((stick.Device, stick.Axis));
            else
                _heldAxes.Remove((stick.Device, stick.Axis));
        }
        bool active = @event switch
        {
            InputEventJoypadMotion motion => Mathf.Abs(motion.AxisValue) > 0.5f,
            InputEventMouseMotion or InputEventScreenDrag => true,
            _ => @event.IsPressed() && !@event.IsEcho(),
        };
        if (!active)
            return;
        CloseHesitation();
        _lastInputUsec = Time.GetTicksUsec();
    }

    // --- Consent -------------------------------------------------------------------------------

    public void SetConsent(bool granted)
    {
        ConsentState = granted ? "granted" : "denied";
        IO.Directory.CreateDirectory(ProjectSettings.GlobalizePath(Directory));
        var config = new ConfigFile();
        config.SetValue("telemetry", "consent", ConsentState);
        config.Save(Directory.PathJoin("consent.cfg"));
        if (granted)
        {
            StartSession();
            return;
        }
        IsRecording = false;                        // opting out stops at once and erases what was kept
        _buffer.Clear();
        DeleteData();
    }

    public void DeleteData()
    {
        string folder = ProjectSettings.GlobalizePath(Directory);
        if (!IO.Directory.Exists(folder))
            return;
        foreach (string file in IO.Directory.GetFiles(folder, "*.jsonl"))
            IO.File.Delete(file);
    }

    // --- Session -------------------------------------------------------------------------------

    public void StartSession()
    {
        // A refusal always wins, even where consent is not required (editor runs).
        if (IsRecording || !Enabled || ConsentState == "denied" || (RequireConsent && ConsentState != "granted"))
            return;
        SessionId = NewId();
        if (SampleRate < 1.0 && Convert.ToUInt32(SessionId[..8], 16) / 4294967296.0 >= SampleRate)
            return;                                 // the same id always gives the same decision
        IO.Directory.CreateDirectory(ProjectSettings.GlobalizePath(Directory));
        PruneFiles();
        string stamp = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmss'Z'", CultureInfo.InvariantCulture);
        FilePath = Directory.PathJoin($"{stamp}_{SessionId[..8]}.jsonl");
        _seq = 0;
        _bytes = 0;
        _dropped = 0;
        _buffer.Clear();
        _startUsec = Time.GetTicksUsec();
        _gameMs = 0.0;
        _sinceFlush = 0.0;
        _endReason = "quit";
        _attempts.Clear();
        RunId = "";
        LevelId = "";
        _frames = new TelemetryFrameStats { HitchMs = HitchMs };
        _lastFrameUsec = 0;
        _compiles = PipelineCompiles();
        _lastInputUsec = _startUsec;
        _idleSinceMs = -1.0;
        _tap.Take();                                // errors from before the session are not counted
        _errorTotal = 0;
        _errorEvents = 0;
        _errorSeen.Clear();
        IsRecording = true;
        Track("session_start", new GodotDictionary
        {
            ["writer"] = Writer,
            ["platform"] = OS.GetName(),
            ["engine"] = Engine.GetVersionInfo()["string"],
            ["debug"] = OS.IsDebugBuild(),
            ["locale"] = OS.GetLocaleLanguage(),
            ["sample_rate"] = SampleRate,
            ["detail"] = (int)DetailLevel,
        }, Detail.Core);
        if (OS.IsDebugBuild() || Directory != "user://telemetry")
            GD.Print($"TELEMETRY session={SessionId} file={ProjectSettings.GlobalizePath(FilePath)}");
    }

    public void EndSession(string reason = "quit")
    {
        if (!IsRecording)
            return;
        DrainErrors();
        CloseHesitation();
        EmitPerfWindow();
        Track("session_end", new GodotDictionary
            { ["reason"] = reason, ["events"] = _seq + 1, ["dropped"] = _dropped, ["errors"] = _errorTotal }, Detail.Core);
        IsRecording = false;
    }

    // --- Gameplay events -----------------------------------------------------------------------

    public bool Track(string eventName, GodotDictionary data = null, Detail detail = Detail.Standard)
    {
        if (!IsRecording || detail > DetailLevel)
            return false;
        // Standard and verbose events stop at three quarters of the cap: the last quarter is kept for
        // core events (errors, deaths, the ends of levels and of the session), so noise never hides them.
        long cap = detail == Detail.Core ? MaxSessionBytes : MaxSessionBytes - MaxSessionBytes / 4;
        if (_bytes >= cap && eventName != "session_end")
        {
            _dropped++;
            return false;
        }
        _lineBuffer.ResetWrittenCount();
        using (var json = new Utf8JsonWriter(_lineBuffer, JsonOptions))
        {
            json.WriteStartObject();
            json.WriteNumber("v", SchemaVersion);
            json.WriteString("event", eventName);
            json.WriteNumber("seq", _seq);
            json.WriteString("session", SessionId);
            WriteNullable(json, "run", RunId);
            json.WriteString("build", _build);
            json.WriteString("ts", DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", CultureInfo.InvariantCulture));
            json.WriteNumber("t_ms", (long)(Time.GetTicksUsec() - _startUsec) / 1000);
            json.WriteNumber("game_ms", (long)_gameMs);
            WriteNullable(json, "level", LevelId);
            json.WritePropertyName("data");
            WriteVariant(json, data ?? new GodotDictionary());
            json.WriteEndObject();
        }
        // Utf8JsonWriter refuses a second top-level value, so each line gets its own pass.
        string line = Encoding.UTF8.GetString(_lineBuffer.WrittenSpan);
        _seq++;
        _buffer.Add(line);
        _bytes += _lineBuffer.WrittenCount + 1;
        if (Urgent.Contains(eventName) || _buffer.Count >= FlushEvents)
            Flush();
        return true;
    }

    public void StartRun(GodotDictionary data = null)
    {
        RunId = NewId();
        _runStartMs = _gameMs;
        Track("run_start", data, Detail.Core);
    }

    public void EndRun(string result, GodotDictionary data = null)
    {
        var payload = new GodotDictionary { ["result"] = result, ["run_ms"] = (long)(_gameMs - _runStartMs) };
        Merge(payload, data);                       // the game's extra fields never replace the core ones
        Track("run_end", payload, Detail.Core);
        RunId = "";
    }

    public void StartLevel(string id, GodotDictionary data = null)
    {
        if (LevelId != "")
            EndLevel(id == LevelId ? "restart" : "quit");
        EmitPerfWindow();                           // perf windows never mix two levels
        LevelId = id;
        _attempts[id] = _attempts.GetValueOrDefault(id) + 1;
        _levelStartMs = _gameMs;
        _levelStartUsec = Time.GetTicksUsec();
        _levelDeaths = 0;
        _checkpointId = "";
        _checkpointMs = _gameMs;
        _lastInputUsec = Time.GetTicksUsec();
        var payload = new GodotDictionary { ["attempt"] = _attempts[id] };
        Merge(payload, data);
        Track("level_start", payload, Detail.Core);
    }

    // result: "complete", "fail" (the attempt is over), "quit" (left unfinished) or "restart".
    public void EndLevel(string result, GodotDictionary data = null)
    {
        if (LevelId == "")
            return;
        CloseHesitation();
        EmitPerfWindow();
        var payload = new GodotDictionary
        {
            ["result"] = result,
            ["attempt"] = _attempts.GetValueOrDefault(LevelId, 1),
            ["level_ms"] = (long)(_gameMs - _levelStartMs),
            ["real_ms"] = (long)(Time.GetTicksUsec() - _levelStartUsec) / 1000,
            ["deaths"] = _levelDeaths,
        };
        Merge(payload, data);
        Track("level_end", payload, Detail.Core);
        LevelId = "";
    }

    public void Checkpoint(string id, GodotDictionary data = null)
    {
        _checkpointId = id;
        _checkpointMs = _gameMs;
        var payload = new GodotDictionary { ["id"] = id, ["level_ms"] = (long)(_gameMs - _levelStartMs) };
        Merge(payload, data);
        Track("checkpoint", payload, Detail.Core);
    }

    // cause: a stable id such as "enemy:slime", "fall" or "spikes".
    public void Death(string cause, Vector2 pos, GodotDictionary data = null) =>
        Death(cause, new Godot.Collections.Array { Math.Round(pos.X, 1), Math.Round(pos.Y, 1) }, data);

    public void Death(string cause, Vector3 pos, GodotDictionary data = null) =>
        Death(cause, new Godot.Collections.Array { Math.Round(pos.X, 1), Math.Round(pos.Y, 1), Math.Round(pos.Z, 1) }, data);

    public void Death(string cause, GodotDictionary data = null) => Death(cause, (Godot.Collections.Array)null, data);

    private void Death(string cause, Godot.Collections.Array pos, GodotDictionary data)
    {
        _levelDeaths++;
        var payload = new GodotDictionary
        {
            ["cause"] = cause,
            ["attempt"] = LevelId == "" ? 0 : _attempts.GetValueOrDefault(LevelId),
            ["level_ms"] = (long)(_gameMs - _levelStartMs),
            ["since_checkpoint_ms"] = (long)(_gameMs - _checkpointMs),
            ["checkpoint"] = NullIfEmpty(_checkpointId),
        };
        if (pos != null)
            payload["pos"] = pos;
        Merge(payload, data);
        Track("death", payload, Detail.Core);
    }

    public void Progress(string step, GodotDictionary data = null)
    {
        var payload = new GodotDictionary { ["step"] = step };
        Merge(payload, data);
        Track("progress", payload, Detail.Core);
    }

    // delta > 0 is a source (reward, pickup), delta < 0 a sink (shop, upgrade, death penalty).
    public void Economy(string currency, double delta, double balance, string reason) =>
        Track("economy", new GodotDictionary
            { ["currency"] = currency, ["delta"] = delta, ["balance"] = balance, ["reason"] = reason });

    public void Setting(string key, Variant value) =>
        Track("setting", new GodotDictionary { ["key"] = key, ["value"] = value });

    public void Flush()
    {
        _sinceFlush = 0.0;
        if (_buffer.Count == 0 || FilePath == "")
            return;
        // Append and close each time: a closed file survives a crash. (C# cannot export to the
        // Web, where telemetry.gd relies on the same rule to reach IndexedDB.)
        try
        {
            IO.File.AppendAllText(ProjectSettings.GlobalizePath(FilePath),
                string.Join('\n', _buffer) + "\n", new UTF8Encoding(false));
        }
        catch (Exception exception) when (exception is IO.IOException or UnauthorizedAccessException)
        {
            IsRecording = false;                    // unwritable folder: stop instead of failing every frame
        }
        _buffer.Clear();
    }

    // --- Internals -----------------------------------------------------------------------------

    private Variant ReadSetting(string key, Variant fallback) =>
        _presentSettings.Contains("telemetry/" + key) ? ProjectSettings.GetSettingWithOverride("telemetry/" + key) : fallback;

    private static Variant NullIfEmpty(string text) => text == "" ? new Variant() : Variant.From(text);

    // Fully qualified: Godot also has a RandomNumberGenerator class.
    private static string NewId() =>
        Convert.ToHexStringLower(System.Security.Cryptography.RandomNumberGenerator.GetBytes(16));

    private static void Merge(GodotDictionary payload, GodotDictionary extra)
    {
        if (extra != null)
            payload.Merge(extra, overwrite: false);
    }

    private void PruneFiles()
    {
        var files = new List<string>(IO.Directory.GetFiles(ProjectSettings.GlobalizePath(Directory), "*.jsonl"));
        files.Sort(StringComparer.Ordinal);         // names start with the UTC start time
        while (files.Count >= Math.Max(KeepFiles, 1))
        {
            IO.File.Delete(files[0]);
            files.RemoveAt(0);
        }
    }

    private void SampleFrame(ulong now)
    {
        if (PerfWindowS <= 0.0)
            return;
        long compiles = PipelineCompiles();
        if (_lastFrameUsec > 0)
        {
            // Wall time between frames, measured here because delta can be clamped or scaled.
            double ms = (now - _lastFrameUsec) / 1000.0;
            if (_frames.Add(ms) && _windowHitchEvents < 5)
            {
                _windowHitchEvents++;
                Track("hitch", new GodotDictionary { ["ms"] = Math.Round(ms, 1), ["compiles"] = compiles - _compiles });
            }
            if (_frames.TotalMs >= PerfWindowS * 1000.0)
                EmitPerfWindow();
        }
        _compiles = compiles;
        _lastFrameUsec = now;
    }

    private void EmitPerfWindow()
    {
        _windowHitchEvents = 0;
        if (_frames.Count == 0)
            return;
        GodotDictionary data = _frames.Take();
        // MemoryStatic is 0 in release exports; video memory and draw calls are not.
        data["mem_mb"] = Math.Round(Performance.GetMonitor(Performance.Monitor.MemoryStatic) / 1048576.0, 1);
        data["vram_mb"] = Math.Round(Performance.GetMonitor(Performance.Monitor.RenderVideoMemUsed) / 1048576.0, 1);
        data["draw_calls"] = (long)Performance.GetMonitor(Performance.Monitor.RenderTotalDrawCallsInFrame);
        data["nodes"] = (long)Performance.GetMonitor(Performance.Monitor.ObjectNodeCount);
        Track("perf", data);
    }

    private static long PipelineCompiles() => (long)(
        Performance.GetMonitor(Performance.Monitor.PipelineCompilationsCanvas)
        + Performance.GetMonitor(Performance.Monitor.PipelineCompilationsMesh)
        + Performance.GetMonitor(Performance.Monitor.PipelineCompilationsSurface)
        + Performance.GetMonitor(Performance.Monitor.PipelineCompilationsDraw)
        + Performance.GetMonitor(Performance.Monitor.PipelineCompilationsSpecialization));

    private void WatchHesitation(ulong now)
    {
        if (HesitationS <= 0.0 || LevelId == "" || !ExpectInput || GetTree().Paused)
        {
            if (_idleSinceMs < 0.0)
                _lastInputUsec = now;
            return;
        }
        if (_idleSinceMs < 0.0 && now - _lastInputUsec >= (ulong)(HesitationS * 1_000_000.0))
            _idleSinceMs = _gameMs - _levelStartMs - HesitationS * 1000.0;
    }

    private void CloseHesitation()
    {
        if (_idleSinceMs < 0.0)
            return;
        Track("hesitation", new GodotDictionary
        {
            ["idle_ms"] = (long)(Time.GetTicksUsec() - _lastInputUsec) / 1000,
            ["level_ms"] = (long)Math.Max(_idleSinceMs, 0.0),
            ["checkpoint"] = NullIfEmpty(_checkpointId),
        });
        _idleSinceMs = -1.0;
    }

    private void DrainErrors()
    {
        foreach (TelemetryErrorLogger.Entry error in _tap.Take())
        {
            _errorTotal++;
            string key = error.Source + "|" + error.Message;
            _errorSeen[key] = _errorSeen.GetValueOrDefault(key) + 1;
            if (_errorSeen[key] > 3 || _errorEvents >= MaxErrorEvents)
                continue;                           // repeats are counted in session_end, not logged
            _errorEvents++;
            Track("error", new GodotDictionary
            {
                ["kind"] = error.Kind,
                ["message"] = Scrub(error.Message),
                ["source"] = Scrub(error.Source),
                ["function"] = error.Function,
            }, Detail.Core);
        }
    }

    // Absolute paths in engine messages contain the player's account name.
    public static string Scrub(string text)
    {
        text = text.Replace(OS.GetUserDataDir(), "user:/");
        foreach (string variable in new[] { "HOME", "USERPROFILE" })
        {
            string home = OS.GetEnvironment(variable);
            if (home.Length > 1)
                text = text.Replace(home, "~");
        }
        text = string.Join(' ', text.Split('\n', StringSplitOptions.RemoveEmptyEntries)).Trim();
        return text.Length > 200 ? text[..200] : text;
    }

    private static void WriteNullable(Utf8JsonWriter json, string name, string value)
    {
        if (value == "")
            json.WriteNull(name);
        else
            json.WriteString(name, value);
    }

    // Same rules as telemetry.gd: vectors become arrays, values that are not finite become null.
    private static void WriteVariant(Utf8JsonWriter json, Variant value)
    {
        switch (value.VariantType)
        {
            case Variant.Type.Nil:
                json.WriteNullValue();
                break;
            case Variant.Type.Bool:
                json.WriteBooleanValue(value.AsBool());
                break;
            case Variant.Type.Int:
                json.WriteNumberValue(value.AsInt64());
                break;
            case Variant.Type.Float:
                WriteDouble(json, value.AsDouble());
                break;
            case Variant.Type.String or Variant.Type.StringName or Variant.Type.NodePath:
                json.WriteStringValue(value.AsString());
                break;
            case Variant.Type.Vector2 or Variant.Type.Vector2I:
                Vector2 v2 = value.AsVector2();
                json.WriteStartArray();
                WriteDouble(json, v2.X);
                WriteDouble(json, v2.Y);
                json.WriteEndArray();
                break;
            case Variant.Type.Vector3 or Variant.Type.Vector3I:
                Vector3 v3 = value.AsVector3();
                json.WriteStartArray();
                WriteDouble(json, v3.X);
                WriteDouble(json, v3.Y);
                WriteDouble(json, v3.Z);
                json.WriteEndArray();
                break;
            case Variant.Type.Dictionary:
                json.WriteStartObject();
                foreach (var (key, item) in value.AsGodotDictionary())
                {
                    json.WritePropertyName(key.AsString());
                    WriteVariant(json, item);
                }
                json.WriteEndObject();
                break;
            case Variant.Type.Array:
                json.WriteStartArray();
                foreach (Variant item in value.AsGodotArray())
                    WriteVariant(json, item);
                json.WriteEndArray();
                break;
            case >= Variant.Type.PackedByteArray:
                json.WriteStartArray();
                foreach (Variant item in value.AsGodotArray())
                    WriteVariant(json, item);
                json.WriteEndArray();
                break;
            default:
                json.WriteStringValue(value.ToString());
                break;
        }
    }

    private static void WriteDouble(Utf8JsonWriter json, double number)
    {
        if (double.IsFinite(number))
            json.WriteNumberValue(number);
        else
            json.WriteNullValue();
    }
}
