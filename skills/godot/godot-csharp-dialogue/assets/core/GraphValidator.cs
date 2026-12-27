// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Linq;

namespace Dialogue;

public enum Severity { Error, Warning }

/// <summary>A problem in a conversation: in which node ("" if it concerns the whole conversation) and what.</summary>
public sealed record Issue(Severity Severity, string Node, string Message)
{
    public override string ToString() => $"{Severity} {(Node.Length > 0 ? Node + ": " : "")}{Message}";
}

/// <summary>
/// What the game declares, for the validator to check; a null list is not checked
/// (with no options, only the shape of the conversation is looked at).
/// </summary>
public sealed class ValidationOptions
{
    /// <summary>The story variables: they are read and written.</summary>
    public ISet<string> StoryVariables { get; init; }
    /// <summary>The game's: read only.</summary>
    public ISet<string> GameVariables { get; init; }
    public ISet<string> Commands { get; init; }
    public ISet<string> Speakers { get; init; }
    /// <summary>Whether a `$` name can be read (MachineValues.Knows). Without it, when names are checked, a `$` name is an error.</summary>
    public Func<string, bool> MachineValues { get; init; }
    /// <summary>Tags of custom effects installed in the view: no warning for them.</summary>
    public ISet<string> MarkupTags { get; init; }
}

/// <summary>
/// Everything that can be known about a conversation before playing it: destinations that do not
/// exist, nodes with no exit or with two, badly written expressions and markup, variables,
/// commands and speakers that do not exist, nodes that cannot be reached, and cycles of silent
/// nodes (the cursor would go around in circles without stopping for the player).
/// </summary>
public static class GraphValidator
{
    public static IReadOnlyList<Issue> Validate(DialogueGraph graph, ValidationOptions options = null)
    {
        var issues = new List<Issue>();
        void Error(string node, string message) => issues.Add(new Issue(Severity.Error, node, message));
        void Warn(string node, string message) => issues.Add(new Issue(Severity.Warning, node, message));

        if (string.IsNullOrEmpty(graph.Start) || !graph.Nodes.ContainsKey(graph.Start))
            Error("", $"the start node '{graph.Start}' does not exist");

        foreach (var (id, node) in graph.Nodes)
        {
            int exits = (node.Next != null ? 1 : 0) + (node.Choices != null ? 1 : 0) + (node.Branch != null ? 1 : 0) + (node.End ? 1 : 0);
            if (exits != 1)
                Error(id, exits == 0 ? "no exit (next, choices, branch or end)" : "more than one exit (next, choices, branch, end)");
            if ((node.Wait != null || node.Await != null) && node.Next == null)
                Error(id, "wait and await need a next to continue to");
            if (node.Wait is < 0.0)
                Error(id, "wait must not be negative");
            if (node.Branch != null && node.Line != null)
                Error(id, "a branch node has no line (it jumps without stopping)");
            Target(id, node.Next);
            if (node.Line != null)
            {
                Text(id, node.Line, "line");
                Speaker(id, node.Speaker);
            }
            Assignments(id, node.Set);
            Commands(id, node.Do);
            if (node.Choices != null)
            {
                if (node.Choices.Count == 0)
                    Error(id, "no choices in the list");
                var seen = new HashSet<string>();
                for (int i = 0; i < node.Choices.Count; i++)
                {
                    DialogueChoice choice = node.Choices[i];
                    string choiceId = choice.Id ?? i.ToString();
                    if (!seen.Add(choiceId))
                        Error(id, $"choice id '{choiceId}' used twice");
                    Text(id, choice.Text, $"choice '{choiceId}'");
                    Condition(id, choice.If);
                    Target(id, choice.To);
                    Assignments(id, choice.Set);
                    Commands(id, choice.Do);
                }
            }
            if (node.Branch != null)
            {
                foreach (DialogueCase option in node.Branch)
                {
                    Condition(id, option.If);
                    Target(id, option.To);
                }
                if (node.Branch.Count == 0 || node.Branch[^1].If != null)
                    Warn(id, "the branch has no default case (last one without 'if'): if none holds, the dialogue ends with an error");
            }
        }

        foreach (string lost in graph.Nodes.Keys.Except(Reachable(graph)))
            Warn(lost, "unreachable from the start");
        foreach (string cycle in SilentCycles(graph))
            Error(cycle, "silent cycle: these nodes jump to each other without a line, a choice or a wait");
        return issues;

        void Target(string id, string to)
        {
            if (to != null && !graph.Nodes.ContainsKey(to))
                Error(id, $"goes to '{to}', which does not exist");
        }

        void Speaker(string id, string speaker)
        {
            if (options?.Speakers != null && !string.IsNullOrEmpty(speaker) && !options.Speakers.Contains(speaker))
                Error(id, $"unknown speaker '{speaker}'");
        }

        void Text(string id, string text, string what)
        {
            try
            {
                foreach (string expression in TextTemplate.Expressions(text))
                    Names(id, Expr.Parse(expression), what);
                Markup.Parse(text, options?.MarkupTags);
                foreach (string tag in Markup.UnknownTags(text, options?.MarkupTags))
                    Warn(id, $"{what}: [{tag}] is not BBCode or an installed effect, so it shows as text");
                foreach (string tag in Markup.InvalidCharTags(text))
                    Warn(id, $"{what}: [{tag}] is not a hexadecimal code point (Godot shows \uFFFD and logs an error)");
            }
            catch (ExprException e)
            {
                Error(id, $"{what}: {e.Message} (an open brace?)");
            }
            catch (DialogueFormatException e)
            {
                Error(id, $"{what}: {e.Message}");
            }
        }

        void Condition(string id, string condition)
        {
            if (condition == null)
                return;
            try
            {
                Names(id, Expr.Parse(condition), $"condition '{condition}'");
            }
            catch (ExprException e)
            {
                Error(id, $"condition '{condition}': {e.Message}");
            }
        }

        void Assignments(string id, Dictionary<string, string> set)
        {
            if (set == null)
                return;
            foreach (var (name, expression) in set)
            {
                if (name.StartsWith(Dialogue.MachineValues.Sigil))
                    Error(id, $"'{name}' is a machine value, read-only");
                else if (options?.StoryVariables != null && !options.StoryVariables.Contains(name))
                    Error(id, options.GameVariables?.Contains(name) == true
                        ? $"'{name}' is a game variable, read-only"
                        : $"sets '{name}', which is not a declared story variable");
                try
                {
                    Names(id, Expr.Parse(expression), $"set '{name}'");
                }
                catch (ExprException e)
                {
                    Error(id, $"set '{name}' = '{expression}': {e.Message}");
                }
            }
        }

        void Names(string id, Expr expr, string where)
        {
            bool checkNames = options?.StoryVariables != null || options?.GameVariables != null;
            foreach (string name in expr.Names)
            {
                if (name.StartsWith(Dialogue.MachineValues.Sigil))
                {
                    if (options?.MachineValues != null ? !options.MachineValues(name) : checkNames)
                        Error(id, $"{where} reads '{name}', which no registered machine or object has");
                }
                else if (checkNames && options.StoryVariables?.Contains(name) != true && options.GameVariables?.Contains(name) != true)
                {
                    Error(id, $"{where} reads '{name}', which is not declared");
                }
            }
        }

        void Commands(string id, List<string> commands)
        {
            if (commands == null)
                return;
            foreach (string command in commands)
            {
                string name = command.Split(':', 2)[0];
                if (name.Length == 0)
                    Error(id, $"empty command in '{command}'");
                else if (options?.Commands != null && !options.Commands.Contains(name))
                    Error(id, $"unknown command '{name}'");
            }
        }
    }

