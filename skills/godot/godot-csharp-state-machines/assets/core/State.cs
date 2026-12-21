// godot-csharp-state-machines core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Fsm;

/// <summary>
/// One state of a <see cref="StateMachine{TContext}"/>. Override only the hooks the state needs.
/// A state reaches the world only through <see cref="Ctx"/> (an interface the actor implements),
/// never keeps references to other states or to nodes, and changes state by returning a
/// <see cref="Next"/> from Tick() or Handle(). The machine calls the hooks; a state never calls
/// its own Enter() or Exit().
/// </summary>
public abstract class State<TContext> where TContext : class
{
    private string _id;
    private StateMachine<TContext> _machine;

    internal readonly List<State<TContext>> Children = new();
    internal readonly List<(Func<TContext, bool> Allow, string Reason)> Guards = new();
    internal State<TContext> InitialChild;
    internal int Depth;
    internal int ExitStamp;
    internal bool Suspended;

    /// <summary>
    /// Stable id for signals, logs, telemetry and saves: DashState becomes "dash". Override it to
    /// keep the old id when the class is renamed.
    /// </summary>
    public virtual string Id => _id ??= Naming.StateId(GetType());

    /// <summary>The composite state this one sits in, or null at the top level.</summary>
    public State<TContext> Parent { get; private set; }

    /// <summary>Ids from the top level down to this state: "fight/charge".</summary>
    public string Path { get; private set; }

    /// <summary>Seconds of Tick() since this state was entered. Frozen while suspended by a push.</summary>
    public double TimeInState { get; internal set; }

    /// <summary>The actor, seen through the interface it implements. A fake in unit tests.</summary>
    protected TContext Ctx { get; private set; }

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

    protected static Next Stay => Next.Stay;

    protected static Next Pass => Next.Pass;

    protected static Next To<T>() where T : State<TContext> => new(NextKind.To, typeof(T));

    protected static Next Restart() => new(NextKind.Restart, null);

    protected static Next Push<T>() where T : State<TContext> => new(NextKind.Push, typeof(T));

    protected static Next Pop() => new(NextKind.Pop, null);

    internal void Bind(StateMachine<TContext> machine, TContext context, State<TContext> parent)
    {
        if (_machine != null)
            throw new InvalidOperationException(
                $"{GetType().Name} already belongs to machine '{_machine.Name}': a builder factory must return a new state each time");
        _machine = machine;
        Ctx = context;
        Parent = parent;
        Depth = parent == null ? 0 : parent.Depth + 1;
        Path = parent == null ? Id : parent.Path + "/" + Id;
    }

    public override string ToString() => Path ?? Id;
}

internal static class Naming
{
    /// <summary>DashState -> "dash", ChargeWindupState -> "charge_windup".</summary>
    public static string StateId(Type type)
    {
        string name = type.Name;
        int tick = name.IndexOf('`');
        if (tick >= 0)
            name = name[..tick];
        if (name.Length > 5 && name.EndsWith("State", StringComparison.Ordinal))
            name = name[..^5];
        return Snake(name);
    }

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
