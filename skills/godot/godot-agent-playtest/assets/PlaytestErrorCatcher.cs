// PlaytestErrorCatcher.cs (Godot 4.8 .NET): collects engine and script errors for PlaytestRun.cs,
// which logs each one as an "error" run event with godot-telemetry's fields: kind, message (200
// characters at most) and source. Copy it next to PlaytestRun.cs.
using System;
using System.Collections.Generic;
using Godot;

public record PlaytestError(string Kind, string Message, string Source, string Function);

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
        string source = $"{file}:{line}";
        foreach (ScriptBacktrace trace in scriptBacktraces)  // the innermost project frame, when there is one
        {
            if (trace.GetFrameCount() > 0 && trace.GetFrameFile(0).StartsWith("res://", StringComparison.Ordinal))
            {
                source = $"{trace.GetFrameFile(0)}:{trace.GetFrameLine(0)}";
                break;
            }
        }
        string message = rationale != "" ? rationale : code;
        var error = new PlaytestError(Kinds[errorType], message.Length > 200 ? message[..200] : message, source, function);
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
