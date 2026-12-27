// godot-csharp-dialogue core v1. Engine-free: never add `using Godot` to this folder.
using Fsm;

namespace Dialogue;

/// <summary>The ids of the dialogue states and their priorities (50-89 are left for the ones a game adds).</summary>
public static class DialogueIds
{
    public const string Closed = "closed";
    public const string Open = "open";
    public const string Holding = "holding";
    public const string Typing = "typing";
    public const string Shown = "shown";
    public const string Choosing = "choosing";

    public const int Close = 100;
    public const int End = 40;
    public const int ChoicesStop = 30;
    public const int ChoicesAfterLine = 22;
    public const int ShownAfterLine = 21;
    public const int Line = 20;
    public const int Hold = 10;
    /// <summary>The first free number for a game's states (up to 89).</summary>
    public const int Extensions = 50;
}

/// <summary>
/// The base of the dialogue states (template method). It routes the player's input to
/// OnAdvance and OnChoose, and applies in one place two rules that all of them share:
/// - the grace period: a press right after opening or showing choices is handled by doing
///   nothing (Stay), so that the key that opened the dialogue does not reach the world;
/// - a stop of the same kind as the active state's own stop restarts it (Takes), because its entry,
///   with the state already active, holds it and the event arrives here.
/// A state that a game adds inherits from it and gets both rules.
/// </summary>
public abstract class DialogueState : State<DialogueModel>,
    IHandles<AdvancePressed>, IHandles<ChoicePicked>, IHandles<StopReached>
{
    public Next Handle(in AdvancePressed e) => Ctx.InGrace ? Stay : OnAdvance();

    public Next Handle(in ChoicePicked e) => Ctx.InGrace ? Stay : OnChoose(e.Index);

    public Next Handle(in StopReached e) => Takes(e.Kind) ? Restart("next_" + Naming.Snake(e.Kind.ToString())) : Pass;

    /// <summary>Advance in this state. Pass: not its concern (the parent tries it).</summary>
    protected virtual Next OnAdvance() => Pass;

    protected virtual Next OnChoose(int index) => Pass;

    /// <summary>The stops that start this state over if another equal one arrives while in it.</summary>
    protected virtual bool Takes(StopKind kind) => false;

    // What a state can ask of the conversation (also the states of a game, from another assembly).

    /// <summary>Continues after the line (or ends, if it was the last).</summary>
    protected void Continue() => Ctx.Continue();

    /// <summary>Ends a wait or an `await` and continues.</summary>
    protected void ContinueAfterWait() => Ctx.ContinueAfterWait();

    protected void RevealAll() => Ctx.RevealAll();

    protected bool Choose(int index) => Ctx.Choose(index);
}

/// <summary>No conversation. Entered on close or on reaching an ending.</summary>
public sealed class ClosedState : DialogueState
{
    protected override void Entries(StateEntries<DialogueModel> enter)
    {
        enter.From(DialogueIds.Open).On<CloseRequested>().Priority(DialogueIds.Close).Because("close");
        enter.From(DialogueIds.Open).On<StopReached>((m, e) => e.Kind == StopKind.End).Priority(DialogueIds.End).Because("end");
    }
}

/// <summary>
/// An open conversation: the composite of all the others. On entry it starts it (the graph
/// comes in the event, so a refused Open does not touch the model); on exit, by any path, it
/// ends it and emits DialogueEnded with the reason. It counts the grace down on every tick.
/// </summary>
public sealed class OpenState : DialogueState, IHandles<OpenRequested>, IHandles<Resumed>
{
    protected override void Entries(StateEntries<DialogueModel> enter) =>
        enter.From(DialogueIds.Closed).On<OpenRequested>().Because("open");

    public override void Enter(in TransitionRecord t)
    {
        if (TryGetEvent(out OpenRequested open))
            Ctx.Begin(open.Graph, open.Start);
    }

    public override void Exit(in TransitionRecord t)
    {
        string reason = t.Kind == TransitionKind.Restart ? "replaced"
            : TryGetEvent(out CloseRequested close) ? close.Reason
            : Ctx.EndReason ?? "closed";
        Ctx.Finish(reason);
    }

    public override Next Tick(double dt)
    {
        Ctx.TickGrace(dt);
        return Stay;
    }

    /// <summary>Another conversation while this one is open: it replaces or refuses it, according to OpenPolicy.</summary>
    public Next Handle(in OpenRequested e) => Ctx.OpenPolicy == OpenPolicy.Replace ? Restart("replaced") : Pass;

