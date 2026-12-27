using System;
using System.Collections.Generic;
using System.Linq;
using Fsm;
using Godot;
using GodotArray = Godot.Collections.Array;
using GodotDictionary = Godot.Collections.Dictionary;

namespace Dialogue;

/// <summary>
/// The dialogue component in the scene. It holds a DialogueFlow (the core, without Godot) and advances
/// it in _Process; it turns each event into a signal, hands the commands to the DialogueListener nodes
/// and exposes the machine through a StateMachineNode in Manual mode (its signals and the debug
/// label, without a second tick). It draws nothing: a view (DialogueBoxView) listens to its
/// signals and asks it to advance or choose; anything else in the game can do the same.
/// No static state: there can be several at once (a speech bubble and a box, two players).
/// To add states, inherit and return your flow from CreateFlow().
/// </summary>
[GlobalClass]
public partial class DialogueController : Node
{
    [Signal] public delegate void DialogueStartedEventHandler(string dialogue);
    /// <summary>`text` carries the BBCode for a RichTextLabel; `length` is its visible characters.</summary>
    [Signal] public delegate void LineStartedEventHandler(string speaker, string mood, string text, int length);
    [Signal] public delegate void TextRevealedEventHandler(int visible);
    [Signal] public delegate void LineCompletedEventHandler();
    /// <summary>Each choice: { "index": int, "id": String, "text": String }.</summary>
    [Signal] public delegate void ChoicesOfferedEventHandler(GodotArray choices);
    [Signal] public delegate void ChoiceMadeEventHandler(int index, string id);
    [Signal] public delegate void CommandIssuedEventHandler(string command, string argument);
    [Signal] public delegate void VariableChangedEventHandler(string name, Variant value);
    /// <summary>A wait: a few seconds (`awaitName` empty) or until the game calls Resume(awaitName).</summary>
    [Signal] public delegate void WaitStartedEventHandler(string awaitName, double seconds);
    [Signal] public delegate void DialogueEndedEventHandler(string dialogue, string reason);

    private readonly Dictionary<string, object> _gameValues = new(StringComparer.Ordinal);
    private readonly HashSet<string> _validated = new();
    private DialogueFlow _flow;

    public DialogueController() => ProcessMode = ProcessModeEnum.Always;   // the dialogue keeps running while the game is paused

    [Export] public DialogueTuningResource Tuning { get; set; }
    [Export] public Godot.Collections.Array<SpeakerResource> Speakers { get; set; } = new();
    /// <summary>The story variables and their initial value (if no Story is given from code).</summary>
    [Export] public GodotDictionary StoryVariables { get; set; } = new();
    /// <summary>The names of the game variables that dialogues may read (for validation).</summary>
    [Export] public Godot.Collections.Array<string> GameVariableNames { get; set; } = new();
    /// <summary>The commands that exist (for validation); empty: any.</summary>
    [Export] public Godot.Collections.Array<string> KnownCommands { get; set; } = new();
    [Export] public OpenPolicy OpenPolicy { get; set; } = OpenPolicy.Replace;
    /// <summary>Validates each conversation the first time it is opened: with errors it does not open it.</summary>
    [Export] public bool ValidateOnStart { get; set; } = true;
    /// <summary>
    /// `$` value sources from the editor: a StateMachineNode (`$name.state`, `$name.&lt;id&gt;`…) or any
    /// node (`$name.Property`). A machine with its context is registered from code with
    /// Values.Add(name, machine, context).
    /// </summary>
    [Export] public Godot.Collections.Dictionary<string, Node> ValueSources { get; set; } = new();

    /// <summary>The story variables. Set them before _Ready to share them between controllers.</summary>
    public VariableStore Story { get; set; }
    /// <summary>Game variables from code (read on each query); they add to those set with SetGameVariable().</summary>
    public IVariables GameVariables { get; set; }
    /// <summary>The `$` values of the game's machines and objects (read-only). `$dialogue` is the dialogue's own.</summary>
    public MachineValues Values { get; } = new() { Convert = PlainValue };

