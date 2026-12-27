// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace Dialogue;

/// <summary>Why the cursor stops: something that waits for the player or for time.</summary>
public enum StopKind { Line, Choices, Wait, Await, End }

/// <summary>A cursor stop; Reason, for End ("end", "error").</summary>
public readonly record struct Stop(StopKind Kind, string Reason = null);

/// <summary>
/// The conversation without engine and without states: the machine's context. It knows how to run
/// the graph (the cursor passes through silent nodes without stopping and halts at whatever waits),
/// type the line over time, offer choices and wait. Each change leaves an event in the outbox
/// (Outbox), which the flow empties toward the game. Commands (`do`) stop the cursor: the flow
/// delivers them and the game handles them before the run continues.
/// </summary>
public sealed class DialogueModel
{
    private readonly List<DialogueEvent> _outbox = new();
    private readonly List<OfferedChoice> _choices = new();
    private readonly LinkedList<BacklogLine> _backlog = new();
    private string _at;
    private bool _entered;                      // the node's set and do already done
    private Stop? _pending;
    private double _revealed;
    private double _pauseLeft;
    private int _nextPause;
    private int _pausedAt = -1;                 // rune where the punctuation pause was already done
    private bool _completed;
    private bool _continued;
    private Rune[] _runes = Array.Empty<Rune>();
    private string _lineSource;                 // the line already interpolated, before markup (for saving)
    private readonly HashSet<string> _latched = new(StringComparer.Ordinal);

    public DialogueModel(DialogueTuning tuning, VariableStore story, IVariables game = null, ITranslator translator = null)
    {
        Tuning = tuning ?? new DialogueTuning();
        Story = story ?? new VariableStore();
        Vars = new LayeredVariables(Story, game);
        Translator = translator;
        Story.Changed += (name, value) =>
        {
            if (IsOpen)
                Emit(new VariableChanged(Serial, name, value));
        };
    }

    public DialogueTuning Tuning { get; }
    public DialogueSettings Settings { get; } = new();
    public VariableStore Story { get; }
    /// <summary>What expressions read: the story and then the game.</summary>
    public IVariables Vars { get; }
    /// <summary>Tags of custom effects (RichTextEffect) the view has installed: they are markup, not text.</summary>
    public HashSet<string> MarkupTags { get; } = new(StringComparer.Ordinal);
    public ITranslator Translator { get; set; }
    public OpenPolicy OpenPolicy { get; set; } = OpenPolicy.Replace;

    // --- The conversation --------------------------------------------------------------------

    public DialogueGraph Graph { get; private set; }
    /// <summary>Number of the current conversation (or the last one): goes up with each one.</summary>
    public int Serial { get; private set; }
    public bool IsOpen { get; private set; }
    public string NodeId { get; private set; } = "";
    public string LastError { get; private set; }
    /// <summary>Why it will end: set by the End stop ("end", "error").</summary>
    public string EndReason { get; private set; }

    // --- The line ---------------------------------------------------------------------------

    public string Speaker { get; private set; }
    public string Mood { get; private set; }
    public LineText Line { get; private set; }
    /// <summary>Visible runes of the line (what the view puts in VisibleCharacters).</summary>
    public int Visible => Line == null ? 0 : Math.Min((int)Math.Floor(_revealed + 1e-9), Line.Length);
    public bool LineComplete => Line != null && _completed;
    /// <summary>The current line has choices after it (they are offered when it finishes typing).</summary>
    public bool LineHasChoices { get; private set; }

    // --- Choices, waits, grace, backlog -----------------------------------------------------

    public IReadOnlyList<OfferedChoice> Choices => _choices;
    public double WaitSeconds { get; private set; }
    public string AwaitName { get; private set; }
    public double GraceLeft { get; private set; }
    public bool InGrace => GraceLeft > 0.0;
    public IEnumerable<BacklogLine> Backlog => _backlog;

    /// <summary>The cursor has to continue (after a command, a choice, an advance or a wait).</summary>
    public bool NeedsRun { get; private set; }

    // --- What the states ask for -------------------------------------------------------------

    internal void Begin(DialogueGraph graph, string start)
    {
        Reset();
        Graph = graph ?? throw new ArgumentNullException(nameof(graph));
        Serial++;
        IsOpen = true;
        LastError = null;
        EndReason = null;
        GraceLeft = Tuning.Grace;
        Goto(start ?? graph.Start);
        NeedsRun = true;
        Emit(new DialogueStarted(Serial, graph.Id));
    }

    internal void Finish(string reason)
    {
        if (!IsOpen)
            return;
        IsOpen = false;
        Emit(new DialogueEnded(Serial, Graph.Id, reason));
        Reset();
    }

    internal void TickGrace(double dt) => GraceLeft = Math.Max(GraceLeft - dt, 0.0);

