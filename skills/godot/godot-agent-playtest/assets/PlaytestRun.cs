// PlaytestRun.cs (Godot 4.8 .NET): plays a scene with a bot and writes what happened as JSON Lines.
// C# twin of playtest_run.gd: the same options, events and log format, so playtest_report.py reads
// both. Copy it, PlaytestPolicies.cs and PlaytestErrorCatcher.cs to res://playtest/, build, and run
// from the project folder:
//   dotnet build
//   godot --headless --path . --fixed-fps 60 --script res://playtest/PlaytestRun.cs -- --policy random --seed 7
//
// Options after "--" (defaults in brackets): --scene PATH [main scene], --policy route|random|seek
// [random], --seed N [1], --time-limit S [60], --out PATH [user://playtest/<run>.jsonl], --run NAME,
// --route PATH, --actions L,R,U,D [move_left,move_right,move_up,move_down], --extra A,B,
// --input action|event [action], --cell PX [32], --stuck-seconds S [3], --stuck-radius PX [16],
// --hitch-ms MS [50].
//
// The game exposes a node in group "playtest_probe" with Observe() (or observe()) returning a
// Dictionary and a GameEvent (or game_event) signal. Without one, the bot reads the position of
// the first node in group "player". Events follow godot-telemetry's event contract: core names carry
// its fields, bot-only events start with playtest_ (references/run-events.md).
// Exit code: 0 once run_end is written; 2 when the run cannot start.
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using GodotArray = Godot.Collections.Array;
using GodotDictionary = Godot.Collections.Dictionary;

public partial class PlaytestRun : SceneTree
{
    private const string Schema = "godot-agent-playtest";
    private const int LogVersion = 1;
    private const int EscapeHold = 30;                       // physics frames per direction while escaping

    private readonly PlaytestOptions _options = new();
    private readonly PlaytestErrorCatcher _catcher = new();
    private readonly List<double> _frameMs = new();
    private readonly Dictionary<string, int> _visited = new();
    private readonly Dictionary<string, int> _attempts = new();  // the game's level_start events per level id
    private PlaytestPolicy _policy;
    private FileAccess _file;
    private int _seq, _frame, _deaths, _errors, _anchorFrame, _escapeFrame;
    private int _attempt = 1;                                // until the game's first level_start, the run is attempt 1
    private int _levelFrame, _levelDeaths, _checkpointFrame;
    private ulong _startUsec, _lastUsec, _levelUsec;
    private string[] _held = Array.Empty<string>();
    private Node _probe;
    private Variant _pos;                                    // Nil when the player's position is unknown
    private Variant _anchor;                                 // where the player was when it last moved
    private Variant _escapeFrom;                             // set while trying every direction to get unstuck
    private Variant _checkpoint;                             // id of the last checkpoint since the level started
    private bool _ended;

    private int Ticks => Engine.PhysicsTicksPerSecond;

    public override void _Initialize() => Callable.From(Start).CallDeferred();   // the root joins the tree later

    private void Start()
    {
        string problem = _options.Parse(OS.GetCmdlineUserArgs());
        PackedScene packed = null;
        if (problem == "")
        {
            packed = ResourceLoader.Load(_options.Scene) as PackedScene;
            if (packed == null)
                problem = $"cannot load scene '{_options.Scene}'";
        }
        if (problem == "")
        {
            _policy = PlaytestPolicy.Create(_options);
            if (_policy == null)
                problem = $"unknown policy '{_options.Policy}' or unreadable route";
        }
        if (problem == "")
        {
            DirAccess.MakeDirRecursiveAbsolute(ProjectSettings.GlobalizePath(_options.Out).GetBaseDir());
            _file = FileAccess.Open(_options.Out, FileAccess.ModeFlags.Write);
            if (_file == null)
                problem = $"cannot write '{_options.Out}'";
        }
        if (problem != "")
        {
            GD.PrintErr($"PLAYTEST_ERROR {problem}");
            Quit(2);
            return;
        }
        GD.Seed((ulong)_options.Seed);                       // games that use GD.Randi()/GD.Randf() replay the same way
        // Path queries settle on a fixed frame only with synchronous map updates.
        NavigationServer2D.MapSetUseAsyncIterations(Root.FindWorld2D().NavigationMap, false);
        NavigationServer3D.MapSetUseAsyncIterations(Root.FindWorld3D().NavigationMap, false);
        OS.AddLogger(_catcher);
        Node scene = packed.Instantiate();
        Root.AddChild(scene);
        CurrentScene = scene;
        _startUsec = _lastUsec = _levelUsec = Time.GetTicksUsec();
        PhysicsFrame += Tick;                                 // raised before any node's _PhysicsProcess()
        ProcessFrame += MeasureFrame;
        Log("run_start", new GodotDictionary
        {
            ["schema"] = Schema, ["policy"] = _options.Policy, ["seed"] = _options.Seed, ["scene"] = _options.Scene,
            ["engine"] = Engine.GetVersionInfo()["string"], ["ticks"] = Ticks,
            ["headless"] = DisplayServer.GetName() == "headless", ["input"] = _options.Input,
            ["time_limit"] = _options.TimeLimit, ["cell"] = _options.Cell, ["probe"] = FindProbe() != null,
            ["ts"] = Time.GetDatetimeStringFromSystem(true) + "Z",
        });
    }

