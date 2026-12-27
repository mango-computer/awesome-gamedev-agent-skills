// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using Fsm;

namespace Dialogue;

/// <summary>
/// Read-only values of the game's state machines and objects, for the `$` names in text, expressions
/// and conditions. Each source has a name (`$robot.…`); the one with an empty name is the default
/// (`$Battery`). On a machine, in this order:
/// - `state`, `path`, `time`: the leaf state, the active path and the seconds in that state;
/// - `&lt;id&gt;`: true while that state is active; `&lt;id&gt;.Property`: that state's getter;
/// - `Property`: the getter of the context given when the machine was registered.
/// On an object, `Property` is its getter. Each further dot reads into the value. Values are read by
/// reflection (public properties and fields, cached per type); a getter that throws, or a null halfway,
/// is a DialogueRuntimeException (the conversation ends with `error` and the reason).
/// </summary>
public sealed class MachineValues : IVariables
{
    public const char Sigil = '$';

    private sealed record Source(Func<object> Read, Func<object> Context);

    private static readonly ConcurrentDictionary<(Type, string), MemberInfo> Members = new();
    private static readonly ConcurrentDictionary<Type, (MethodInfo Has, MethodInfo Get)> MachineMethods = new();
    private readonly Dictionary<string, Source> _sources = new(StringComparer.Ordinal);

    /// <summary>Turns an engine value into a plain one (Godot: StringName and NodePath to text).</summary>
    public Func<object, object> Convert { get; set; }

    public IEnumerable<string> Sources => _sources.Keys;

    /// <summary>A machine and its context (the model its states use), which the machine does not expose.</summary>
    public void Add(string name, IStateMachine machine, object context = null) => Add(name, () => machine, () => context);

    /// <summary>Any object: a node, a model.</summary>
    public void Add(string name, object source) => Add(name, () => source);

    /// <summary>A source resolved on every read (a node that may change or go away).</summary>
    public void Add(string name, Func<object> source, Func<object> context = null)
    {
        name ??= "";
        if (name.Length > 0 && (!(char.IsLetter(name[0]) || name[0] == '_') || !name.All(c => char.IsLetterOrDigit(c) || c == '_')))
            throw new ArgumentException($"'{name}' is not a value source name (letters, digits, _)", nameof(name));
        _sources[name] = new Source(source ?? throw new ArgumentNullException(nameof(source)), context ?? (() => null));
    }

    public bool Remove(string name) => _sources.Remove(name ?? "");

    public bool TryGet(string name, out object value)
    {
        value = null;
        if (!Split(name, out Source source, out string[] path))
            return false;
        object current = source.Read();
        int next = 0;
        if (current is IStateMachine machine)
        {
            if (!MachineStep(machine, source, path, ref current, ref next))
                return false;
        }
        else if (current == null)
        {
            return false;
        }
        for (; next < path.Length; next++)
        {
            if (current == null)
                throw new DialogueRuntimeException($"'{name}': '{path[next - 1]}' is null");
            MemberInfo member = Member(current.GetType(), path[next]);
            if (member == null)
                return false;
            current = Read(member, current, name);
        }
        value = Convert != null ? Convert(current) : current;
        return true;
    }

    /// <summary>
    /// For the validator: whether the name can be read, judged by the objects as they are now and, where
    /// a value is null, by the declared type. Never throws.
    /// </summary>
    public bool Knows(string name)
    {
        if (!Split(name, out Source source, out string[] path))
            return false;
        object root = Safe(source.Read);
        if (root is IStateMachine machine)
        {
            string first = path[0];
            if (first is "state" or "path")
                return Chain(null, typeof(string), path, 1);
            if (first == "time")
                return Chain(null, typeof(double), path, 1);
            if (HasState(machine, first))
                return path.Length == 1 || Chain(StateObject(machine, first), null, path, 1);
            object context = Safe(source.Context);
            return context != null && Chain(context, null, path, 0);
        }
        return root != null && Chain(root, null, path, 0);
    }

