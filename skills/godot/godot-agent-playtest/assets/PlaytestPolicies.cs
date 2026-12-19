// PlaytestPolicies.cs (Godot 4.8 .NET): the options and decision makers that PlaytestRun.cs drives.
// C# twin of playtest_policies.gd. Every physics tick a policy gets the game's observation and
// returns the actions to hold until the next tick. Add a policy by deriving from PlaytestPolicy
// and adding its name to PlaytestPolicy.Create().
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Godot;
using GodotDictionary = Godot.Collections.Dictionary;

/// <summary>The command-line options after "--", with the same names and defaults as playtest_run.gd.</summary>
public sealed class PlaytestOptions
{
    public string Scene { get; set; } = "";
    public string Policy { get; set; } = "random";
    public int Seed { get; set; } = 1;
    public double TimeLimit { get; set; } = 60.0;
    public string Out { get; set; } = "";
    public string Run { get; set; } = "";
    public string Route { get; set; } = "";
    public string Actions { get; set; } = "move_left,move_right,move_up,move_down";
    public string Extra { get; set; } = "";
    public string Input { get; set; } = "action";
    public double Cell { get; set; } = 32.0;
    public double StuckSeconds { get; set; } = 3.0;
    public double StuckRadius { get; set; } = 16.0;
    public double HitchMs { get; set; } = 50.0;

    public string[] Moves => Actions.Split(',');

    /// <summary>Reads "--name value" pairs. Returns why they are wrong, or "" when they are fine.</summary>
    public string Parse(string[] args)
    {
        for (int i = 0; i < args.Length; i += 2)
        {
            string key = args[i].StartsWith("--", StringComparison.Ordinal) ? args[i][2..].Replace('-', '_') : "";
            if (i + 1 >= args.Length)
                return $"unknown or incomplete option '{args[i]}'";
            string value = args[i + 1];
            bool isNumber = double.TryParse(value, NumberStyles.Float, CultureInfo.InvariantCulture, out double number);
            switch (key)
            {
                case "scene": Scene = value; break;
                case "policy": Policy = value; break;
                case "out": Out = value; break;
                case "run": Run = value; break;
                case "route": Route = value; break;
                case "actions": Actions = value; break;
                case "extra": Extra = value; break;
                case "input": Input = value; break;
                case "seed":
                    if (!int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int seed))
                        return "--seed needs a whole number";
                    Seed = seed;
                    break;
                case "time_limit" or "cell" or "stuck_seconds" or "stuck_radius" or "hitch_ms":
                    if (!isNumber)
                        return $"--{key} needs a number";
                    if (key == "time_limit") TimeLimit = number;
                    else if (key == "cell") Cell = number;
                    else if (key == "stuck_seconds") StuckSeconds = number;
                    else if (key == "stuck_radius") StuckRadius = number;
                    else HitchMs = number;
                    break;
                default:
                    return $"unknown or incomplete option '{args[i]}'";
            }
        }
        if (Scene == "")
            Scene = ProjectSettings.GetSetting("application/run/main_scene", "").AsString();
        if (Run == "")
            Run = $"{Policy}-{Seed}";
        if (Out == "")
            Out = $"user://playtest/{Run}.jsonl";
        if (Input != "action" && Input != "event")
            return "--input must be action or event";
        return Scene == "" ? "no --scene and no main scene in project.godot" : "";
    }
}

public abstract class PlaytestPolicy
{
    public PlaytestOptions Options { get; private set; }
    public string[] Moves { get; private set; }             // left, right, up, down
    public RandomNumberGenerator Rng { get; } = new();
    /// <summary>Set it to { "kind": "unreachable", ... } and the run logs it and ends with that result.</summary>
    public GodotDictionary Problem { get; } = new();

    public static PlaytestPolicy Create(PlaytestOptions options)
    {
        PlaytestPolicy policy = options.Policy switch
        {
            "route" => new RoutePolicy(),
            "random" => new RandomExplorerPolicy(),
            "seek" => new GoalSeekerPolicy(),
            _ => null,
        };
        if (policy == null)
            return null;
        policy.Options = options;
        policy.Moves = options.Moves;
        policy.Rng.Seed = (ulong)options.Seed;
        return policy.Moves.Length == 4 && policy.Setup() ? policy : null;
    }

    public virtual bool Setup() => true;

    public abstract string[] Decide(GodotDictionary obs, int frame, SceneTree tree);

    public virtual bool Finished(int frame) => false;

    /// <summary>The actions that push toward the direction: up to two of left, right, up, down (y grows down).</summary>
    public static string[] DirectionActions(Vector2 direction, string[] moves)
    {
        var held = new List<string>();
        if (direction.Length() < 0.001f)
            return held.ToArray();
        Vector2 d = direction.Normalized();
        if (d.X < -0.38f)                                   // sin(22.5 degrees): eight even sectors
            held.Add(moves[0]);
        else if (d.X > 0.38f)
            held.Add(moves[1]);
        if (d.Y < -0.38f)
            held.Add(moves[2]);
        else if (d.Y > 0.38f)
            held.Add(moves[3]);
        return held.ToArray();
    }
}

