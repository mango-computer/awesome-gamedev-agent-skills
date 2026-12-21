// godot-csharp-state-machines core v1: the core's own xUnit suite. Copy it to tests/Unit/ next
// to Fsm.Unit.csproj and keep it green when you change anything in fsm/core/. Engine-free.
using System;
using System.Collections.Generic;
using System.Linq;
using Xunit;

namespace Fsm.Tests;

/// <summary>The context of the test machine: records every hook in order and scripts the states.</summary>
public sealed class Probe
{
    public readonly List<string> Calls = new();
    public readonly List<string> Ticks = new();
    public readonly Dictionary<string, string> Plan = new();   // state id -> what its next Tick() returns
    public IStateMachine Machine;
    public bool Allow = true;
    public bool AllowToo = true;
    public bool Dying;
    public bool Stunned;
    public string Seen;
    public Action<string> OnEnter;

    public string Hooks => string.Join(", ", Calls);
}

public readonly record struct Poke(string At, string Command);

public readonly record struct Hurt(int Damage);

public readonly record struct Respawned;

/// <summary>Records its hooks; Tick() follows Probe.Plan; Handle(Poke) obeys pokes addressed to it.</summary>
public abstract class Scripted : State<Probe>, IHandles<Poke>
{
    private static readonly Dictionary<string, Func<Next>> Commands = new()
    {
        ["to:a"] = () => To<AState>(), ["to:b"] = () => To<BState>(), ["to:c"] = () => To<CState>(),
        ["to:c1"] = () => To<C1State>(), ["to:c2"] = () => To<C2State>(), ["to:c21"] = () => To<C21State>(),
        ["to:c22"] = () => To<C22State>(), ["to:d"] = () => To<DState>(), ["to:d2"] = () => To<D2State>(),
        ["to:p"] = () => To<PState>(), ["to:q2"] = () => To<Q2State>(), ["to:dead"] = () => To<DeadState>(),
        ["push:p"] = () => Push<PState>(), ["push:q"] = () => Push<QState>(), ["push:d2"] = () => Push<D2State>(),
        ["push:a"] = () => Push<AState>(), ["push:c"] = () => Push<CState>(), ["push:c1"] = () => Push<C1State>(),
        ["restart"] = Restart, ["pop"] = Pop, ["stay"] = () => Stay, ["pass"] = () => Pass,
    };

    public override void Enter(in TransitionRecord t)
    {
        Ctx.Calls.Add("enter " + Id);
        Ctx.OnEnter?.Invoke(Id);
    }

    public override void Exit(in TransitionRecord t) => Ctx.Calls.Add("exit " + Id);

    public override void Suspend() => Ctx.Calls.Add("suspend " + Id);

    public override void Resume() => Ctx.Calls.Add("resume " + Id);

    public override Next Tick(double dt)
    {
        Ctx.Ticks.Add(Id);
        return Ctx.Plan.Remove(Id, out string command) ? Commands[command]() : Stay;
    }

    public Next Handle(in Poke e) => e.At == Id ? Commands[e.Command]() : Pass;
}

public sealed class AState : Scripted { }
public sealed class BState : Scripted { }
public sealed class CState : Scripted { }
public sealed class C1State : Scripted { }
public sealed class C2State : Scripted { }
public sealed class C21State : Scripted { }
public sealed class C22State : Scripted { }
public sealed class DState : Scripted { }
public sealed class D1State : Scripted { }
public sealed class D2State : Scripted { }
public sealed class PState : Scripted { }
public sealed class QState : Scripted { }
public sealed class Q1State : Scripted { }
public sealed class Q2State : Scripted { }

public sealed class HurtState : Scripted
{
    public override void Enter(in TransitionRecord t)
    {
        base.Enter(in t);
        Ctx.Seen = TryGetEvent(out Hurt hit) ? $"damage {hit.Damage}" : "no event";
    }
}

public sealed class DeadState : Scripted, IHandles<Respawned>
{
    public Next Handle(in Respawned e) => To<AState>();
}

public sealed class ChargeWindupState : Scripted { }

public sealed class RenamedState : Scripted
{
    public override string Id => "old_name";
}

