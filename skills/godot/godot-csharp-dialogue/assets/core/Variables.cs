// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Dialogue;

/// <summary>What an expression can read.</summary>
public interface IVariables
{
    bool TryGet(string name, out object value);
}

/// <summary>
/// The story variables: the only ones the dialogue writes. Only declared ones exist
/// (with their initial value and, through it, their type). They are not static: whoever owns
/// them (the game) creates and saves them, and injects them into the flow; several conversations can share them.
/// </summary>
public sealed class VariableStore : IVariables
{
    private readonly Dictionary<string, object> _values = new(StringComparer.Ordinal);

    public VariableStore(IDictionary<string, object> declared = null)
    {
        foreach (var (name, value) in declared ?? new Dictionary<string, object>())
            _values[name] = Expr.Normalize(value);
    }

    /// <summary>A name, its new value. Only if it changed.</summary>
    public event Action<string, object> Changed;

    public IEnumerable<string> Names => _values.Keys;

    public object this[string name] => _values.TryGetValue(name, out object value) ? value
        : throw new DialogueRuntimeException($"'{name}' is not a declared story variable");

    public bool Has(string name) => _values.ContainsKey(name);

    public bool TryGet(string name, out object value) => _values.TryGetValue(name, out value);

    public void Set(string name, object value)
    {
        if (!_values.TryGetValue(name, out object old))
            throw new DialogueRuntimeException($"'{name}' is not a declared story variable");
        value = Expr.Normalize(value);
        if (value == null || old.GetType() != value.GetType())
            throw new DialogueRuntimeException($"'{name}' holds {old.GetType().Name}, not {value?.GetType().Name ?? "null"}");
        if (Equals(old, value))
            return;
        _values[name] = value;
        Changed?.Invoke(name, value);
    }

    /// <summary>A `set` block: first all the values are computed (reading `vars`), then they are stored.</summary>
    public void Apply(IReadOnlyDictionary<string, string> assignments, IVariables vars)
    {
        if (assignments == null || assignments.Count == 0)
            return;
        var values = new List<(string Name, object Value)>(assignments.Count);
        foreach (var (name, expression) in assignments)
            values.Add((name, Expr.Eval(expression, vars)));
        foreach (var (name, value) in values)
            Set(name, value);
    }

    public Dictionary<string, object> ToDictionary() => new(_values, StringComparer.Ordinal);
}

/// <summary>Read-only variables from a fixed dictionary.</summary>
public sealed class DictionaryVariables : IVariables
{
    private readonly IReadOnlyDictionary<string, object> _values;

    public DictionaryVariables(IReadOnlyDictionary<string, object> values) => _values = values;

    public bool TryGet(string name, out object value)
    {
        bool found = _values.TryGetValue(name, out value);
        value = Expr.Normalize(value);
        return found;
    }
}

/// <summary>Game variables, read on every query (null: does not exist).</summary>
public sealed class FuncVariables : IVariables
{
    private readonly Func<string, object> _read;

    public FuncVariables(Func<string, object> read) => _read = read;

    public bool TryGet(string name, out object value)
    {
        value = Expr.Normalize(_read(name));
        return value != null;
    }
}

/// <summary>The story first, then each game provider in order.</summary>
public sealed class LayeredVariables : IVariables
{
    private readonly IVariables[] _layers;

    public LayeredVariables(params IVariables[] layers) => _layers = layers;

    public bool TryGet(string name, out object value)
    {
        foreach (IVariables layer in _layers)
            if (layer != null && layer.TryGet(name, out value))
                return true;
        value = null;
        return false;
    }
}