    private void Tick()
    {
        if (_ended)
            return;
        DrainErrors();
        GodotDictionary obs = Observe();
        _pos = obs.TryGetValue("player", out Variant player) ? player : default;
        if (_pos.VariantType != Variant.Type.Nil)
        {
            string cell = CellOf(_pos);
            _visited[cell] = _visited.GetValueOrDefault(cell) + 1;
        }
        string status = obs.TryGetValue("status", out Variant s) ? s.AsString() : "playing";
        if (_frame % 30 == 0)
            Log("playtest_sample", new GodotDictionary { ["pos"] = _pos, ["status"] = status, ["cells"] = _visited.Count });
        if (_frame > 0 && _frame % Ticks == 0)
            LogPerf();
        if (status == "won" || status == "lost")
        {
            End(status);
            return;
        }
        if (_frame >= (int)(_options.TimeLimit * Ticks))
        {
            End("time_limit");
            return;
        }
        string[] actions = _escapeFrom.VariantType != Variant.Type.Nil ? EscapeActions() : _policy.Decide(obs, _frame, this);
        if (_ended)
            return;                                          // EscapeActions() gave up: softlock
        if (_policy.Problem.Count > 0)
        {
            string kind = _policy.Problem["kind"].AsString();
            Log("playtest_" + kind, _policy.Problem);
            End(kind);
            return;
        }
        if (_policy.Finished(_frame))
        {
            End("route_end");
            return;
        }
        Hold(actions);
        WatchStuck();
        _frame++;
    }

    private GodotDictionary Observe()
    {
        Node probe = FindProbe();
        if (probe != null)
            return probe.Call(probe.HasMethod("observe") ? "observe" : "Observe").AsGodotDictionary();
        return GetFirstNodeInGroup("player") switch
        {
            Node2D body => new GodotDictionary { ["player"] = body.GlobalPosition },
            Node3D body => new GodotDictionary { ["player"] = body.GlobalPosition },
            _ => new GodotDictionary(),
        };
    }

    private Node FindProbe()
    {
        if (IsInstanceValid(_probe) && _probe.IsInsideTree())
            return _probe;
        _probe = GetFirstNodeInGroup("playtest_probe");
        if (_probe != null)
        {
            string signal = _probe.HasSignal("game_event") ? "game_event" : "GameEvent";
            if (_probe.HasSignal(signal))
                _probe.Connect(signal, Callable.From<string, GodotDictionary>(OnGameEvent));
        }
        return _probe;
    }

    /// <summary>Logs a game event. For the telemetry core events it adds the contract's fields the game did
    /// not send, counted from the game's own level_start and checkpoint events.</summary>
    private void OnGameEvent(string eventName, GodotDictionary data)
    {
        GodotDictionary payload = data.Duplicate();
        if (!payload.ContainsKey("pos") && _pos.VariantType != Variant.Type.Nil)
            payload["pos"] = _pos;
        switch (eventName)
        {
            case "level_start":
                string level = data.TryGetValue("level", out Variant id) ? id.AsString() : "";
                _attempts[level] = _attempts.GetValueOrDefault(level) + 1;
                payload.Merge(new GodotDictionary { ["attempt"] = _attempts[level] });   // Merge() keeps what the game sent
                _attempt = payload["attempt"].AsInt32();
                _levelFrame = _checkpointFrame = _frame;
                _levelUsec = Time.GetTicksUsec();
                _levelDeaths = 0;
                _checkpoint = default;
                break;
            case "checkpoint":
                _checkpoint = data.TryGetValue("id", out Variant checkpoint) ? checkpoint : default;
                _checkpointFrame = _frame;
                payload.Merge(new GodotDictionary { ["level_ms"] = Ms(_frame - _levelFrame) });
                break;
            case "death":
                _deaths++;
                _levelDeaths++;
                payload.Merge(new GodotDictionary
                {
                    ["attempt"] = _attempt, ["level_ms"] = Ms(_frame - _levelFrame),
                    ["since_checkpoint_ms"] = Ms(_frame - _checkpointFrame), ["checkpoint"] = _checkpoint,
                });
                break;
            case "level_end":
                payload.Merge(new GodotDictionary
                {
                    ["attempt"] = _attempt, ["level_ms"] = Ms(_frame - _levelFrame),
                    ["real_ms"] = (long)((Time.GetTicksUsec() - _levelUsec) / 1000), ["deaths"] = _levelDeaths,
                });
                break;
        }
        Log(eventName, payload);
    }