public class FsmCoreTests
{
    // a, b, c{c1, c2{c21, c22}}, d{d1, d2}, p, q{q1, q2}, hurt, dead
    private static StateMachineBuilder<Probe> Tree() => new StateMachineBuilder<Probe>("test")
        .Add<AState>()
        .Add<BState>()
        .Add<CState>(c => c
            .Add<C1State>()
            .Add<C2State>(c2 => c2.Add<C21State>().Add<C22State>().Initial<C21State>())
            .Initial<C1State>())
        .Add<DState>(d => d.Add<D1State>().Add<D2State>().Initial<D1State>())
        .Add<PState>()
        .Add<QState>(q => q.Add<Q1State>().Add<Q2State>().Initial<Q1State>())
        .Add<HurtState>()
        .Add<DeadState>()
        .Initial<AState>();

    private static (StateMachine<Probe> M, Probe P) Run(StateMachineBuilder<Probe> builder = null, string at = null)
    {
        var probe = new Probe();
        StateMachine<Probe> machine = (builder ?? Tree()).Build(probe);
        probe.Machine = machine;
        machine.Start();
        if (at != null)
            machine.Send(new Poke(machine.Current, "to:" + at));
        probe.Calls.Clear();
        probe.Ticks.Clear();
        machine.Log.Clear();
        return (machine, probe);
    }

    private static SendResult Go(StateMachine<Probe> m, string command) => m.Send(new Poke(m.Current, command));

    // --- Building --------------------------------------------------------------------------

    [Fact]
    public void BuildReportsEveryProblemAtOnce()
    {
        var builder = new StateMachineBuilder<Probe>("broken")
            .Add<AState>()
            .Add<AState>()
            .Add<CState>(c => c.Add<C1State>())
            .AnyState<DeadState>(p => p.Dying, "hp_zero")
            .Guard<PState>(p => true, "")
            .Trigger<Respawned>("respawn")
            .Trigger<Respawned>("respawn");
        var error = Assert.Throws<FsmConfigException>(() => builder.Build(new Probe()));
        Assert.Equal(7, error.Errors.Count);
        Assert.Contains("AState is added twice", error.Errors);
        Assert.Contains("CState has no Initial<T>()", error.Errors);
        Assert.Contains("the top level has no Initial<T>()", error.Errors);
        Assert.Contains("AnyState<DeadState>: DeadState is not added to this machine", error.Errors);
        Assert.Contains("Guard<PState>: PState is not added to this machine", error.Errors);
        Assert.Contains("Guard<PState> reason is empty", error.Errors);
        Assert.Contains("Trigger \"respawn\" is declared twice", error.Errors);
    }

    [Fact]
    public void AFactoryMustReturnANewStateEachBuild()
    {
        var shared = new AState();
        var builder = new StateMachineBuilder<Probe>("shared").Add(() => shared).Initial<AState>();
        builder.Build(new Probe());
        var error = Assert.Throws<FsmConfigException>(() => builder.Build(new Probe()));
        Assert.Contains("already belongs to machine 'shared'", error.Message);
    }

    [Fact]
    public void OneDefinitionBuildsIndependentMachines()
    {
        StateMachineBuilder<Probe> definition = Tree();
        var (first, _) = Run(definition);
        var (second, _) = Run(definition);
        Go(first, "to:b");
        Assert.Equal("b", first.Current);
        Assert.Equal("a", second.Current);
        Assert.NotSame(first.Get<AState>(), second.Get<AState>());
    }

    [Fact]
    public void IdsComeFromClassNamesAndCanBeFrozen()
    {
        var machine = new StateMachineBuilder<Probe>("ids")
            .Add<ChargeWindupState>().Add<RenamedState>().Initial<ChargeWindupState>().Build(new Probe());
        machine.Start();
        Assert.Equal("charge_windup", machine.Current);
        Assert.Equal("old_name", machine.Get<RenamedState>().Id);
    }

    // --- Entering and leaving ---------------------------------------------------------------

    [Fact]
    public void StartEntersTheInitialChainOutermostFirst()
    {
        var probe = new Probe();
        StateMachine<Probe> machine = Tree().Initial<CState>().Build(probe);
        machine.Start();
        Assert.Equal("enter c, enter c1", probe.Hooks);
        Assert.Equal("c1", machine.Current);
        Assert.Equal("c/c1", machine.CurrentPath);
        Assert.True(machine.Log.TryGetLast(out TransitionRecord start));
        Assert.Equal(new TransitionRecord(1, 0.0, "", "c1", TransitionKind.Start, "start", 0), start);
    }

