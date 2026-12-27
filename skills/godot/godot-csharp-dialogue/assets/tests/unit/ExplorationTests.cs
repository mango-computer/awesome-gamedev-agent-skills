using System;
using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Fsm;
using Xunit;

namespace Dialogue.Tests;

/// <summary>
/// Every pair of actions in every situation, over sample conversations and over generated
/// conversations the validator accepts. At each step, the invariants: the state and the model tell
/// the same story; the grammar of the events (one end per start, nothing from a conversation that
/// already ended, choices only from what was offered, runes that do not go down); a command is
/// handled before the next line reads it; the machine has no loops or blocks; and from anywhere the
/// end can be reached. FSM_EXPLORE=full tries more seeds and pauses.
/// </summary>
public class ExplorationTests
{
    private static readonly bool Full = Environment.GetEnvironmentVariable("FSM_EXPLORE") == "full";

    // --- The conversations ----------------------------------------------------------------------

    private const string ShopJson = """
        { "start": "entrance", "nodes": {
          "entrance": { "branch": [ { "if": "met", "to": "shop" }, { "to": "intro" } ] },
          "intro": { "speaker": "cargo", "line": "I'm [b]Cargo[/b].[pause=0.2] 👍", "set": { "met": true }, "next": "shop" },
          "shop": { "speaker": "cargo", "line": "You have {scrap}. What'll it be?", "choices": [
            { "id": "buy", "text": "Upgrade (10)", "if": "scrap >= 10", "to": "bought", "do": ["buy:10"] },
            { "id": "gift", "text": "Gift", "to": "gift", "set": { "trust": "trust + 1" } },
            { "id": "stop", "text": "Cut", "to": "cut" },
            { "id": "bye", "text": "Bye", "to": "bye" } ] },
          "bought": { "speaker": "cargo", "line": "You have {scrap} left.", "next": "shop" },
          "gift": { "do": ["sound:gift"], "wait": 0.3, "next": "thanks" },
          "thanks": { "speaker": "cargo", "line": "[speed=0.5]Thanks![/speed]", "next": "menu" },
          "menu": { "choices": [ { "text": "Again", "to": "shop" }, { "text": "Door", "to": "door" } ] },
          "door": { "await": "door", "next": "shop" },
          "cut": { "do": ["close_now"], "next": "bye" },
          "bye": { "speaker": "cargo", "line": "Come back!", "end": true } } }
        """;

    private static readonly DialogueGraph Other = new GraphBuilder("other", "a")
        .Node("a", n => n.Says("chispa", "Another conversation.").Next("b"))
        .Node("b", n => n.Choice("Yes", "c").Choice("No", "c"))
        .Node("c", n => n.Says("chispa", "The end.").End())
        .Build();

    private static readonly string[] Actions =
    {
        "advance", "choose0", "choose1", "choose2", "choose3", "choose9", "tick", "tick_long",
        "close", "open_same", "open_other", "resume_door", "resume_bad", "toggle_auto", "toggle_instant",
    };

    // --- A world: the flow, the fake game and the checker ------------------------------------------

    private sealed class World
    {
        public readonly Dictionary<string, object> Game = new() { ["scrap"] = 35 };
        public readonly FlowSim Sim;
        public readonly DialogueGraph Graph;
        public readonly List<string> Broken = new();
        private readonly Dictionary<int, int> _started = new(), _ended = new();
        private int _lastVisible;
        private string _lastLine;
        private IReadOnlyList<OfferedChoice> _offered = Array.Empty<OfferedChoice>();
        private bool _chainOnEnd;
        private bool _cutAsked;

        public World(DialogueGraph graph, double grace, bool chainOnEnd = false)
        {
            Graph = graph;
            _chainOnEnd = chainOnEnd;
            Sim = new FlowSim(game: new FuncVariables(name => Game.TryGetValue(name, out object v) ? v : null),
                tuning: new DialogueTuning { CharsPerSecond = 30, Grace = grace, SentencePause = 0.1, AutoDelay = 0.3 });
            // The game: buys (deducts), cuts the conversation from a command, and sometimes opens another when it ends.
            Sim.Flow.Emitted += e =>
            {
                if (e is CommandIssued { Name: "buy" } buy)
                    Game["scrap"] = Convert.ToInt32(Game["scrap"]) - int.Parse(buy.Argument);
                if (e is CommandIssued { Name: "close_now" })
                    Sim.Flow.Close("cut");
                if (e is DialogueEnded && _chainOnEnd)
                {
                    _chainOnEnd = false;
                    Sim.Flow.Open(Other);
                }
            };
            Sim.Flow.Emitted += Check;
        }