/// <summary>Replays the "playtest_input" lines of a JSONL file: a hand-written route or the log of an earlier
/// run. A step holds its actions from its frame until the next step.</summary>
public sealed class RoutePolicy : PlaytestPolicy
{
    private readonly List<(int Frame, string[] Actions)> _steps = new();

    public override bool Setup()
    {
        string text = FileAccess.GetFileAsString(Options.Route);
        foreach (string line in text.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            Variant entry = Json.ParseString(line);
            if (entry.VariantType != Variant.Type.Dictionary)
                continue;
            GodotDictionary step = entry.AsGodotDictionary();
            if (!step.TryGetValue("event", out Variant name) || name.AsString() != "playtest_input")
                continue;
            string[] actions = step["data"].AsGodotDictionary()["actions"].AsGodotArray().Select(a => a.AsString()).ToArray();
            _steps.Add(((int)step["frame"].AsDouble(), actions));
        }
        _steps.Sort((a, b) => a.Frame.CompareTo(b.Frame));
        return _steps.Count > 0;
    }

    public override string[] Decide(GodotDictionary obs, int frame, SceneTree tree)
    {
        string[] held = Array.Empty<string>();
        foreach (var step in _steps)
        {
            if (step.Frame > frame)
                break;
            held = step.Actions;
        }
        return held;
    }

    /// <summary>A route that ends by releasing everything stops one second later; otherwise at the time limit.</summary>
    public override bool Finished(int frame) =>
        _steps[^1].Actions.Length == 0 && frame > _steps[^1].Frame + Engine.PhysicsTicksPerSecond;
}

/// <summary>Holds a random heading for 10 to 40 ticks, or until it has not moved for 10 ticks, preferring
/// cells it has seen least (count-based novelty). Sometimes adds one of the --extra actions.</summary>
public sealed class RandomExplorerPolicy : PlaytestPolicy
{
    private string[] _current = Array.Empty<string>();
    private int _until, _blocked;
    private Vector2? _last;
    private readonly Dictionary<Vector2, int> _visits = new();

    public override string[] Decide(GodotDictionary obs, int frame, SceneTree tree)
    {
        bool hasPos = obs.TryGetValue("player", out Variant player) && player.VariantType == Variant.Type.Vector2;
        Vector2 pos = hasPos ? player.AsVector2() : Vector2.Zero;
        float cell = (float)Options.Cell;
        if (hasPos)
        {
            Vector2 here = (pos / cell).Floor();
            _visits[here] = _visits.GetValueOrDefault(here) + 1;
            _blocked = _last.HasValue && pos.DistanceTo(_last.Value) < 0.5f ? _blocked + 1 : 0;
            _last = pos;
        }
        if (frame < _until && _blocked < 10)
            return _current;
        _blocked = 0;
        _until = frame + Rng.RandiRange(10, 40);
        var weights = new float[8];
        for (int i = 0; i < 8; i++)
        {
            int seen = 0;
            if (hasPos)
                seen = _visits.GetValueOrDefault(((pos + Vector2.Right.Rotated(Mathf.Tau * i / 8f) * cell) / cell).Floor());
            weights[i] = 1f / (1f + seen);
        }
        Vector2 heading = Vector2.Right.Rotated(Mathf.Tau * Rng.RandWeighted(weights) / 8f);
        var actions = DirectionActions(heading, Moves).ToList();
        string[] extra = Options.Extra.Split(',', StringSplitOptions.RemoveEmptyEntries);
        if (extra.Length > 0 && Rng.Randf() < 0.25f)
            actions.Add(extra[Rng.Randi() % extra.Length]);
        _current = actions.ToArray();
        return _current;
    }
}

/// <summary>Follows a NavigationServer2D path from Observe()'s "player" to its "goal". Ten failed path
/// queries in a row (one second) mean the goal is unreachable.</summary>
public sealed class GoalSeekerPolicy : PlaytestPolicy
{
    private List<Vector2> _path = new();
    private int _misses;

    public override string[] Decide(GodotDictionary obs, int frame, SceneTree tree)
    {
        if (!obs.TryGetValue("player", out Variant player) || player.VariantType != Variant.Type.Vector2
            || !obs.TryGetValue("goal", out Variant target) || target.VariantType != Variant.Type.Vector2)
        {
            Problem["kind"] = "no_goal";
            Problem["message"] = "seek needs observe() to return 2D 'player' and 'goal'";
            return Array.Empty<string>();
        }
        Vector2 pos = player.AsVector2(), goal = target.AsVector2();
        if (frame % 6 == 0)
        {
            Rid map = tree.Root.FindWorld2D().NavigationMap;
            _path = NavigationServer2D.MapGetPath(map, pos, goal, true).ToList();
            if (_path.Count == 0 || _path[^1].DistanceTo(goal) > Options.Cell * 0.5)
            {
                _misses++;
                if (_misses >= 10)
                {
                    Problem["kind"] = "unreachable";
                    Problem["from"] = pos;
                    Problem["to"] = goal;
                    Problem["path_end"] = _path.Count == 0 ? default : _path[^1];
                }
                return Array.Empty<string>();
            }
            _misses = 0;
        }
        while (_path.Count > 1 && _path[0].DistanceTo(pos) < 4f)
            _path.RemoveAt(0);
        return _path.Count == 0 ? Array.Empty<string>() : DirectionActions(_path[0] - pos, Moves);
    }
}
