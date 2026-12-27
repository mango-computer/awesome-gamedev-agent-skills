// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;

namespace Dialogue;

/// <summary>
/// Conversations written in code (tests, generated dialogues): the same as the JSON.
/// <code>
/// new GraphBuilder("demo", "hello")
///     .Node("hello", n => n.Says("spark", "Hello.").Next("end"))
///     .Node("end", n => n.End())
///     .Build();
/// </code>
/// </summary>
public sealed class GraphBuilder
{
    private readonly DialogueGraph _graph;

    public GraphBuilder(string id, string start) => _graph = new DialogueGraph { Id = id, Start = start };

    public GraphBuilder Node(string id, Action<NodeBuilder> write)
    {
        var node = new DialogueNode();
        write(new NodeBuilder(node));
        _graph.Nodes[id] = node;
        return this;
    }

    public DialogueGraph Build() => _graph;
}

/// <summary>A node, step by step.</summary>
public sealed class NodeBuilder
{
    private readonly DialogueNode _node;

    internal NodeBuilder(DialogueNode node) => _node = node;

    public NodeBuilder Says(string speaker, string line)
    {
        _node.Speaker = speaker;
        _node.Line = line;
        return this;
    }

    public NodeBuilder Mood(string mood)
    {
        _node.Mood = mood;
        return this;
    }

    public NodeBuilder Set(string name, string expression)
    {
        (_node.Set ??= new Dictionary<string, string>())[name] = expression;
        return this;
    }

    public NodeBuilder Do(params string[] commands)
    {
        (_node.Do ??= new List<string>()).AddRange(commands);
        return this;
    }

    public NodeBuilder Next(string id)
    {
        _node.Next = id;
        return this;
    }

    public NodeBuilder Choice(string text, string to, string @if = null, Dictionary<string, string> set = null,
        string[] @do = null, string id = null)
    {
        (_node.Choices ??= new List<DialogueChoice>()).Add(new DialogueChoice
        {
            Id = id, Text = text, To = to, If = @if, Set = set, Do = @do == null ? null : new List<string>(@do),
        });
        return this;
    }

    public NodeBuilder Branch(string to, string @if = null)
    {
        (_node.Branch ??= new List<DialogueCase>()).Add(new DialogueCase { If = @if, To = to });
        return this;
    }

    public NodeBuilder Wait(double seconds)
    {
        _node.Wait = seconds;
        return this;
    }

    public NodeBuilder Await(string name)
    {
        _node.Await = name;
        return this;
    }

    public NodeBuilder End()
    {
        _node.End = true;
        return this;
    }
}