    /// <summary>Runs through the nodes until something that waits, or until some commands to deliver.</summary>
    internal void RunUntilStop()
    {
        NeedsRun = false;
        _continued = false;
        for (int jumps = 0; jumps < Tuning.MaxJumps; jumps++)
        {
            if (_at == null || !Graph.Nodes.TryGetValue(_at, out DialogueNode node))
            {
                Fail($"node '{_at}' does not exist");
                return;
            }
            NodeId = _at;
            if (!_entered)
            {
                _entered = true;
                if (!Try(() => Story.Apply(node.Set, Vars)))
                    return;
                if (node.Do is { Count: > 0 })
                {
                    Issue(node.Do);
                    NeedsRun = true;                // the flow delivers the commands and comes back here
                    return;
                }
            }
            if (node.Branch != null)
            {
                DialogueCase taken = null;
                if (!Try(() => taken = node.Branch.FirstOrDefault(c => c.If == null || Expr.Truthy(Expr.Eval(c.If, Vars)))))
                    return;
                if (taken == null)
                {
                    Fail($"no branch case holds in '{NodeId}'");
                    return;
                }
                Goto(taken.To);
                continue;
            }
            if (node.Line != null)
            {
                if (node.Choices != null && !Offer(node.Choices))
                    return;
                if (!Try(() => StartLine(node)))
                    return;
                _pending = new Stop(StopKind.Line);
                return;
            }
            if (node.Choices != null)
            {
                if (Offer(node.Choices))
                    _pending = new Stop(StopKind.Choices);
                return;
            }
            if (node.Wait != null)
            {
                WaitSeconds = node.Wait.Value;
                AwaitName = null;
                Emit(new WaitStarted(Serial, null, WaitSeconds));
                _pending = new Stop(StopKind.Wait);
                return;
            }
            if (node.Await != null && _latched.Remove(node.Await))
            {
                Goto(node.Next);                    // the game already resumed it before it was reached: continue
                continue;
            }
            if (node.Await != null)
            {
                AwaitName = node.Await;
                WaitSeconds = 0.0;
                Emit(new WaitStarted(Serial, AwaitName, 0.0));
                _pending = new Stop(StopKind.Await);
                return;
            }
            if (node.End)
            {
                End("end");
                return;
            }
            Goto(node.Next);
        }
        Fail($"more than {Tuning.MaxJumps} jumps without stopping");
    }

    /// <summary>The stop the cursor left for the machine (once).</summary>
    internal bool TakeStop(out Stop stop)
    {
        stop = _pending ?? default;
        bool any = _pending != null && IsOpen;
        _pending = null;
        if (any && stop.Kind == StopKind.End)
            EndReason = stop.Reason;
        return any;
    }

    internal List<DialogueEvent> TakeOutbox()
    {
        var batch = new List<DialogueEvent>(_outbox);
        _outbox.Clear();
        return batch;
    }

    internal bool HasOutbox => _outbox.Count > 0;

    /// <summary>Types the line for `dt` seconds: speed, speed changes and pauses.</summary>
    internal void Reveal(double dt)
    {
        if (Line == null || _completed)
            return;
        int before = Visible;
        double budget = dt;
        while (budget > 1e-12 && _revealed < Line.Length)
        {
            if (_pauseLeft > 0.0)
            {
                double used = Math.Min(_pauseLeft, budget);
                _pauseLeft -= used;
                budget -= used;
                continue;
            }
            int at = (int)Math.Floor(_revealed + 1e-9);
            if (_nextPause < Line.Pauses.Count && Line.Pauses[_nextPause].At <= at)
            {
                _pauseLeft = Line.Pauses[_nextPause++].Seconds;
                continue;
            }
            if (at > 0 && at != _pausedAt && at < Line.Length && Punctuation(at - 1) is double pause and > 0.0)
            {
                _pausedAt = at;
                _pauseLeft = pause;
                continue;
            }
            double rate = Tuning.CharsPerSecond * Settings.TextSpeed * SpeedAt(at);
            double toNext = at + 1 - _revealed;
            double need = toNext / rate;
            if (need <= budget)
            {
                _revealed = at + 1;
                budget -= need;
            }
            else
            {
                _revealed += budget * rate;
                budget = 0.0;
            }
        }
        Revealed(before);
    }

    internal void RevealAll()
    {
        if (Line == null || _completed)
            return;
        int before = Visible;
        _revealed = Line.Length;
        _pauseLeft = 0.0;
        Revealed(before);
    }

    /// <summary>After a whole line: continues along `next`, or requests the end.</summary>
    internal void Continue()
    {
        if (_continued || !IsOpen || !Graph.Nodes.TryGetValue(NodeId, out DialogueNode node))
            return;
        _continued = true;
        if (node.End)
        {
            End("end");
            return;
        }
        Goto(node.Next);
        NeedsRun = true;
    }