    /// <summary>The destinations of a node.</summary>
    public static IEnumerable<string> Targets(DialogueNode node)
    {
        if (node.Next != null)
            yield return node.Next;
        foreach (DialogueChoice choice in node.Choices ?? Enumerable.Empty<DialogueChoice>())
            yield return choice.To;
        foreach (DialogueCase option in node.Branch ?? Enumerable.Empty<DialogueCase>())
            yield return option.To;
    }

    private static HashSet<string> Reachable(DialogueGraph graph)
    {
        var seen = new HashSet<string>();
        var pending = new Stack<string>();
        if (graph.Start != null)
            pending.Push(graph.Start);
        while (pending.Count > 0)
        {
            string id = pending.Pop();
            if (!graph.Nodes.TryGetValue(id, out DialogueNode node) || !seen.Add(id))
                continue;
            foreach (string to in Targets(node))
                pending.Push(to);
        }
        return seen;
    }

    // The silent nodes that form a cycle among themselves (depth-first search, colors).
    private static IEnumerable<string> SilentCycles(DialogueGraph graph)
    {
        var state = new Dictionary<string, int>();      // 1 in progress, 2 done
        var found = new SortedSet<string>(StringComparer.Ordinal);
        foreach (string start in graph.Nodes.Keys)
            Visit(start, new List<string>());
        return found;

        void Visit(string id, List<string> path)
        {
            if (!graph.Nodes.TryGetValue(id, out DialogueNode node) || !node.Silent)
                return;
            if (state.TryGetValue(id, out int s))
            {
                if (s == 1)
                    foreach (string member in path.SkipWhile(p => p != id))
                        found.Add(member);
                return;
            }
            state[id] = 1;
            path.Add(id);
            foreach (string to in Targets(node))
                Visit(to, path);
            path.RemoveAt(path.Count - 1);
            state[id] = 2;
        }
    }
}