    /// <summary>A Resume with no pending `await` is remembered for the `await` that arrives (HoldingState answers it if already waiting).</summary>
    public Next Handle(in Resumed e)
    {
        if (Ctx.AwaitName != null)
            return Pass;                        // another name is awaited: not for now
        Ctx.Latch(e.Name);
        return Stay;
    }
}

/// <summary>
/// Holding: a few seconds (wait), until the game resumes a name (await), or nothing (it is the
/// initial child of open while the cursor looks for the first stop).
/// </summary>
public sealed class HoldingState : DialogueState, IHandles<Resumed>
{
    protected override void Entries(StateEntries<DialogueModel> enter) =>
        enter.From(DialogueIds.Open).On<StopReached>((m, e) => e.Kind is StopKind.Wait or StopKind.Await)
            .Priority(DialogueIds.Hold).Because("hold");

    public override Next Tick(double dt)
    {
        if (Ctx.WaitSeconds > 0.0 && Lasted(Ctx.WaitSeconds))
            Ctx.ContinueAfterWait();
        return Stay;
    }

    public Next Handle(in Resumed e)
    {
        if (Ctx.AwaitName == null || Ctx.AwaitName != e.Name)
            return Pass;
        Ctx.ContinueAfterWait();
        return Stay;
    }

    protected override bool Takes(StopKind kind) => kind is StopKind.Wait or StopKind.Await;
}

/// <summary>Typing the line over time. Advance shows it whole (and does not move on to the next line in the same press).</summary>
public sealed class TypingState : DialogueState
{
    protected override void Entries(StateEntries<DialogueModel> enter) =>
        enter.From(DialogueIds.Open).On<StopReached>((m, e) => e.Kind == StopKind.Line)
            .Priority(DialogueIds.Line).Because("line");

    public override Next Tick(double dt)
    {
        Ctx.Reveal(dt);
        return Stay;
    }

    protected override Next OnAdvance()
    {
        Ctx.RevealAll();
        return Stay;
    }

    protected override bool Takes(StopKind kind) => kind == StopKind.Line;
}

/// <summary>The whole line, waiting for the player (or for auto mode).</summary>
public sealed class ShownState : DialogueState
{
    protected override void Entries(StateEntries<DialogueModel> enter) =>
        enter.From(DialogueIds.Typing).When(m => m.LineComplete && !m.LineHasChoices)
            .Priority(DialogueIds.ShownAfterLine).Because("shown");

    public override Next Tick(double dt)
    {
        if (Ctx.Settings.Auto && Lasted(Ctx.Tuning.AutoDelay))
            Ctx.Continue();
        return Stay;
    }

    protected override Next OnAdvance()
    {
        Ctx.Continue();
        return Stay;
    }
}

/// <summary>Choices in view. A choice that does not exist is not handled (Unhandled).</summary>
public sealed class ChoosingState : DialogueState
{
    protected override void Entries(StateEntries<DialogueModel> enter)
    {
        enter.From(DialogueIds.Typing).When(m => m.LineComplete && m.LineHasChoices)
            .Priority(DialogueIds.ChoicesAfterLine).Because("choices");
        enter.From(DialogueIds.Open).On<StopReached>((m, e) => e.Kind == StopKind.Choices)
            .Priority(DialogueIds.ChoicesStop).Because("choices");
    }

    public override void Enter(in TransitionRecord t) => Ctx.OfferChoices();

    protected override Next OnChoose(int index) => Ctx.Choose(index) ? Stay : Pass;

    protected override bool Takes(StopKind kind) => kind == StopKind.Choices;
}

/// <summary>The dialogue composition: the single list of its states (like PlayerStates).</summary>
public static class DialogueComposition
{
    public static StateMachine<DialogueModel> Compose(DialogueModel model, string name = "dialogue")
    {
        var machine = new StateMachine<DialogueModel>(name, model);
        machine.Add(DialogueIds.Closed, new ClosedState(), initial: true);
        machine.Add(DialogueIds.Open, new OpenState());
        machine.Add(DialogueIds.Holding, new HoldingState(), parent: DialogueIds.Open, initial: true);
        machine.Add(DialogueIds.Typing, new TypingState(), parent: DialogueIds.Open);
        machine.Add(DialogueIds.Shown, new ShownState(), parent: DialogueIds.Open);
        machine.Add(DialogueIds.Choosing, new ChoosingState(), parent: DialogueIds.Open);
        return machine;
    }
}