    /// <summary>The wait ended or the game resumed the `await`: continues along `next`.</summary>
    internal void ContinueAfterWait()
    {
        WaitSeconds = 0.0;
        AwaitName = null;
        Continue();
    }

    /// <summary>
    /// A Resume that arrives before its `await` (the game answers a command that comes right before):
    /// it is remembered and the `await` of that name passes without stopping. Only in this conversation.
    /// </summary>
    internal void Latch(string name)
    {
        if (!string.IsNullOrEmpty(name))
            _latched.Add(name);
    }

    public IReadOnlyCollection<string> Latched => _latched;

    internal void OfferChoices()
    {
        GraceLeft = Tuning.Grace;
        Emit(new ChoicesOffered(Serial, _choices.ToArray()));
    }

    /// <summary>The player chooses: its assignments, its commands (which the game handles first) and its destination.</summary>
    internal bool Choose(int index)
    {
        if (index < 0 || index >= _choices.Count)
            return false;
        OfferedChoice choice = _choices[index];
        _choices.Clear();
        Emit(new ChoiceMade(Serial, index, choice.Id));
        if (!Try(() => Story.Apply(choice.Data.Set, Vars)))
            return true;
        if (choice.Data.Do is { Count: > 0 })
            Issue(choice.Data.Do);
        Goto(choice.Data.To);
        NeedsRun = true;
        return true;
    }

    // --- Internals ----------------------------------------------------------------------------

    private void StartLine(DialogueNode node)
    {
        string key = $"{Graph.Id}:{NodeId}";
        string source = Translator?.Translate(key, node.Line) ?? node.Line;
        _lineSource = TextTemplate.Interpolate(source, Vars);
        LineText text = Markup.Parse(_lineSource, MarkupTags);
        Speaker = node.Speaker ?? "";
        Mood = node.Mood ?? "";
        Line = text;
        LineHasChoices = node.Choices != null;
        _runes = text.Counted.EnumerateRunes().ToArray();
        _revealed = 0.0;
        _pauseLeft = 0.0;
        _nextPause = 0;
        _pausedAt = -1;
        _completed = false;
        _backlog.AddLast(new BacklogLine(Speaker, text.Plain));
        while (_backlog.Count > Math.Max(Tuning.Backlog, 0))
            _backlog.RemoveFirst();
        Emit(new LineStarted(Serial, NodeId, Speaker, Mood, text));
        if (Settings.InstantText || text.Length == 0)
            RevealAll();
    }

    private bool Offer(List<DialogueChoice> choices)
    {
        _choices.Clear();
        for (int i = 0; i < choices.Count; i++)
        {
            DialogueChoice choice = choices[i];
            bool holds = false;
            string text = null;
            if (!Try(() =>
            {
                holds = choice.If == null || Expr.Truthy(Expr.Eval(choice.If, Vars));
                if (holds)
                {
                    string id = choice.Id ?? i.ToString();
                    string source = Translator?.Translate($"{Graph.Id}:{NodeId}:{id}", choice.Text) ?? choice.Text;
                    text = TextTemplate.Interpolate(source, Vars);
                }
            }))
                return false;
            if (holds)
                _choices.Add(new OfferedChoice(_choices.Count, choice.Id ?? i.ToString(), text) { Data = choice });
        }
        if (_choices.Count == 0)
        {
            Fail($"no choice available in '{NodeId}'");
            return false;
        }
        return true;
    }

    private void Issue(IEnumerable<string> commands)
    {
        foreach (string command in commands)
        {
            string[] parts = command.Split(':', 2);
            Emit(new CommandIssued(Serial, parts[0], parts.Length > 1 ? parts[1] : ""));
        }
    }

    private void Revealed(int before)
    {
        if (Visible != before)
            Emit(new TextRevealed(Serial, Visible));
        if (_revealed >= Line.Length && !_completed)
        {
            _completed = true;
            Emit(new LineCompleted(Serial));
        }
    }

    private double SpeedAt(int at)
    {
        double factor = 1.0;
        foreach (TextSpeed speed in Line.Speeds)
        {
            if (speed.At > at)
                break;
            factor = speed.Factor;
        }
        return factor;
    }

    private double? Punctuation(int index)
    {
        if (index < 0 || index >= _runes.Length)
            return null;
        return _runes[index].Value switch
        {
            '.' or '!' or '?' or '…' => Tuning.SentencePause,
            ',' or ';' or ':' => Tuning.CommaPause,
            _ => null,
        };
    }

    private void Goto(string id)
    {
        _at = id;
        _entered = false;
    }

    private void End(string reason) => _pending = new Stop(StopKind.End, reason);

    private void Fail(string message)
    {
        LastError = message;
        End("error");
    }

