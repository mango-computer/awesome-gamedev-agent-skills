// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;
using System.Globalization;

namespace Fsm;

/// <summary>
/// A state with fields a save must keep (a queued press, the seconds it has not seen the player).
/// Snapshot() calls Save(); Start(snapshot) calls Load() instead of Enter(), so a restored state
/// spends nothing twice. A state whose fields are only reset in Enter() needs none of this.
/// </summary>
public interface IPersistentState
{
    void Save(StateData data);

    void Load(StateData data);
}

/// <summary>
/// The fields of one state in a snapshot, as text in the invariant culture: they survive JSON and
/// a player whose locale writes 0,5.
/// </summary>
public sealed class StateData
{
    private readonly Dictionary<string, string> _values;

    public StateData() : this(new Dictionary<string, string>())
    {
    }

    public StateData(IReadOnlyDictionary<string, string> values) : this(new Dictionary<string, string>(values))
    {
    }

    private StateData(Dictionary<string, string> values) => _values = values;

    public IReadOnlyDictionary<string, string> Values => _values;

    public void Set(string key, double value) => _values[key] = value.ToString("R", CultureInfo.InvariantCulture);

    public void Set(string key, bool value) => _values[key] = value ? "true" : "false";

    public void Set(string key, string value) => _values[key] = value ?? "";

    public double Number(string key, double fallback = 0.0) =>
        _values.TryGetValue(key, out string text) && double.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out double value)
            ? value : fallback;

    public bool Flag(string key, bool fallback = false) => _values.TryGetValue(key, out string text) ? text == "true" : fallback;

    public string Text(string key, string fallback = null) => _values.TryGetValue(key, out string text) ? text : fallback;
}
