// godot-csharp-state-machines core v2. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Fsm;

/// <summary>
/// One state of a <see cref="StateMachine{TContext}"/>, injected into it under an id. Override only
/// the hooks the state needs. A state reaches the world only through <see cref="Ctx"/> (the
/// model), declares in <see cref="Entries"/> how it is entered, and names other states only by
/// id. The machine calls the hooks; a state never calls its own Enter() or Exit().
/// </summary>
public abstract class State<TContext> where TContext : class
{
    private StateMachine<TContext> _machine;

    internal readonly List<State<TContext>> Children = new();
    internal readonly List<EntryRule<TContext>> Rules = new();
    internal readonly List<(Func<TContext, bool> Allow, string Reason)> Guards = new();
    internal readonly List<string> ExitIds = new();
    internal State<TContext> InitialChild;
    internal int Depth;
    internal int ExitStamp;
    internal bool Suspended;

    /// <summary>The id it was added under: signals, logs, telemetry and saves use it.</summary>
    public string Id { get; private set; }

    /// <summary>The composite state this one sits in, or null at the top level.</summary>
    public State<TContext> Parent { get; private set; }

    /// <summary>Ids from the top level down to this state: "fight/charge".</summary>
    public string Path { get; private set; }

    /// <summary>Seconds of Tick() since this state was entered. Frozen while suspended by a push.</summary>
    public double TimeInState { get; internal set; }

    // Far below a step, far above the error of summing steps.
    private const double TimeTolerance = 1e-9;

    /// <summary>The model the machine runs on. A plain C# object, so tests use the real one.</summary>
    protected TContext Ctx { get; private set; }

    /// <summary>
    /// How this state is entered: from which states, on what condition or event, with what
    /// guards. Read once when the state is added, so no other state has to know this one.
    /// </summary>
    protected virtual void Entries(StateEntries<TContext> enter) { }

    /// <summary>The state became active. Reset per-visit data here.</summary>
    public virtual void Enter(in TransitionRecord t) { }

    /// <summary>The state is being left (t.To is where to). Undo everything Enter() set up.</summary>
    public virtual void Exit(in TransitionRecord t) { }

    /// <summary>Another state was pushed on top of this one. Exit() is not called.</summary>
    public virtual void Suspend() { }

    /// <summary>The state on top was popped and this one runs again. Enter() is not called.</summary>
    public virtual void Resume() { }

    /// <summary>One step while active. Parents tick before their children.</summary>
    public virtual Next Tick(double dt) => Next.Stay;

    /// <summary>
    /// The event that caused the transition being applied, readable from Enter() and Exit():
    /// for example the damage of the Hurt event that entered HurtState.
    /// </summary>
    protected bool TryGetEvent<TEvent>(out TEvent e) where TEvent : struct => _machine.TryGetEvent(out e);

    /// <summary>
    /// True once the state has been active for `seconds`. Prefer it to `TimeInState >= seconds`:
    /// summed steps round down (six steps of 1/60 add up to 0.09999999999999999), so that compare
    /// ends a timer one step late.
    /// </summary>
    protected bool Lasted(double seconds) => TimeInState >= seconds - TimeTolerance;

    protected static Next Stay => Next.Stay;

    protected static Next Pass => Next.Pass;

    /// <summary>Finished: back to the parent's initial state (the machine's initial one at the top level).</summary>
    protected static Next Done => new(NextKind.Done, null);

    /// <summary>Leave for the state `id`, which Entries() lists in Exits() (or whose entry declares it).</summary>
    protected static Next To(string id, string because = null) => new(NextKind.To, id, because);

    protected static Next Restart(string because = null) => new(NextKind.Restart, null, because);

    protected static Next Push(string id, string because = null) => new(NextKind.Push, id, because);

    protected static Next Pop(string because = null) => new(NextKind.Pop, null, because);

    internal void DeclareEntries(StateEntries<TContext> enter) => Entries(enter);

    internal void Bind(StateMachine<TContext> machine, TContext context, string id, State<TContext> parent)
    {
        if (_machine != null)
            throw new InvalidOperationException(
                $"this {GetType().Name} already belongs to machine '{_machine.Name}' as \"{Id}\": inject a new instance");
        _machine = machine;
        Ctx = context;
        Id = id;
        Parent = parent;
        Depth = parent == null ? 0 : parent.Depth + 1;
        Path = parent == null ? id : parent.Path + "/" + id;
    }

    /// <summary>Remove(): the instance is free to be added again (its Entries() are read again).</summary>
    internal void Unbind()
    {
        _machine = null;
        Ctx = null;
        Parent = null;
        Path = null;
        Children.Clear();
        Rules.Clear();
        Guards.Clear();
        ExitIds.Clear();
        InitialChild = null;
        Suspended = false;
        TimeInState = 0.0;
    }

    public override string ToString() => Path ?? GetType().Name;
}

internal static class Naming
{
    /// <summary>HitWall -> "hit_wall".</summary>
    public static string Snake(string name)
    {
        var text = new System.Text.StringBuilder(name.Length + 4);
        for (int i = 0; i < name.Length; i++)
        {
            char c = name[i];
            if (char.IsUpper(c))
            {
                bool wordStart = i > 0 && (char.IsLower(name[i - 1]) || char.IsDigit(name[i - 1])
                    || (i + 1 < name.Length && char.IsLower(name[i + 1]) && char.IsUpper(name[i - 1])));
                if (wordStart)
                    text.Append('_');
                text.Append(char.ToLowerInvariant(c));
            }
            else if (c != '`')
            {
                text.Append(c);
            }
        }
        return text.ToString();
    }
}

/// <summary>The id of an event type, computed once per type: Hurt -> "hurt".</summary>
internal static class EventId<TEvent>
{
    public static readonly string Value = Naming.Snake(StripArity(typeof(TEvent).Name));

    private static string StripArity(string name)
    {
        int tick = name.IndexOf('`');
        return tick < 0 ? name : name[..tick];
    }
}