    [Fact]
    public void ATransitionExitsInnermostFirstUpToTheCommonAncestor()
    {
        var (m, p) = Run(at: "c21");
        Go(m, "to:c1");
        Assert.Equal("exit c21, exit c2, enter c1", p.Hooks);   // c stays active
        Assert.Equal("c/c1", m.CurrentPath);
    }

    [Fact]
    public void ATransitionAcrossCompositesEntersTheTargetsInitialChild()
    {
        var (m, p) = Run(at: "c1");
        Go(m, "to:d");
        Assert.Equal("exit c1, exit c, enter d, enter d1", p.Hooks);
        Assert.Equal("d/d1", m.CurrentPath);
    }

    [Fact]
    public void ToTheCurrentStateChangesNothingButRestartReenters()
    {
        var (m, p) = Run(at: "b");
        Assert.Equal(SendResult.Handled, Go(m, "to:b"));
        Assert.Equal("", p.Hooks);
        Assert.Equal(SendResult.Transitioned, Go(m, "restart"));
        Assert.Equal("exit b, enter b", p.Hooks);
        Assert.Equal(TransitionKind.Restart, m.Log[m.Log.Count - 1].Kind);
    }

    [Fact]
    public void ToAParentExitsAndEntersItAgain()
    {
        var (m, p) = Run(at: "c22");
        m.Send(new Poke("c22", "to:c2"));
        Assert.Equal("exit c22, exit c2, enter c2, enter c21", p.Hooks);
    }

    // --- Tick ------------------------------------------------------------------------------

    [Fact]
    public void ParentsTickFirstAndCanPreemptTheirChildren()
    {
        var (m, p) = Run(at: "c1");
        m.Tick(0.1);
        Assert.Equal(new[] { "c", "c1" }, p.Ticks);
        p.Ticks.Clear();
        p.Plan["c"] = "to:a";
        m.Tick(0.1);
        Assert.Equal(new[] { "c" }, p.Ticks);
        Assert.Equal("a", m.Current);
    }

    [Fact]
    public void OneTickMakesOneDecision()
    {
        var (m, p) = Run();
        p.Plan["a"] = "to:b";
        p.Plan["b"] = "to:a";
        m.Tick(0.1);
        Assert.Equal("b", m.Current);                 // b was entered but did not tick yet
        Assert.Equal(new[] { "a" }, p.Ticks);
        m.Tick(0.1);
        Assert.Equal("a", m.Current);
    }

    [Fact]
    public void TickAdvancesTimeAndRecordsWholeMilliseconds()
    {
        var (m, p) = Run(at: "c21");
        for (int i = 0; i < 3; i++)
            m.Tick(0.1);
        Assert.Equal(0.3, m.Get<C21State>().TimeInState, 6);
        Assert.Equal(0.3, m.Get<CState>().TimeInState, 6);
        Go(m, "to:c22");
        Assert.True(m.Log.TryGetLast(out TransitionRecord change));
        Assert.Equal(300, change.InStateMs);
        Assert.Equal(0.3, change.At, 6);
        Assert.Equal(0.0, m.Get<C22State>().TimeInState);
        Assert.Equal(0.3, m.Get<C2State>().TimeInState, 6);   // the parent was not left
    }

    [Fact]
    public void ABlockedTransitionLetsTheChildrenTick()
    {
        var (m, p) = Run(Tree().Guard<AState>(probe => probe.Allow, "closed"), at: "c1");
        p.Allow = false;
        p.Plan["c"] = "to:a";
        m.Tick(0.1);
        Assert.Equal(new[] { "c", "c1" }, p.Ticks);
        Assert.Equal("c1", m.Current);
    }

    [Fact]
    public void TickFromAHookThrows()
    {
        var (m, p) = Run();
        p.OnEnter = _ => m.Tick(0.1);
        Assert.Throws<InvalidOperationException>(() => Go(m, "to:b"));
        p.OnEnter = null;
        Assert.Equal(SendResult.Transitioned, Go(m, "to:a"));   // the machine still works
    }

    // --- Events ----------------------------------------------------------------------------