        public void Do(string action)
        {
            switch (action)
            {
                case "advance": Sim.Flow.Advance(); break;
                case "choose9": Sim.Flow.Choose(9); break;
                case "tick": Sim.Flow.Tick(FlowSim.Frame); break;
                case "tick_long": Sim.Run(0.4); break;
                case "close": Sim.Flow.Close("player"); break;
                case "open_same": Sim.Flow.Open(Graph); break;
                case "open_other": Sim.Flow.Open(Other); break;
                case "resume_door": Sim.Flow.Resume("door"); break;
                case "resume_bad": Sim.Flow.Resume("nope"); break;
                case "toggle_auto": Sim.Model.Settings.Auto = !Sim.Model.Settings.Auto; break;
                case "toggle_instant": Sim.Model.Settings.InstantText = !Sim.Model.Settings.InstantText; break;
                default: Sim.Flow.Choose(action[^1] - '0'); break;
            }
            CheckState(action);
        }

        // The grammar of the events, one by one.
        private void Check(DialogueEvent e)
        {
            if (_ended.ContainsKey(e.Serial) && e is not DialogueEnded)
                Break($"{e.GetType().Name} after the end of conversation {e.Serial}");
            switch (e)
            {
                case DialogueStarted s:
                    if (!_started.TryAdd(s.Serial, 1))
                        Break($"conversation {s.Serial} started twice");
                    break;
                case DialogueEnded end:
                    if (!_started.ContainsKey(end.Serial) || !_ended.TryAdd(end.Serial, 1))
                        Break($"conversation {end.Serial} ended twice or without a start");
                    _cutAsked = false;
                    break;
                case CommandIssued { Name: "close_now" }:
                    _cutAsked = true;
                    break;
                case LineStarted when _cutAsked:
                    Break("a line started after a command asked to close: the close came too late");
                    break;
                case LineStarted line:
                    _lastVisible = 0;
                    _lastLine = line.Text.Display;
                    if (line.Node == "bought" && line.Text.Display != $"You have {Game["scrap"]} left.")
                        Break($"the line read {line.Text.Display} before the command was handled (scrap {Game["scrap"]})");
                    break;
                case TextRevealed r:
                    if (r.Visible < _lastVisible)
                        Break($"the text went back from {_lastVisible} to {r.Visible}");
                    _lastVisible = r.Visible;
                    break;
                case ChoicesOffered offered:
                    if (offered.Choices.Count == 0)
                        Break("offered no choices");
                    _offered = offered.Choices;
                    break;
                case ChoiceMade made:
                    if (made.Index >= _offered.Count || _offered[made.Index].Id != made.Id)
                        Break($"chose {made.Index}:{made.Id}, which was not offered");
                    _offered = Array.Empty<OfferedChoice>();
                    break;
            }
        }

        // The state and the model tell the same story; the machine has no loops or blocks.
        public void CheckState(string after)
        {
            DialogueModel m = Sim.Model;
            string state = Sim.State;
            bool ok = state switch
            {
                "closed" => !m.IsOpen,
                "typing" => m.IsOpen && m.Line != null,
                "shown" => m.IsOpen && m.LineComplete && !m.LineHasChoices,
                "choosing" => m.IsOpen && m.Choices.Count > 0,
                "holding" => m.IsOpen && (m.WaitSeconds > 0.0 || m.AwaitName != null),
                _ => false,
            };
            if (!ok)
                Break($"after {after}: state {state} but open={m.IsOpen} line={m.Line != null} complete={m.LineComplete} choices={m.Choices.Count} wait={m.WaitSeconds} await={m.AwaitName}");
            if (m.Line != null && (m.Visible < 0 || m.Visible > m.Line.Length))
                Break($"visible {m.Visible} of {m.Line.Length}");
            if (m.IsOpen && m.NeedsRun)
                Break($"after {after}: the flow settled with the cursor still to run");
            foreach (TransitionRecord r in Sim.Flow.Machine.Log.Records)
                if (r.Kind is TransitionKind.LoopAborted or TransitionKind.Blocked)
                    Break($"machine: {r.Kind} {r.From}>{r.To} ({r.Cause})");
            Sim.Flow.Machine.Log.Clear();
            if (m.LastError != null)
                Break($"error: {m.LastError}");
        }

        /// <summary>From here, a player who advances, picks the first choice and opens the door reaches the end.</summary>
        public void CheckEnds()
        {
            for (int i = 0; i < 4000 && Sim.State != "closed"; i++)
            {
                switch (i % 4)
                {
                    case 0: Sim.Flow.Advance(); break;
                    // The choice that leaves: in the shop, the last one ("Bye"); in the generated ones, the first (it always advances).
                    case 1: Sim.Flow.Choose(Graph.Id == "generated" ? 0 : Sim.Model.Choices.Count - 1); break;
                    case 2: Sim.Flow.Resume(Sim.Model.AwaitName ?? "door"); break;
                    default: Sim.Run(0.2); break;
                }
                CheckState("finishing");
            }
            if (Sim.State != "closed")
                Break($"never reached the end (stuck in {Sim.State} at {Sim.Model.NodeId})");
        }

        private void Break(string rule)
        {
            if (Broken.Count < 20)
                Broken.Add(rule);
        }
    }

    // --- The situations: recipes to reach each place ----------------------------------------------

