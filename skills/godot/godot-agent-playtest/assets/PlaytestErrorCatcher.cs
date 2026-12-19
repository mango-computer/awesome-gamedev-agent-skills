// PlaytestErrorCatcher.cs (Godot 4.8 .NET): collects engine and script errors for PlaytestRun.cs,
// which logs each one as an "error" run event. Copy it next to PlaytestRun.cs.
using System.Collections.Generic;
using Godot;

public record PlaytestError(string Message, string File, int Line, string Kind);

public partial class PlaytestErrorCatcher : Logger
{
    private static readonly string[] Kinds = { "error", "warning", "script", "shader" };
    private readonly object _lock = new();
    private readonly List<PlaytestError> _errors = new();

    // Godot may call this from other threads, so it only stores plain C# values.
    public override void _LogError(string function, string file, int line, string code, string rationale,
        bool editorNotify, int errorType, Godot.Collections.Array<ScriptBacktrace> scriptBacktraces)
    {
        if (errorType == (int)ErrorType.Warning)
            return;
        var error = new PlaytestError(rationale != "" ? rationale : code, file, line, Kinds[errorType]);
        lock (_lock)
            _errors.Add(error);
    }

    public List<PlaytestError> Take()
    {
        lock (_lock)
        {
            var taken = new List<PlaytestError>(_errors);
            _errors.Clear();
            return taken;
        }
    }
}