    [Fact]
    public void EventsBubbleFromTheInnermostState()
    {
        var (m, p) = Run(at: "c21");
        Assert.Equal(SendResult.Transitioned, m.Send(new Poke("c", "to:b")));   // c21 and c2 pass
        Assert.Equal("b", m.Current);
        m.Send(new Poke("b", "to:c21"));
        Assert.Equal(SendResult.Handled, m.Send(new Poke("c21", "stay")));    // handled, no change
    }

    [Fact]
    public void AnUnhandledEventIsCountedNotThrown()
    {
        var (m, _) = Run();
        Assert.Equal(SendResult.Unhandled, m.Send(new Hurt(1)));
        Assert.Equal(SendResult.Unhandled, m.Send(new Poke("nobody", "to:b")));
        Assert.Equal(1, m.Metrics.Unhandled["hurt"]);
        Assert.Equal(1, m.Metrics.Unhandled["poke"]);
    }

    [Fact]
    public void AnyStateOnRunsBeforeTheActiveStatesSeeTheEvent()
    {
        var (m, p) = Run(Tree().AnyStateOn<Poke, DeadState>("poked", (probe, e) => e.Command == "kill"), at: "c1");
        Assert.Equal(SendResult.Handled, m.Send(new Poke("c1", "stay")));
        Assert.Equal(SendResult.Transitioned, m.Send(new Poke("c1", "kill")));
        Assert.Equal("dead", m.Current);
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal("poked", record.Cause);
    }

    [Fact]
    public void EnterCanReadTheEventThatCausedTheTransition()
    {
        var (m, p) = Run(Tree().AnyStateOn<Hurt, HurtState>("hit", (probe, e) => e.Damage > 0));
        Assert.Equal(SendResult.Unhandled, m.Send(new Hurt(0)));
        m.Send(new Hurt(2));
        Assert.Equal("damage 2", p.Seen);
        Go(m, "to:a");
        Go(m, "to:p");
        p.Seen = null;
        m.Send(new Poke("p", "to:a"));
        Assert.Null(p.Seen);
    }

    [Fact]
    public void FireSendsARegisteredTriggerByName()
    {
        var (m, _) = Run(Tree().Trigger<Respawned>("respawn"), at: "dead");
        Assert.Equal(SendResult.Unhandled, m.Fire("respwan"));
        Assert.Equal(1, m.Metrics.Unhandled["trigger:respwan"]);
        Assert.Equal(SendResult.Transitioned, m.Fire("respawn"));
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal(("dead", "a", "respawn"), (record.From, record.To, record.Cause));
    }

    [Fact]
    public void AStoppedMachineIgnoresEverything()
    {
        var (m, _) = Run();
        m.Stop();
        Assert.Equal(SendResult.Ignored, Go(m, "to:b"));
        m.Tick(0.1);
        Assert.Equal("", m.Current);
    }

    // --- Run to completion -----------------------------------------------------------------

    [Fact]
    public void SendingFromEnterIsQueuedUntilTheStepFinishes()
    {
        var (m, p) = Run();
        var seen = new List<string>();
        m.Transitioned += r => seen.Add($"{r.From}>{r.To}");
        SendResult inner = SendResult.Ignored;
        p.OnEnter = id =>
        {
            if (id == "b")
                inner = m.Send(new Poke("b", "to:c1"));
        };
        Go(m, "to:b");
        Assert.Equal(SendResult.Queued, inner);
        Assert.Equal("exit a, enter b, exit b, enter c, enter c1", p.Hooks);
        Assert.Equal(new[] { "a>b", "b>c1" }, seen);   // every hop is reported, in order
    }

    [Fact]
    public void ListenersSeeTheNewStateAndTheirSendsRunAfterThem()
    {
        var (m, p) = Run();
        var seen = new List<string>();
        m.Transitioned += r =>
        {
            seen.Add($"{r.To}:{m.Current}");
            if (r.To == "b")
                m.Send(new Poke("b", "to:p"));
        };
        Go(m, "to:b");
        Assert.Equal(new[] { "b:b", "p:p" }, seen);
    }

    [Fact]
    public void StopAndStartFromAListenerAreQueued()
    {
        var (m, p) = Run();
        m.Transitioned += r =>
        {
            if (r.To == "b")
            {
                m.Stop();
                m.Start();
            }
        };
        Go(m, "to:b");
        Assert.Equal("exit a, enter b, exit b, enter a", p.Hooks);
        Assert.True(m.Running);
    }