    /// <summary>What is only known at play time (a missing variable) ends the conversation with an error.</summary>
    private bool Try(Action action)
    {
        try
        {
            action();
            return true;
        }
        catch (DialogueRuntimeException e)
        {
            Fail(e.Message);
            return false;
        }
        catch (ExprException e)
        {
            Fail(e.Message);
            return false;
        }
        catch (DialogueFormatException e)
        {
            Fail(e.Message);
            return false;
        }
    }

    private void Reset()
    {
        _latched.Clear();
        _pending = null;
        NeedsRun = false;
        _choices.Clear();
        Line = null;
        Speaker = Mood = null;
        LineHasChoices = false;
        WaitSeconds = 0.0;
        AwaitName = null;
        _completed = false;
        _continued = false;
        _entered = false;
        _at = null;
        NodeId = "";
    }

    private void Emit(DialogueEvent e) => _outbox.Add(e);

    // --- Save and load ------------------------------------------------------------------------

    /// <summary>
    /// After loading: the events that say where the conversation is (start, line, what is already
    /// typed, choices, wait), so that a view that only listens can rebuild it.
    /// </summary>
    internal void Replay(bool choosing)
    {
        if (!IsOpen)
            return;
        Emit(new DialogueStarted(Serial, Graph.Id));
        if (Line != null)
        {
            Emit(new LineStarted(Serial, NodeId, Speaker, Mood, Line));
            if (Visible > 0)
                Emit(new TextRevealed(Serial, Visible));
            if (_completed)
                Emit(new LineCompleted(Serial));
        }
        if (choosing && _choices.Count > 0)
            Emit(new ChoicesOffered(Serial, _choices.ToArray()));
        if (WaitSeconds > 0.0 || AwaitName != null)
            Emit(new WaitStarted(Serial, AwaitName, WaitSeconds));
    }

    /// <summary>Everything the conversation holds inside (without the machine, which the flow saves).</summary>
    internal DialogueSave Save() => new()
    {
        Serial = Serial, Open = IsOpen, Graph = Graph?.Id, Node = NodeId, At = _at, Entered = _entered,
        Speaker = Speaker, Mood = Mood, LineSource = Line == null ? null : _lineSource, LineHasChoices = LineHasChoices,
        Revealed = _revealed, PauseLeft = _pauseLeft, NextPause = _nextPause, PausedAt = _pausedAt,
        Completed = _completed, Continued = _continued,
        Choices = _choices.Select(c => new SavedChoice(c.Index, c.Id, c.Text)).ToList(),
        WaitSeconds = WaitSeconds, AwaitName = AwaitName, GraceLeft = GraceLeft,
        Backlog = _backlog.ToList(), EndReason = EndReason, LastError = LastError, NeedsRun = NeedsRun,
        Latched = _latched.ToList(),
    };

    internal void Restore(DialogueSave save, DialogueGraph graph)
    {
        if (_outbox.Count > 0 || _pending != null)
            throw new InvalidOperationException("restore a dialogue only between requests");
        Reset();
        Graph = graph;
        Serial = save.Serial;
        IsOpen = save.Open;
        NodeId = save.Node ?? "";
        _at = save.At;
        _entered = save.Entered;
        Speaker = save.Speaker;
        Mood = save.Mood;
        LineHasChoices = save.LineHasChoices;
        if (save.LineSource != null)
        {
            _lineSource = save.LineSource;
            Line = Markup.Parse(save.LineSource, MarkupTags);
            _runes = Line.Counted.EnumerateRunes().ToArray();
        }
        _revealed = save.Revealed;
        _pauseLeft = save.PauseLeft;
        _nextPause = save.NextPause;
        _pausedAt = save.PausedAt;
        _completed = save.Completed;
        _continued = save.Continued;
        DialogueNode node = graph != null && save.Node != null && graph.Nodes.TryGetValue(save.Node, out DialogueNode n) ? n : null;
        foreach (SavedChoice c in save.Choices ?? new List<SavedChoice>())
        {
            DialogueChoice data = node?.Choices?.Where((choice, i) => (choice.Id ?? i.ToString()) == c.Id).FirstOrDefault()
                ?? throw new InvalidOperationException($"the saved choice '{c.Id}' is not in '{save.Node}' any more");
            _choices.Add(new OfferedChoice(c.Index, c.Id, c.Text) { Data = data });
        }
        WaitSeconds = save.WaitSeconds;
        AwaitName = save.AwaitName;
        GraceLeft = save.GraceLeft;
        _backlog.Clear();
        foreach (BacklogLine line in save.Backlog ?? new List<BacklogLine>())
            _backlog.AddLast(line);
        EndReason = save.EndReason;
        LastError = save.LastError;
        NeedsRun = save.NeedsRun;
        foreach (string name in save.Latched ?? new List<string>())
            _latched.Add(name);
    }
}
