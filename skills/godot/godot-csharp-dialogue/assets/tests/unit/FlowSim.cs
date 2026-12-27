using System.Collections.Generic;
using System.Linq;
using Dialogue;

namespace Dialogue.Tests;

/// <summary>A flow with its event log and a 1/60 s clock, for the tests.</summary>
public sealed class FlowSim
{
    public const double Frame = 1.0 / 60.0;
    public readonly List<DialogueEvent> Log = new();

    public FlowSim(DialogueFlow flow = null, VariableStore story = null, IVariables game = null, DialogueTuning tuning = null)
    {
        Story = story ?? new VariableStore(new Dictionary<string, object> { ["trust"] = 0, ["met"] = false });
        Model = flow?.Model ?? new DialogueModel(tuning ?? new DialogueTuning { CharsPerSecond = 60, Grace = 0 }, Story, game);
        Flow = flow ?? new DialogueFlow(Model);
        Flow.Emitted += Log.Add;
    }

    public VariableStore Story { get; }
    public DialogueModel Model { get; }
    public DialogueFlow Flow { get; }
    public string State => Flow.State;

    public void Run(double seconds)
    {
        for (int i = 0; i < (int)System.Math.Round(seconds / Frame); i++)
            Flow.Tick(Frame);
    }

    /// <summary>Ticks until the state is `state` (or fails after `limit` seconds).</summary>
    public void RunUntil(string state, double limit = 10.0)
    {
        for (double t = 0; t < limit; t += Frame)
        {
            if (State == state)
                return;
            Flow.Tick(Frame);
        }
        throw new Xunit.Sdk.XunitException($"never reached '{state}': in '{State}', log {Kinds()}");
    }

    public IEnumerable<T> Of<T>() where T : DialogueEvent => Log.OfType<T>();

    /// <summary>The events on one line, without the typing ones ("TextRevealed").</summary>
    public string Kinds() => string.Join(" ", Log.Where(e => e is not TextRevealed).Select(e => e.GetType().Name.Replace("Dialogue", "")));

    public List<string> Lines() => Of<LineStarted>().Select(l => l.Text.Display).ToList();
}