    public DialogueFlow Flow => _flow ?? throw new InvalidOperationException($"{Name}: the controller is not ready");
    public DialogueModel Model => Flow.Model;
    public StateMachineNode MachineNode { get; private set; }
    public bool IsOpen => _flow?.IsOpen == true;
    public string State => _flow?.State ?? "";
    /// <summary>What the last request returned (to know whether the input was handled).</summary>
    public SendResult LastResult { get; private set; }
    /// <summary>The problems from the last validation (empty if all is well).</summary>
    public IReadOnlyList<Issue> LastIssues { get; private set; } = Array.Empty<Issue>();

    /// <summary>The flow it uses: inherit and return your own (with Extend()) to add states.</summary>
    protected virtual DialogueFlow CreateFlow(DialogueModel model) => new(model) { OpenPolicy = OpenPolicy };

    /// <summary>
    /// In _EnterTree and not in _Ready: Godot calls _EnterTree on the whole tree before any
    /// _Ready, so the "StateMachine" node already exists when another node in the scene looks it up
    /// by its path (a debug label, the view).
    /// </summary>
    public override void _EnterTree()
    {
        if (_flow != null)
            return;                                 // entering the tree again does not rebuild it
        Story ??= new VariableStore(StoryVariables.ToDictionary(p => p.Key.AsString(), p => Plain(p.Value)));
        var game = new LayeredVariables(GameVariables, new DictionaryVariables(_gameValues), Values);
        _flow = CreateFlow(new DialogueModel(Tuning?.ToTuning() ?? new DialogueTuning(), Story, game));
        _flow.Emitted += Publish;
        Values.Add("dialogue", () => _flow.Machine, () => _flow.Model);
        foreach (var (name, node) in ValueSources)
            Values.Add(name, () => !IsInstanceValid(node) ? null : node is StateMachineNode machine ? (object)machine.Machine : node);
        // The scene's "StateMachine" child, if it has one (other nodes reference it from the editor);
        // otherwise a new one. Always Manual: this node advances it, once per frame.
        MachineNode = GetNodeOrNull<StateMachineNode>("StateMachine");
        if (MachineNode == null)
        {
            MachineNode = new StateMachineNode { Name = "StateMachine" };
            AddChild(MachineNode);
        }
        MachineNode.Mode = TickMode.Manual;
        MachineNode.Run(_flow.Machine);
    }

    public override void _Process(double delta)
    {
        if (_flow == null)
            return;
        using StateMachineNode.HoldScope hold = MachineNode.Hold();
        _flow.Tick(delta);
    }

    // --- What the game (or the view) asks for ---------------------------------------------------

    public bool StartDialogue(DialogueResource dialogue, string start = "")
    {
        DialogueGraph graph;
        try
        {
            graph = dialogue.Graph();
        }
        catch (DialogueFormatException e)
        {
            GD.PushError($"{Name}: {e.Message}");
            return false;
        }
        return StartGraph(graph, start);
    }

    /// <summary>Opens a conversation (C#: also a graph built in code).</summary>
    public bool StartGraph(DialogueGraph graph, string start = null)
    {
        if (ValidateOnStart && _validated.Add(graph.Id) && !Valid(graph))
        {
            _validated.Remove(graph.Id);
            return false;
        }
        return Handled(Request(() => Flow.Open(graph, string.IsNullOrEmpty(start) ? null : start)));
    }

    public bool Advance() => Handled(Request(Flow.Advance));

    public bool Choose(int index) => Handled(Request(() => Flow.Choose(index)));

    public bool Close(string reason = "closed") => Handled(Request(() => Flow.Close(reason)));

    public bool Resume(string awaitName) => Handled(Request(() => Flow.Resume(awaitName)));

    public void SetGameVariable(string name, Variant value) => _gameValues[name] = Plain(value);

    public SpeakerResource Speaker(string id) => Speakers.FirstOrDefault(s => s != null && s.Id == id);

    /// <summary>The conversation in progress, as JSON (for the saved game).</summary>
    public string SaveJson() => Flow.Snapshot().ToJson();

    /// <summary>Resumes a saved conversation; `dialogues` gives each one by its id.</summary>
    public void LoadJson(string json, Func<string, DialogueResource> dialogues)
    {
        Flow.Restore(DialogueSave.FromJson(json), id => dialogues(id)?.Graph());
        MachineNode.Run(Flow.Machine);
    }

    // --- Internals -----------------------------------------------------------------------------