    [Fact]
    public void ALoopIsCutAndTheMachineStaysUsable()
    {
        var (m, _) = Run(Tree().Limits(maxChain: 5));
        void Flip(TransitionRecord r)
        {
            if (r.Kind == TransitionKind.Change)
                Go(m, m.Current == "a" ? "to:b" : "to:a");
        }
        m.Transitioned += Flip;
        Go(m, "to:b");
        Assert.Equal(1, m.Metrics.Loops);
        Assert.Equal(5, m.Log.Records.Count(r => r.Kind == TransitionKind.Change));
        Assert.Equal(TransitionKind.LoopAborted, m.Log[m.Log.Count - 1].Kind);
        m.Transitioned -= Flip;
        Assert.Equal(SendResult.Transitioned, Go(m, "to:p"));
    }

    [Fact]
    public void AnExceptionInAHookPropagatesAndLeavesTheNewStateActive()
    {
        var (m, p) = Run();
        p.OnEnter = id => throw new InvalidOperationException("boom in " + id);
        var error = Assert.Throws<InvalidOperationException>(() => Go(m, "to:b"));
        Assert.Equal("boom in b", error.Message);
        Assert.Equal("b", m.Current);                    // no rollback
        p.OnEnter = null;
        Assert.Equal(SendResult.Transitioned, Go(m, "to:a"));
    }

    // --- Guards and any-state rules ----------------------------------------------------------

    [Fact]
    public void AGuardRefusesTheTransitionAndSaysWhy()
    {
        var (m, p) = Run(Tree().Guard<BState>(probe => probe.Allow, "cooldown"));
        var observer = new Recorder();
        m.Observe(observer);
        p.Allow = false;
        Assert.Equal(SendResult.Blocked, Go(m, "to:b"));
        Assert.Equal("a", m.Current);
        Assert.Equal("", p.Hooks);
        Assert.Equal("transition a>b Blocked cooldown", string.Join(" | ", observer.Lines));
        Assert.Equal(1, m.Metrics.Blocked["cooldown"]);
        p.Allow = true;
        Assert.Equal(SendResult.Transitioned, Go(m, "to:b"));
    }

    [Fact]
    public void EveryGuardMustAllowAndTheFirstRefusalIsReported()
    {
        var (m, p) = Run(Tree().Guard<BState>(probe => probe.Allow, "first").Guard<BState>(probe => probe.AllowToo, "second"));
        p.AllowToo = false;
        Go(m, "to:b");
        p.Allow = false;
        Go(m, "to:b");
        Assert.Equal(1, m.Metrics.Blocked["second"]);
        Assert.Equal(1, m.Metrics.Blocked["first"]);
    }

    [Fact]
    public void GuardsAlsoApplyToRestartAndToRules()
    {
        var (m, p) = Run(Tree()
            .Guard<BState>(probe => probe.Allow, "tired")
            .Guard<DeadState>(probe => probe.Allow, "immortal")
            .AnyState<DeadState>(probe => probe.Dying, "hp_zero"), at: "b");
        p.Allow = false;
        Assert.Equal(SendResult.Blocked, Go(m, "restart"));
        p.Dying = true;
        m.Tick(0.1);
        Assert.Equal("b", m.Current);
        Assert.Equal(1, m.Metrics.Blocked["immortal"]);
    }

    [Fact]
    public void AnyStateRulesRunBeforeTheStatesAndTheFirstDeclaredWins()
    {
        var (m, p) = Run(Tree()
            .AnyState<DeadState>(probe => probe.Dying, "hp_zero")
            .AnyState<PState>(probe => probe.Dying, "also_true"));
        p.Dying = true;
        p.Plan["a"] = "to:b";
        m.Tick(0.1);
        Assert.Equal("dead", m.Current);
        Assert.Empty(p.Ticks);
        p.Calls.Clear();
        m.Tick(0.1);                                     // the first true rule holds the machine in dead
        Assert.Equal("", p.Hooks);
        Assert.Equal(new[] { "dead" }, p.Ticks);
    }

    // --- Pushdown ---------------------------------------------------------------------------