    // --- Input ------------------------------------------------------------------------------

    private void Hold(string[] actions)
    {
        string[] sorted = actions.OrderBy(a => a, StringComparer.Ordinal).ToArray();
        if (sorted.SequenceEqual(_held))
            return;
        foreach (string action in _held.Except(sorted))
            Send(action, false);
        foreach (string action in sorted.Except(_held))
            Send(action, true);
        _held = sorted;
        Log("playtest_input", new GodotDictionary { ["actions"] = ToArray(sorted) });
    }

    private void Send(string action, bool pressed)
    {
        if (_options.Input == "event")                       // also reaches _Input() and _UnhandledInput()
            Input.ParseInputEvent(new InputEventAction { Action = action, Pressed = pressed });
        else if (pressed)
            Input.ActionPress(action);
        else
            Input.ActionRelease(action);
    }

    // --- Stuck and softlock -----------------------------------------------------------------

    private void WatchStuck()
    {
        if (_pos.VariantType == Variant.Type.Nil || _escapeFrom.VariantType != Variant.Type.Nil)
            return;
        bool moving = _held.Any(_options.Moves.Contains);
        if (_anchor.VariantType == Variant.Type.Nil || !moving || Distance(_anchor, _pos) > _options.StuckRadius)
        {
            _anchor = _pos;
            _anchorFrame = _frame;
        }
        else if (_frame - _anchorFrame >= (int)(_options.StuckSeconds * Ticks))
        {
            Log("playtest_stuck", new GodotDictionary { ["pos"] = _pos, ["actions"] = ToArray(_held), ["seconds"] = _options.StuckSeconds });
            _escapeFrom = _pos;
            _escapeFrame = _frame;
        }
    }

    /// <summary>Tries the eight directions for half a second each. Getting a whole cell away is "unstuck";
    /// none working is a softlock.</summary>
    private string[] EscapeActions()
    {
        int elapsed = _frame - _escapeFrame;
        double seconds = Mathf.Snapped((double)elapsed / Ticks, 0.01);
        if (_pos.VariantType != Variant.Type.Nil
            && Distance(_escapeFrom, _pos) > Math.Max(_options.Cell, _options.StuckRadius * 2.0))
        {
            Log("playtest_unstuck", new GodotDictionary { ["pos"] = _pos, ["seconds"] = seconds });
            _escapeFrom = default;
            _anchor = _pos;
            _anchorFrame = _frame;
            return _policy.Decide(Observe(), _frame, this);
        }
        int attempt = elapsed / EscapeHold;
        if (attempt >= 8)
        {
            Log("playtest_softlock", new GodotDictionary { ["pos"] = _pos, ["seconds"] = seconds });
            End("softlock");
            return Array.Empty<string>();
        }
        return PlaytestPolicy.DirectionActions(Vector2.Right.Rotated(Mathf.Tau * attempt / 8f), _options.Moves);
    }

    // --- Performance ------------------------------------------------------------------------

    private void MeasureFrame()
    {
        ulong now = Time.GetTicksUsec();
        double ms = (now - _lastUsec) / 1000.0;
        _lastUsec = now;
        if (_ended)
            return;
        _frameMs.Add(ms);
        if (ms >= _options.HitchMs)
            Log("hitch", new GodotDictionary { ["ms"] = Mathf.Snapped(ms, 0.01), ["pos"] = _pos });
    }

    private void LogPerf()
    {
        var values = new GodotArray();
        foreach (double ms in _frameMs)
            values.Add(Mathf.Snapped(ms, 0.001));
        _frameMs.Clear();
        Log("playtest_frames", new GodotDictionary
        {
            ["frame_ms"] = values,
            ["mem_static"] = (long)OS.GetStaticMemoryUsage(),   // bytes; 0 in release exports
            ["objects"] = (int)Performance.GetMonitor(Performance.Monitor.ObjectCount),
            ["nodes"] = (int)Performance.GetMonitor(Performance.Monitor.ObjectNodeCount),
            ["orphans"] = (int)Performance.GetMonitor(Performance.Monitor.ObjectOrphanNodeCount),
        });
    }

