// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Fsm;

/// <summary>Add(), Remove(), Start() or a rule found configuration errors. Errors lists every one of them.</summary>
public sealed class FsmConfigException : Exception
{
    public FsmConfigException(string machine, IReadOnlyList<string> errors)
        : base($"state machine '{machine}' has {errors.Count} configuration error(s):\n - " + string.Join("\n - ", errors))
    {
        Errors = errors;
    }

    public IReadOnlyList<string> Errors { get; }
}