    [Fact]
    public void PushSuspendsAndPopResumesWithoutExitOrEnter()
    {
        var (m, p) = Run(at: "b");
        m.Tick(0.25);
        Go(m, "push:p");
        Assert.Equal("suspend b, enter p", p.Hooks);
        Assert.Equal(1, m.StackDepth);
        m.Tick(1.0);
        Assert.Equal(0.25, m.Get<BState>().TimeInState, 6);   // frozen while suspended
        p.Calls.Clear();
        Go(m, "pop");
        Assert.Equal("exit p, resume b", p.Hooks);
        Assert.Equal(0, m.StackDepth);
        Assert.True(m.Log.TryGetLast(out TransitionRecord pop));
        Assert.Equal(("p", "b", TransitionKind.Pop), (pop.From, pop.To, pop.Kind));
    }

    [Fact]
    public void PushFromDeepInsideSuspendsEveryLevelAndPopResumesOutermostFirst()
    {
        var (m, p) = Run(at: "c21");
        Go(m, "push:p");
        Assert.Equal("suspend c21, suspend c2, suspend c, enter p", p.Hooks);
        p.Calls.Clear();
        Go(m, "pop");
        Assert.Equal("exit p, resume c, resume c2, resume c21", p.Hooks);
        Assert.Equal("c/c2/c21", m.CurrentPath);
    }

    [Fact]
    public void PushInsideACompositeKeepsTheParentActive()
    {
        var (m, p) = Run(at: "d");
        Go(m, "push:d2");
        Assert.Equal("suspend d1, enter d2", p.Hooks);
        m.Tick(0.1);
        Assert.Equal(new[] { "d", "d2" }, p.Ticks);
    }

    [Fact]
    public void PushAndPopRefuseWhatCannotWork()
    {
        var (m, _) = Run(at: "c1");
        Assert.Equal(SendResult.Blocked, Go(m, "pop"));
        Assert.Equal(SendResult.Blocked, Go(m, "push:c"));      // already active
        Go(m, "push:p");
        Assert.Equal(SendResult.Blocked, m.Send(new Poke("p", "push:c1")));   // suspended under p
        Assert.Equal(1, m.Metrics.Blocked["empty_stack"]);
        Assert.Equal(1, m.Metrics.Blocked["already_active"]);
        Assert.Equal(1, m.Metrics.Blocked["suspended"]);
    }

    [Fact]
    public void LeavingThePushedStateExitsTheStatesItSuspended()
    {
        var (m, p) = Run(at: "c1");
        Go(m, "push:p");
        p.Calls.Clear();
        Go(m, "to:dead");                                        // death while hurt is pushed over attack
        Assert.Equal("exit p, exit c1, exit c, enter dead", p.Hooks);
        Assert.Equal(0, m.StackDepth);
    }

    [Fact]
    public void MovingInsideAPushedCompositeKeepsTheStack()
    {
        var (m, p) = Run();
        Go(m, "push:q");
        m.Send(new Poke("q1", "to:q2"));
        Assert.Equal(1, m.StackDepth);
        p.Calls.Clear();
        Go(m, "pop");
        Assert.Equal("exit q2, exit q, resume a", p.Hooks);
    }

    [Fact]
    public void NestedPushesUnwindInOrderWhenTheTopOneIsLeft()
    {
        var (m, p) = Run();
        Go(m, "push:p");
        m.Send(new Poke("p", "push:q"));
        Assert.Equal(2, m.StackDepth);
        p.Calls.Clear();
        m.Send(new Poke("q1", "to:dead"));
        Assert.Equal("exit q1, exit q, exit p, exit a, enter dead", p.Hooks);
        Assert.Equal(0, m.StackDepth);
    }

    [Fact]
    public void AFullStackDropsTheOldestWithItsExit()
    {
        var (m, p) = Run(Tree().Limits(maxStack: 1));
        Go(m, "push:p");
        p.Calls.Clear();
        m.Send(new Poke("p", "push:q"));
        Assert.Equal("suspend p, exit a, enter q, enter q1", p.Hooks);
        Assert.Equal(1, m.StackDepth);
        Assert.Equal(1, m.Metrics.StackDrops);
        Go(m, "pop");
        Assert.Equal("p", m.Current);
    }

