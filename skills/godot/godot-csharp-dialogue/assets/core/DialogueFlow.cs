// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using System;
using System.Collections.Generic;
using Fsm;

namespace Dialogue;

/// <summary>
/// The dialogue facade: composes the machine over the model and drives it. After each request or
/// tick, a loop runs until everything settles, in this order:
/// 1. deliver the event outbox (the game's handlers run outside any step);
/// 2. do what those handlers asked for in the meantime (it is queued: safe reentry);
/// 3. if the conversation is still open and the cursor has to continue, run it (after some commands,
///    so the next part sees what the game did with them);
/// 4. if the cursor stopped at something that waits, tell the machine (StopReached).
/// It can be subclassed: Extend() adds states (priorities from DialogueIds.Extensions). The
/// machine is built on first use, not in the constructor, so that Extend() of a subclass
/// sees its own fields.
/// </summary>
public class DialogueFlow
{
    private StateMachine<DialogueModel> _machine;
    private readonly Queue<Func<SendResult>> _queued = new();
    private bool _busy;

    public DialogueFlow(DialogueModel model) => Model = model ?? throw new ArgumentNullException(nameof(model));

    public DialogueModel Model { get; }

    /// <summary>Each event of the conversation, in order (the Godot node turns them into signals).</summary>
    public event Action<DialogueEvent> Emitted;

    public OpenPolicy OpenPolicy
    {
        get => Model.OpenPolicy;
        init => Model.OpenPolicy = value;
    }

    public StateMachine<DialogueModel> Machine => _machine ??= Build();

    /// <summary>The active leaf state ("closed", "typing", "choosing"…).</summary>
    public string State => Machine.Current;

    public bool IsOpen => Model.IsOpen;

    public SendResult Open(DialogueGraph graph, string start = null) => Request(() => Machine.Send(new OpenRequested(graph, start)));

    public SendResult Advance() => Request(() => Machine.Send(new AdvancePressed()));

    public SendResult Choose(int index) => Request(() => Machine.Send(new ChoicePicked(index)));

    public SendResult Close(string reason = "closed") => Request(() => Machine.Send(new CloseRequested(reason)));

    public SendResult Resume(string name) => Request(() => Machine.Send(new Resumed(name)));

    public void Tick(double dt) => Request(() =>
    {
        Machine.Tick(dt);
        return SendResult.Handled;
    });

    /// <summary>The conversation as it stands, to save it (between requests, not from a handler).</summary>
    public DialogueSave Snapshot()
    {
        if (_busy)
            throw new InvalidOperationException("save a dialogue between requests, not from a handler");
        DialogueSave save = Model.Save();
        save.Machine = Machine.Snapshot();
        return save;
    }

    /// <summary>
    /// Resumes a saved conversation. `graphs` gives the graph by its id. The machine is composed
    /// again and starts in the saved state without Enter (nothing is emitted on load).
    /// </summary>
    public void Restore(DialogueSave save, Func<string, DialogueGraph> graphs)
    {
        if (_busy)
            throw new InvalidOperationException("restore a dialogue between requests, not from a handler");
        DialogueGraph graph = save.Graph == null ? null : graphs(save.Graph)
            ?? throw new InvalidOperationException($"no dialogue '{save.Graph}' to restore");
        _busy = true;
        try
        {
            if (Model.IsOpen)
            {
                Model.Finish("restored");           // the one that was open ends, and it is reported
                Settle();
            }
            Model.Restore(save, graph);
            StateMachine<DialogueModel> machine = DialogueComposition.Compose(Model);
            Extend(machine);
            machine.Start(save.Machine);
            _machine = machine;
            Model.Replay(machine.Current == DialogueIds.Choosing);
            Settle();
        }
        finally
        {
            _busy = false;
        }
    }

    /// <summary>Adds states to the default machine (a game inherits the flow). Empty.</summary>
    protected virtual void Extend(StateMachine<DialogueModel> machine)
    {
    }

    private StateMachine<DialogueModel> Build()
    {
        StateMachine<DialogueModel> machine = DialogueComposition.Compose(Model);
        Extend(machine);
        machine.Start();
        return machine;
    }

    private SendResult Request(Func<SendResult> send)
    {
        if (_busy)
        {
            _queued.Enqueue(send);                  // requested from a handler: after the delivery
            return SendResult.Queued;
        }
        _busy = true;
        try
        {
            SendResult result = send();
            Settle();
            return result;
        }
        finally
        {
            _busy = false;
        }
    }

    private void Settle()
    {
        for (int round = 0; round < Model.Tuning.MaxJumps; round++)
        {
            if (Model.HasOutbox)
            {
                foreach (DialogueEvent e in Model.TakeOutbox())
                    Emitted?.Invoke(e);
            }
            else if (_queued.Count > 0)
            {
                _queued.Dequeue()();
            }
            else if (Model.IsOpen && Model.NeedsRun)
            {
                Model.RunUntilStop();
            }
            else if (Model.TakeStop(out Stop stop))
            {
                Machine.Send(new StopReached(stop.Kind));
            }
            else
            {
                return;
            }
        }
        throw new DialogueRuntimeException("the dialogue flow did not settle (a handler keeps asking for more)");
    }
}
