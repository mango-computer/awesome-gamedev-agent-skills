using System.Collections.Generic;
using Godot;

// Receives engine and script errors (OS.AddLogger, Godot 4.5+). The engine may call it from any
// thread, so it only queues; Telemetry drains the queue on the main thread. Never print or
// push an error from here: the logger would receive its own output.
public partial class TelemetryErrorLogger : Logger
{
    public readonly record struct Entry(string Kind, string Message, string Source, string Function);

    private readonly object _lock = new();
    private readonly List<Entry> _queue = new();

    public override void _LogError(string function, string file, int line, string code, string rationale,
        bool editorNotify, int errorType, Godot.Collections.Array<ScriptBacktrace> scriptBacktraces)
    {
        string kind = (ErrorType)errorType switch
        {
            ErrorType.Error => "error",
            ErrorType.Script => "script",
            ErrorType.Shader => "shader",
            _ => null,                  // warnings are too noisy for telemetry
        };
        if (kind == null)
            return;
        string source = $"{file}:{line}";
        // The innermost project frame, when there is one. Release exports have empty backtraces
        // unless always_track_call_stacks is on. Only res:// paths: a C# frame carries the absolute
        // source path of the machine that built the game, including its account name.
        foreach (ScriptBacktrace trace in scriptBacktraces)
        {
            if (trace.GetFrameCount() > 0 && trace.GetFrameFile(0).StartsWith("res://", System.StringComparison.Ordinal))
            {
                source = $"{trace.GetFrameFile(0)}:{trace.GetFrameLine(0)}";
                break;
            }
        }
        string message = string.IsNullOrEmpty(rationale) ? code : $"{rationale} {code}";
        lock (_lock)
        {
            if (_queue.Count < 1000)
                _queue.Add(new Entry(kind, message, source, function));
        }
    }

    public List<Entry> Take()
    {
        lock (_lock)
        {
            var taken = new List<Entry>(_queue);
            _queue.Clear();
            return taken;
        }
    }
}