    [Fact]
    public void AnyStateCanPushAndStopExitsSuspendedStates()
    {
        var (m, p) = Run(Tree().AnyState<PState>(probe => probe.Stunned, "stun", push: true), at: "b");
        p.Stunned = true;
        m.Tick(0.1);
        Assert.Equal(("p", 1), (m.Current, m.StackDepth));
        p.Calls.Clear();
        m.Stop();
        Assert.Equal("exit p, exit b", p.Hooks);
        Assert.Equal(0, m.StackDepth);
    }

    // --- Observers, log, metrics ----------------------------------------------------------------

    private sealed class Recorder : ITransitionObserver
    {
        public readonly List<string> Lines = new();

        public void OnExited(string state) => Lines.Add("exited " + state);

        public void OnEntered(string state) => Lines.Add("entered " + state);

        public void OnTransition(in TransitionRecord r) => Lines.Add($"transition {r.From}>{r.To} {r.Kind} {r.Cause}");
    }

    [Fact]
    public void ObserversHearExitsThenEntriesThenTheRecordAfterTheHop()
    {
        var (m, _) = Run(at: "c21");
        var observer = new Recorder();
        m.Observe(observer);
        m.Send(new Poke("c21", "to:d2"));
        Assert.Equal(new[] { "exited c21", "exited c2", "exited c", "entered d", "entered d2", "transition c21>d2 Change poke" },
            observer.Lines);
        m.Unobserve(observer);
        Go(m, "to:a");
        Assert.Equal(6, observer.Lines.Count);
    }

    [Fact]
    public void TheLogKeepsTheLastRecordsAndTheirPath()
    {
        var (m, _) = Run(Tree().Limits(logSize: 3));
        foreach (string target in new[] { "b", "a", "p", "b" })
            Go(m, "to:" + target);
        Assert.Equal(3, m.Log.Count);
        Assert.Equal("b>a>p>b", m.Log.Path());          // starts from the first kept record's From
        m.Log.Clear();
        Go(m, "restart");
        Assert.Equal("b>b", m.Log.Path());
    }

    [Fact]
    public void MetricsCountEntriesSecondsAndEdges()
    {
        var (m, _) = Run();
        m.Tick(0.5);
        Go(m, "to:b");
        m.Tick(0.25);
        Go(m, "to:a");
        m.Tick(0.1);
        Assert.Equal(2, m.Metrics.Entries("a"));
        Assert.Equal(0.6, m.Metrics.Seconds("a"), 6);   // the current visit is included
        Assert.Equal(0.25, m.Metrics.Seconds("b"), 6);
        Assert.Equal(1, m.Metrics.Edges[("a", "b")]);
        Assert.Equal(2, m.Metrics.Transitions);
        string chart = m.ToMermaid();
        Assert.Contains("subgraph s_c [\"c\"]", chart);
        Assert.Contains("s_a -->|1| s_b", chart);
    }

    [Fact]
    public void SnapshotAndIsInDescribeWhereTheMachineIs()
    {
        var (m, _) = Run(at: "c21");
        Assert.True(m.IsIn("c"));
        Assert.True(m.IsIn<C2State>());
        Assert.False(m.IsIn("d"));
        m.Tick(0.5);
        Go(m, "push:p");
        MachineSnapshot snapshot = m.Snapshot();
        Assert.Equal("p", snapshot.Path);
        Assert.Equal(new[] { "c/c2/c21" }, snapshot.Stack);
        Assert.False(m.IsIn("c"));                        // suspended is not active
    }

    // --- Cost --------------------------------------------------------------------------------

    private sealed class PingState : State<Probe>
    {
        public override Next Tick(double dt) => TimeInState >= 0.05 ? To<PongState>() : Stay;
    }

    private sealed class PongState : State<Probe>
    {
        public override Next Tick(double dt) => TimeInState >= 0.05 ? To<PingState>() : Stay;
    }

    [Fact]
    public void TicksAndTransitionsDoNotAllocate()
    {
        StateMachine<Probe> machine = new StateMachineBuilder<Probe>("ping")
            .Add<PingState>().Add<PongState>().Initial<PingState>().Build(new Probe());
        machine.Start();
        for (int i = 0; i < 100; i++)
            machine.Tick(1.0 / 60.0);                     // warm up: every edge seen once
        long before = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < 1000; i++)
            machine.Tick(1.0 / 60.0);
        long allocated = GC.GetAllocatedBytesForCurrentThread() - before;
        Assert.True(machine.Metrics.Transitions > 100);
        Assert.Equal(0, allocated);
    }
}