    private SendResult Request(Func<SendResult> request)
    {
        using StateMachineNode.HoldScope hold = MachineNode.Hold();
        LastResult = request();
        return LastResult;
    }

    private static bool Handled(SendResult result) => result is SendResult.Handled or SendResult.Transitioned or SendResult.Queued;

    private bool Valid(DialogueGraph graph)
    {
        var options = new ValidationOptions
        {
            StoryVariables = Story.Names.ToHashSet(),
            GameVariables = GameVariableNames.Concat(_gameValues.Keys).ToHashSet(),
            Commands = KnownCommands.Count > 0 ? KnownCommands.ToHashSet() : null,
            Speakers = Speakers.Count > 0 ? Speakers.Where(s => s != null).Select(s => s.Id).ToHashSet() : null,
            MachineValues = Values.Knows,
            MarkupTags = Model.MarkupTags,
        };
        // Without declared game names the variables are not checked (the game may supply them from code).
        if (GameVariables != null && GameVariableNames.Count == 0)
            options = new ValidationOptions { Commands = options.Commands, Speakers = options.Speakers, MachineValues = Values.Knows, MarkupTags = Model.MarkupTags };
        LastIssues = GraphValidator.Validate(graph, options);
        foreach (Issue issue in LastIssues)
        {
            if (issue.Severity == Severity.Error)
                GD.PushError($"{Name}: dialogue '{graph.Id}': {issue}");
            else
                GD.PushWarning($"{Name}: dialogue '{graph.Id}': {issue}");
        }
        return LastIssues.All(i => i.Severity != Severity.Error);
    }

    private void Publish(DialogueEvent e)
    {
        switch (e)
        {
            case DialogueStarted s:
                EmitSignal(SignalName.DialogueStarted, s.Graph);
                break;
            case LineStarted line:
                EmitSignal(SignalName.LineStarted, line.Speaker, line.Mood, line.Text.Display, line.Text.Length);
                break;
            case TextRevealed revealed:
                EmitSignal(SignalName.TextRevealed, revealed.Visible);
                break;
            case global::Dialogue.LineCompleted:
                EmitSignal(SignalName.LineCompleted);
                break;
            case ChoicesOffered offered:
                var choices = new GodotArray();
                foreach (OfferedChoice choice in offered.Choices)
                    choices.Add(new GodotDictionary { ["index"] = choice.Index, ["id"] = choice.Id, ["text"] = choice.Text });
                EmitSignal(SignalName.ChoicesOffered, choices);
                break;
            case ChoiceMade made:
                EmitSignal(SignalName.ChoiceMade, made.Index, made.Id);
                break;
            case CommandIssued command:
                EmitSignal(SignalName.CommandIssued, command.Name, command.Argument);
                foreach (Node node in GetTree().GetNodesInGroup(DialogueListener.Group))
                    (node as DialogueListener)?.Take(this, command.Name, command.Argument);
                break;
            case VariableChanged changed:
                EmitSignal(SignalName.VariableChanged, changed.Name, ToVariant(changed.Value));
                break;
            case WaitStarted wait:
                EmitSignal(SignalName.WaitStarted, wait.Await ?? "", wait.Seconds);
                break;
            case DialogueEnded ended:
                EmitSignal(SignalName.DialogueEnded, ended.Graph, ended.Reason);
                break;
        }
    }

    // A value read from a machine or a node: Godot's text types become string; the rest stays as it is.
    private static object PlainValue(object value) => value switch
    {
        StringName name => name.ToString(),
        NodePath path => path.ToString(),
        Variant variant => variant.VariantType is Variant.Type.Bool or Variant.Type.Int or Variant.Type.Float
            or Variant.Type.String or Variant.Type.StringName ? Plain(variant) : variant.ToString(),
        _ => value,
    };

    private static object Plain(Variant value) => value.VariantType switch
    {
        Variant.Type.Bool => value.AsBool(),
        Variant.Type.Int => (double)value.AsInt64(),
        Variant.Type.Float => value.AsDouble(),
        Variant.Type.String or Variant.Type.StringName => value.AsString(),
        _ => throw new ArgumentException($"a dialogue variable is a bool, a number or a text, not {value.VariantType}"),
    };

    private static Variant ToVariant(object value) => value switch
    {
        bool b => b,
        double d => d,
        string s => s,
        _ => default,
    };
}