    // --- Log --------------------------------------------------------------------------------

    private void DrainErrors()
    {
        foreach (PlaytestError error in _catcher.Take())
        {
            _errors++;
            Log("error", new GodotDictionary
            {
                ["kind"] = error.Kind, ["message"] = error.Message, ["source"] = error.Source, ["function"] = error.Function,
            });
        }
    }

    private void Log(string eventName, GodotDictionary data)
    {
        var line = new GodotDictionary
        {
            ["v"] = LogVersion, ["event"] = eventName, ["seq"] = _seq, ["run"] = _options.Run, ["frame"] = _frame,
            ["game_ms"] = Ms(_frame), ["data"] = Plain(data),
        };
        _file.StoreLine(Json.Stringify(line, "", false));
        _file.Flush();                                       // a crash keeps every line written so far
        _seq++;
    }

    /// <summary>reason: the probe's status (won, lost) or why the bot stopped (time_limit, route_end, softlock,
    /// unreachable, no_goal). result takes godot-telemetry's run results: win, lose, or abandon.</summary>
    private void End(string reason)
    {
        if (_ended)
            return;
        string result = reason switch { "won" => "win", "lost" => "lose", _ => "abandon" };
        Hold(Array.Empty<string>());
        DrainErrors();
        LogPerf();
        Log("run_end", new GodotDictionary
        {
            ["result"] = result, ["run_ms"] = Ms(_frame), ["reason"] = reason, ["frames"] = _frame, ["pos"] = _pos,
            ["cells"] = _visited.Count, ["deaths"] = _deaths, ["errors"] = _errors,
            ["wall_ms"] = (long)((Time.GetTicksUsec() - _startUsec) / 1000),
        });
        _ended = true;
        _file.Close();
        OS.RemoveLogger(_catcher);
        GD.Print($"PLAYTEST_END result={result} reason={reason} frames={_frame} log={ProjectSettings.GlobalizePath(_options.Out)}");
        Quit(0);
    }

    /// <summary>Game milliseconds in this many physics frames.</summary>
    private long Ms(int frames) => (long)(frames * 1000.0 / Ticks);

    private string CellOf(Variant pos) =>
        string.Join(",", Components(pos).Select(v => ((int)Math.Floor(v / _options.Cell)).ToString()));

    private static double Distance(Variant a, Variant b) =>
        Math.Sqrt(Components(a).Zip(Components(b), (x, y) => (x - y) * (x - y)).Sum());

    private static double[] Components(Variant pos) => pos.VariantType switch
    {
        Variant.Type.Vector2 => new double[] { pos.AsVector2().X, pos.AsVector2().Y },
        Variant.Type.Vector2I => new double[] { pos.AsVector2I().X, pos.AsVector2I().Y },
        Variant.Type.Vector3 => new double[] { pos.AsVector3().X, pos.AsVector3().Y, pos.AsVector3().Z },
        Variant.Type.Vector3I => new double[] { pos.AsVector3I().X, pos.AsVector3I().Y, pos.AsVector3I().Z },
        _ => Array.Empty<double>(),
    };

    private static GodotArray ToArray(IEnumerable<string> items)
    {
        var array = new GodotArray();
        foreach (string item in items)
            array.Add(item);
        return array;
    }

    /// <summary>Turns engine types into JSON-friendly values: vectors become [x, y] lists rounded to 0.01.</summary>
    private static Variant Plain(Variant value)
    {
        switch (value.VariantType)
        {
            case Variant.Type.Vector2:
            case Variant.Type.Vector2I:
            case Variant.Type.Vector3:
            case Variant.Type.Vector3I:
                var vector = new GodotArray();
                foreach (double component in Components(value))
                    vector.Add(Mathf.Snapped(component, 0.01));
                return vector;
            case Variant.Type.Float:
                return Mathf.Snapped(value.AsDouble(), 0.001);
            case Variant.Type.StringName:
            case Variant.Type.NodePath:
                return value.AsString();
            case Variant.Type.Dictionary:
                var dictionary = new GodotDictionary();
                foreach (var (key, item) in value.AsGodotDictionary())
                    dictionary[key.AsString()] = Plain(item);
                return dictionary;
            case Variant.Type.Array:
                var array = new GodotArray();
                foreach (Variant item in value.AsGodotArray())
                    array.Add(Plain(item));
                return array;
            case Variant.Type.PackedStringArray:
                return ToArray(value.AsStringArray());
            case Variant.Type.Object:
                GodotObject instance = value.AsGodotObject();
                return instance == null ? default : instance.ToString();
            default:
                return value;
        }
    }
}
