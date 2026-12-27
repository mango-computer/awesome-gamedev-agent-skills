using System.Collections.Generic;
using System.Linq;
using Dialogue;
using Fsm;
using Xunit;

namespace Dialogue.Tests;

/// <summary>
/// The machine specialized by inheritance: a game inherits the flow and adds states in Extend();
/// its states inherit from DialogueState and get the grace and the restart without writing them.
/// </summary>
public class ExtensionTests
{
    /// <summary>A haggle: the `await: "haggle"` node enters here; each press lowers the price until it accepts.</summary>
    public sealed class HaggleState : DialogueState
    {
        public const string Name = "haggling";

        public int Offers { get; private set; }

        protected override void Entries(StateEntries<DialogueModel> enter) =>
            enter.From(DialogueIds.Open).On<StopReached>((m, e) => e.Kind == StopKind.Await && m.AwaitName == "haggle")
                .Priority(DialogueIds.Extensions + 5).Because("haggle");

        public override void Enter(in TransitionRecord t) => Offers = 0;

        protected override Next OnAdvance()
        {
            if (++Offers == 3)
                ContinueAfterWait();               // accepts on the third
            return Stay;
        }

        protected override bool Takes(StopKind kind) => kind == StopKind.Await;
    }

    public sealed class ShopFlow : DialogueFlow
    {
        public ShopFlow(DialogueModel model) : base(model) { }

        protected override void Extend(StateMachine<DialogueModel> machine) =>
            machine.Add(HaggleState.Name, new HaggleState(), parent: DialogueIds.Open);
    }

    private static DialogueGraph Haggle() => new GraphBuilder("haggle", "a")
        .Node("a", n => n.Await("haggle").Next("b"))
        .Node("b", n => n.Says("cargo", "Deal done.").End())
        .Build();

    [Fact]
    public void AGameAddsAStateWithoutTouchingTheComponent()
    {
        var sim = new FlowSim(new ShopFlow(new DialogueModel(new DialogueTuning { Grace = 0 }, new VariableStore())));
        sim.Flow.Open(Haggle());
        Assert.Equal(HaggleState.Name, sim.State);
        sim.Flow.Advance();
        sim.Flow.Advance();
        Assert.Equal(HaggleState.Name, sim.State);
        sim.Flow.Advance();
        Assert.Equal(("typing", "Deal done."), (sim.State, sim.Lines()[^1]));
        // Another await, not its own, still goes to holding.
        sim.Flow.Open(new GraphBuilder("other", "a").Node("a", n => n.Await("door").Next("b")).Node("b", n => n.End()).Build());
        Assert.Equal("holding", sim.State);
    }

    [Fact]
    public void TheGameStateGetsTheGraceForFree()
    {
        var sim = new FlowSim(new ShopFlow(new DialogueModel(new DialogueTuning { Grace = 0.3 }, new VariableStore())));
        sim.Flow.Open(Haggle());
        Assert.Equal(SendResult.Handled, sim.Flow.Advance());       // swallowed by the grace
        Assert.Equal(0, sim.Flow.Machine.Get<HaggleState>(HaggleState.Name).Offers);
    }

    [Fact]
    public void TheCompositionHasNoTiesNoUnreachableStatesEvenExtended()
    {
        foreach (DialogueFlow flow in new[] {
            new DialogueFlow(new DialogueModel(null, null)),
            new ShopFlow(new DialogueModel(null, null)) })
        {
            MachineDescription description = flow.Machine.Describe();
            Assert.Empty(description.Ties);
            Assert.Empty(description.Unreachable);
            Assert.Empty(description.UnknownIds);
        }
        Assert.Contains("haggling", new ShopFlow(new DialogueModel(null, null)).Machine.Describe().States.Select(s => s.Split('/')[^1]));
    }
}
