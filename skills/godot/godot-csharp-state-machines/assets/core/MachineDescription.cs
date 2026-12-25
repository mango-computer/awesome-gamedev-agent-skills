// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System.Collections.Generic;
using System.Text;

namespace Fsm;

/// <summary>One entry as the machine evaluates it. Sources is null for FromAny().</summary>
public sealed record EntryInfo(string Target, IReadOnlyList<string> Sources, string Event, int Priority, bool Push,
    string Cause, long Order)
{
    public override string ToString() =>
        $"{Priority,4} {Target} <- {(Sources == null ? "any" : string.Join(", ", Sources))}"
        + (Event != null ? $" on {Event}" : "") + (Push ? " push" : "") + (Cause != null ? $" [{Cause}]" : "");
}

/// <summary>A declared exit: `From` lists `To` in its Exits().</summary>
public sealed record ExitInfo(string From, string To);

/// <summary>
/// Two entries with the same priority whose sources overlap (one is the other or inside it, or one
/// is FromAny) and that lead to different states: which one wins depends on the order the states
/// were added, so unlocking abilities in another order changes the game. Give them different
/// priorities.
/// </summary>
public sealed record EntryTie(EntryInfo First, EntryInfo Second);

/// <summary>
/// The composition as data, from StateMachine.Describe(): the states, every entry in the order the
/// machine evaluates them, the declared exits and the guards, plus what a composition test checks:
/// ambiguous ties, states nothing can reach from the initial state, and guards set for ids the
/// machine does not have (a typo, or an ability not injected yet). ToString() is a readable table
/// for logs and approval tests.
/// </summary>
public sealed class MachineDescription
{
    internal MachineDescription(IReadOnlyList<string> states, IReadOnlyList<EntryInfo> tickEntries,
        IReadOnlyList<EntryInfo> eventEntries, IReadOnlyList<ExitInfo> exits,
        IReadOnlyDictionary<string, IReadOnlyList<string>> guards, IReadOnlyList<EntryTie> ties,
        IReadOnlyList<string> unreachable, IReadOnlyList<string> unknownGuardIds)
    {
        States = states;
        TickEntries = tickEntries;
        EventEntries = eventEntries;
        Exits = exits;
        Guards = guards;
        Ties = ties;
        Unreachable = unreachable;
        UnknownGuardIds = unknownGuardIds;
    }

    /// <summary>State paths in composition order.</summary>
    public IReadOnlyList<string> States { get; }

    /// <summary>When() entries in evaluation order (priority, then the order they were added).</summary>
    public IReadOnlyList<EntryInfo> TickEntries { get; }

    /// <summary>On&lt;T&gt;() entries in evaluation order.</summary>
    public IReadOnlyList<EntryInfo> EventEntries { get; }

    public IReadOnlyList<ExitInfo> Exits { get; }

    /// <summary>Guard reasons per state id: the state's own first, then the composer's.</summary>
    public IReadOnlyDictionary<string, IReadOnlyList<string>> Guards { get; }

    public IReadOnlyList<EntryTie> Ties { get; }

    /// <summary>Ids no entry, exit or initial chain leads to from the machine's initial state.</summary>
    public IReadOnlyList<string> Unreachable { get; }

    /// <summary>Ids that have a composer guard but no state in the machine.</summary>
    public IReadOnlyList<string> UnknownGuardIds { get; }

    public override string ToString()
    {
        var text = new StringBuilder();
        text.Append("states: ").AppendJoin(", ", States).Append('\n');
        text.Append("entries:\n");
        foreach (EntryInfo entry in TickEntries)
            text.Append("  ").Append(entry).Append('\n');
        foreach (EntryInfo entry in EventEntries)
            text.Append("  ").Append(entry).Append('\n');
        text.Append("exits:\n");
        foreach (ExitInfo exit in Exits)
            text.Append("  ").Append(exit.From).Append(" -> ").Append(exit.To).Append('\n');
        foreach (var (id, reasons) in Guards)
            text.Append("guards ").Append(id).Append(": ").AppendJoin(", ", reasons).Append('\n');
        foreach (EntryTie tie in Ties)
            text.Append("tie: ").Append(tie.First).Append(" | ").Append(tie.Second).Append('\n');
        if (Unreachable.Count > 0)
            text.Append("unreachable: ").AppendJoin(", ", Unreachable).Append('\n');
        if (UnknownGuardIds.Count > 0)
            text.Append("guards for unknown ids: ").AppendJoin(", ", UnknownGuardIds).Append('\n');
        return text.ToString();
    }
}