    private static IEnumerable<(string Name, Func<World> Make)> Situations(DialogueGraph graph)
    {
        World Open(double grace = 0.0, bool chain = false)
        {
            var w = new World(graph, grace, chain);
            w.Sim.Flow.Open(graph);
            return w;
        }

        World Until(World w, Func<World, bool> reached, int steps = 400)
        {
            for (int i = 0; i < steps && !reached(w); i++)
                w.Do(i % 2 == 0 ? "tick" : "advance");
            return w;
        }

        yield return ("closed", () => new World(graph, 0.0));
        yield return ("just_opened", () => Open());
        yield return ("in_grace", () => Open(0.3));
        yield return ("mid_typing", () => { World w = Open(); w.Do("tick"); w.Do("tick"); return w; });
        yield return ("shown", () => Until(Open(), w => w.Sim.State == "shown"));
        yield return ("choosing", () => Until(Open(), w => w.Sim.State == "choosing"));
        yield return ("holding", () => { World w = Until(Open(), x => x.Sim.State == "choosing"); w.Do("choose1"); return w; });
        yield return ("ended_chain", () => { World w = Open(0.0, chain: true); w.Do("close"); return w; });
        yield return ("auto_instant", () => { World w = Open(); w.Do("toggle_auto"); w.Do("toggle_instant"); return w; });
    }

    private static readonly int[] Pauses = { 0, 1, 10, 40 };

    private static List<string> Explore(DialogueGraph graph, int[] pauses)
    {
        var broken = new List<string>();
        foreach (var (name, make) in Situations(graph))
            foreach (string first in Actions)
                foreach (string second in Actions)
                    foreach (int pause in pauses)
                    {
                        World w = make();
                        w.Do(first);
                        for (int i = 0; i < pause; i++)
                            w.Do("tick");
                        w.Do(second);
                        w.CheckEnds();
                        broken.AddRange(w.Broken.Select(b => $"{graph.Id}/{name}: {first}, {pause} ticks, {second}: {b}"));
                        if (broken.Count > 20)
                            return broken;
                    }
        return broken;
    }

    [Fact]
    public void EveryPairOfActionsInEverySituationOfTheShop()
    {
        DialogueGraph shop = DialogueJson.Parse(ShopJson, "shop");
        Assert.DoesNotContain(GraphValidator.Validate(shop), i => i.Severity == Severity.Error);
        List<string> broken = Explore(shop, Full ? Pauses : new[] { 0, 10 });
        Assert.True(broken.Count == 0, string.Join("\n", broken.Take(20)));
    }

    // --- Generated conversations ----------------------------------------------------------------------

    /// <summary>A random conversation that the validator accepts and that can always end.</summary>
    public static DialogueGraph Generate(Random rng)
    {
        int count = rng.Next(4, 14);
        var builder = new GraphBuilder("generated", "n0");
        string Id(int i) => "n" + i;
        // Each node jumps forward (or to the end); the ones that stop the player may jump back.
        for (int i = 0; i < count; i++)
        {
            int index = i;
            string Forward() => Id(rng.Next(index + 1, count + 1) is int to && to >= count ? count : to);
            string AnyBack() => Id(rng.Next(0, index + 1));
            int kind = index == count - 1 ? 0 : rng.Next(0, 7);
            builder.Node(Id(index), n =>
            {
                if (rng.Next(4) == 0)
                    n.Set("trust", "trust + 1");
                if (rng.Next(5) == 0)
                    n.Do("sound:" + index);
                switch (kind)
                {
                    case 0: n.Says("x", $"Line {index}.").Next(Forward()); break;
                    case 1: n.Says("x", $"And now {{trust}}?").Choice("Go on", Forward()).Choice("Back", AnyBack()).Choice("If you trust", Forward(), @if: "trust > 1"); break;
                    case 2: n.Choice("A", Forward()).Choice("B", AnyBack()); break;
                    case 3: n.Branch(Forward(), @if: "trust > 2").Branch(Forward()); break;
                    case 4: n.Wait(0.1 * rng.Next(1, 4)).Next(Forward()); break;
                    case 5: n.Await("door").Next(Forward()); break;
                    default: n.Next(Forward()); break;
                }
            });
        }
        builder.Node(Id(count), n => n.Says("x", "The end.").End());
        return builder.Build();
    }

    [Fact]
    public void GeneratedConversationsKeepTheRulesToo()
    {
        int seeds = Full ? 200 : 25;
        var broken = new List<string>();
        for (int seed = 1; seed <= seeds && broken.Count == 0; seed++)
        {
            DialogueGraph graph = Generate(new Random(seed));
            var errors = GraphValidator.Validate(graph).Where(i => i.Severity == Severity.Error).ToList();
            Assert.True(errors.Count == 0, $"seed {seed}: the generator made an invalid graph: {string.Join("; ", errors)}");
            broken.AddRange(Explore(graph, Full ? Pauses : new[] { 0 }).Select(b => $"seed {seed}: {b}"));
        }
        Assert.True(broken.Count == 0, string.Join("\n", broken.Take(20)));
    }
}