    /// <summary>Where the name `$a.b` that starts at `at` (on the `$`) ends, or -1 if it is not a name.</summary>
    public static int NameEnd(string text, int at)
    {
        if (at + 1 >= text.Length || text[at] != Sigil || !IsStart(text[at + 1]))
            return -1;
        int i = at + 1;
        while (true)
        {
            while (i < text.Length && (char.IsLetterOrDigit(text[i]) || text[i] == '_'))
                i++;
            if (i + 1 < text.Length && text[i] == '.' && IsStart(text[i + 1]))
                i++;
            else
                return i;
        }
    }

    private static bool IsStart(char c) => char.IsLetter(c) || c == '_';

    private bool Split(string name, out Source source, out string[] path)
    {
        source = null;
        path = null;
        if (name == null || name.Length < 2 || name[0] != Sigil)
            return false;
        string[] parts = name[1..].Split('.');
        if (parts.Length > 1 && parts[0].Length > 0 && _sources.TryGetValue(parts[0], out source))
        {
            path = parts[1..];
            return true;
        }
        if (_sources.TryGetValue("", out source))
        {
            path = parts;
            return true;
        }
        return false;
    }

    // The first segment on a machine: a built-in name, a state, or (without moving on) the context.
    private static bool MachineStep(IStateMachine machine, Source source, string[] path, ref object current, ref int next)
    {
        string first = path[0];
        next = 1;
        switch (first)
        {
            case "state":
                current = machine.Current;
                return true;
            case "path":
                current = machine.CurrentPath;
                return true;
            case "time":
                object leaf = StateObject(machine, machine.Current);
                current = leaf == null ? 0.0 : Read(Member(leaf.GetType(), "TimeInState"), leaf, "$time");
                return true;
        }
        if (HasState(machine, first))
        {
            current = path.Length == 1 ? machine.IsIn(first) : StateObject(machine, first);
            return true;
        }
        current = source.Context();
        next = 0;
        return current != null;
    }

    private static bool Chain(object instance, Type type, string[] path, int from)
    {
        for (int i = from; i < path.Length; i++)
        {
            MemberInfo member = Member(instance?.GetType() ?? type, path[i]);
            if (member == null)
                return false;
            type = member is PropertyInfo p ? p.PropertyType : ((FieldInfo)member).FieldType;
            object owner = instance;
            instance = owner == null ? null : Safe(() => Read(member, owner, ""));
        }
        return true;
    }

    private static MemberInfo Member(Type type, string name) =>
        type == null ? null : Members.GetOrAdd((type, name), key =>
        {
            const BindingFlags flags = BindingFlags.Public | BindingFlags.Instance;
            PropertyInfo property = key.Item1.GetProperty(key.Item2, flags);
            if (property != null && property.GetMethod != null && property.GetIndexParameters().Length == 0)
                return property;
            return key.Item1.GetField(key.Item2, flags);
        });

    private static object Read(MemberInfo member, object instance, string name)
    {
        try
        {
            return member is PropertyInfo p ? p.GetValue(instance) : ((FieldInfo)member).GetValue(instance);
        }
        catch (TargetInvocationException e)
        {
            throw new DialogueRuntimeException($"'{name}' could not be read: {e.InnerException?.Message ?? e.Message}");
        }
    }

    private static object Safe(Func<object> read)
    {
        try
        {
            return read();
        }
        catch (Exception)
        {
            return null;
        }
    }

    // The machine template only hands out its states through the generic Get<T>(id): closed once per type.
    private static (MethodInfo Has, MethodInfo Get) Methods(Type type) => MachineMethods.GetOrAdd(type, t =>
    {
        MethodInfo has = t.GetMethod("Has", new[] { typeof(string) });
        MethodInfo get = t.GetMethods().FirstOrDefault(m => m.Name == "Get" && m.IsGenericMethodDefinition && m.GetParameters().Length == 1);
        Type context = t.IsGenericType ? t.GetGenericArguments()[0] : null;
        return (has, get == null || context == null ? null : get.MakeGenericMethod(typeof(State<>).MakeGenericType(context)));
    });

    private static bool HasState(IStateMachine machine, string id) =>
        Methods(machine.GetType()).Has?.Invoke(machine, new object[] { id }) is true;

    private static object StateObject(IStateMachine machine, string id)
    {
        MethodInfo get = Methods(machine.GetType()).Get;
        return get == null || !HasState(machine, id) ? null : get.Invoke(machine, new object[] { id });
    }
}
