// godot-csharp-state-machines core v2: the core's own xUnit suite. Copy it to tests/Unit/ next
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
    public Action<string> OnExit;
    public Action<string> OnSuspend;
    public Action<string> OnResume;

    public string Hooks => string.Join(", ", Calls);
}

public readonly record struct Poke(string At, string Command);

public readonly record struct Hurt(int Damage);

public readonly record struct Respawned;

/// <summary>
/// One class for every test state: the id comes from Add(). Records its hooks, Tick() follows
/// Probe.Plan, Handle(Poke) obeys pokes addressed to it, and the entries are injected too.
/// </summary>
public class Scripted : State<Probe>, IHandles<Poke>
{
    private readonly Action<StateEntries<Probe>> _entries;

    public Scripted(Action<StateEntries<Probe>> entries = null) => _entries = entries;

    protected override void Entries(StateEntries<Probe> enter) => _entries?.Invoke(enter);

    public override void Enter(in TransitionRecord t)
    {
        Ctx.Calls.Add("enter " + Id);
        Ctx.OnEnter?.Invoke(Id);
    }

    public override void Exit(in TransitionRecord t)
    {
        Ctx.Calls.Add("exit " + Id);
        Ctx.OnExit?.Invoke(Id);
    }

    public override void Suspend()
    {
        Ctx.Calls.Add("suspend " + Id);
        Ctx.OnSuspend?.Invoke(Id);
    }

    public override void Resume()
    {
        Ctx.Calls.Add("resume " + Id);
        Ctx.OnResume?.Invoke(Id);
    }

    public override Next Tick(double dt)
    {
        Ctx.Ticks.Add(Id);
        return Ctx.Plan.Remove(Id, out string command) ? Command(command) : Stay;
    }

    public Next Handle(in Poke e) => e.At == Id ? Command(e.Command) : Pass;

    // "to:b", "push:p", "restart", "pop", "done"...; "@cause" at the end sets the record's cause.
    private static Next Command(string command)
    {
        int at = command.IndexOf('@');
        string because = at < 0 ? null : command[(at + 1)..];
        string verb = at < 0 ? command : command[..at];
        return verb switch
        {
            "restart" => Restart(because),
            "pop" => Pop(because),
            "stay" => Stay,
            "pass" => Pass,
            "done" => Done,
            _ when verb.StartsWith("to:", StringComparison.Ordinal) => To(verb[3..], because),
            _ when verb.StartsWith("push:", StringComparison.Ordinal) => Push(verb[5..], because),
            _ => throw new ArgumentException("unknown command " + command),
        };
    }
}

public sealed class HurtState : Scripted
{
    public HurtState(Action<StateEntries<Probe>> entries) : base(entries) { }

    public override void Enter(in TransitionRecord t)
    {
        base.Enter(in t);
        Ctx.Seen = TryGetEvent(out Hurt hit) ? $"damage {hit.Damage}" : "no event";
    }
}

public sealed class DeadState : Scripted, IHandles<Respawned>
{
    public DeadState(Action<StateEntries<Probe>> entries) : base(entries) { }

    public Next Handle(in Respawned e) => To("a");
}

public class FsmCoreTests
{
    // a, b, c{c1, c2{c21, c22}}, d{d1, d2}, p, q{q1, q2}, hurt, dead
    // Not strict: the scripted states leave for any id a test pokes them with. The tests of the
    // declared graph pass strict: true.
    private static StateMachine<Probe> Tree(Probe probe, string initial = "a",
        Dictionary<string, Action<StateEntries<Probe>>> entries = null, int maxChain = 16, int maxStack = 4, int logSize = 64,
        bool strict = false)
    {
        var machine = new StateMachine<Probe>("test", probe, maxChain, maxStack, logSize) { Strict = strict };
        Action<StateEntries<Probe>> Of(string id) => entries != null && entries.TryGetValue(id, out var e) ? e : null;
        void Add(string id, string parent = null)
        {
            State<Probe> state = id switch
            {
                "hurt" => new HurtState(Of(id)),
                "dead" => new DeadState(Of(id)),
                _ => new Scripted(Of(id)),
            };
            machine.Add(id, state, parent, initial: id == initial);
        }
        Add("a");
        Add("b");
        Add("c");
        Add("c1", "c");
        Add("c2", "c");
        Add("c21", "c2");
        Add("c22", "c2");
        Add("d");
        Add("d1", "d");
        Add("d2", "d");
        Add("p");
        Add("q");
        Add("q1", "q");
        Add("q2", "q");
        Add("hurt");
        Add("dead");
        return machine;
    }

    private static (StateMachine<Probe> M, Probe P) Run(string at = null, string initial = "a",
        Dictionary<string, Action<StateEntries<Probe>>> entries = null, Action<StateMachine<Probe>> setup = null,
        int maxChain = 16, int maxStack = 4, int logSize = 64, bool strict = false)
    {
        var probe = new Probe();
        StateMachine<Probe> machine = Tree(probe, initial, entries, maxChain, maxStack, logSize, strict);
        setup?.Invoke(machine);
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

    private static IReadOnlyList<string> Errors(Action change) => Assert.Throws<FsmConfigException>(change).Errors;

    // --- Composition --------------------------------------------------------------------------

    [Fact]
    public void AddRefusesWhatCannotWorkAndChangesNothing()
    {
        var machine = new StateMachine<Probe>("bad", new Probe());
        var shared = new Scripted();
        machine.Add("a", shared);
        Assert.Contains("the id \"a\" is already used by Scripted", Errors(() => machine.Add("a", new Scripted())));
        Assert.Contains("the id \"x y\" contains '/', '>' or a space", Errors(() => machine.Add("x y", new Scripted())));
        Assert.Contains("Add(\"n\"): the state is null", Errors(() => machine.Add("n", null)));
        Assert.Contains("Add(\"k\"): the parent \"zzz\" is not in this machine",
            Errors(() => machine.Add("k", new Scripted(), parent: "zzz")));
        machine.Add("b", new Scripted(), initial: true);
        Assert.Contains("Add(\"c\"): the top level already has an initial state, \"b\"",
            Errors(() => machine.Add("c", new Scripted(), initial: true)));
        var other = new StateMachine<Probe>("other", new Probe());
        Assert.Contains("already belongs to machine 'bad' as \"a\"", Errors(() => other.Add("a", shared)).Single());
        Assert.Equal(new[] { "a", "b" }, machine.States.OrderBy(id => id));
        Assert.Empty(other.States);
    }

    [Fact]
    public void EntriesAreCheckedWhenTheStateIsAdded()
    {
        var machine = new StateMachine<Probe>("entries", new Probe());
        IReadOnlyList<string> errors = Errors(() => machine.Add("a", new Scripted(enter =>
        {
            enter.FromAny();                                     // neither When() nor On<T>()
            enter.FromAny().When(probe => true).On<Hurt>();      // both
            enter.From().When(null);
            enter.From("b", null).When(probe => true);
            enter.Guard(probe => true, "");
        })));
        Assert.Equal(6, errors.Count);
        Assert.Contains("\"a\": From(): a state id is empty", errors);
        Assert.Contains("\"a\": an entry needs When() or On<T>()", errors);
        Assert.Contains("\"a\": an entry takes When() or On<T>(), not both", errors);
        Assert.Contains("\"a\": When(): the condition is null", errors);
        Assert.False(machine.Has("a"));
    }

    [Fact]
    public void StartReportsEveryMissingSourceAtOnce()
    {
        Assert.Equal(new[] { "no states: call Add() at least once" }, Errors(new StateMachine<Probe>("empty", new Probe()).Start));
        var machine = new StateMachine<Probe>("refs", new Probe());
        machine.Add("a", new Scripted(enter => enter.From("x").When(probe => true)));
        machine.Add("b", new Scripted(enter => enter.From("a", "y").When(probe => true)));
        Assert.Equal(new[]
        {
            "\"a\" enters from \"x\", which is not in this machine",
            "\"b\" enters from \"y\", which is not in this machine",
        }, Errors(machine.Start));
        Assert.False(machine.Running);
        machine.Add("x", new Scripted());
        machine.Add("y", new Scripted());
        machine.Start();
        Assert.Equal("a", machine.Current);
    }

    [Fact]
    public void OneClassServesSeveralIdsAndEachMachineGetsItsOwnStates()
    {
        var (first, _) = Run(at: "c21");
        var (second, _) = Run();
        Assert.Equal(("c21", "a"), (first.Current, second.Current));
        Assert.Equal("c/c2/c21", first.Get<Scripted>("c21").Path);
        Assert.NotSame(first.Get<Scripted>("a"), second.Get<Scripted>("a"));
        Assert.Throws<KeyNotFoundException>(() => first.Get<Scripted>("zzz"));
    }

    // --- Entering and leaving ---------------------------------------------------------------

    [Fact]
    public void StartEntersTheInitialChainOutermostFirst()
    {
        var probe = new Probe();
        StateMachine<Probe> machine = Tree(probe, initial: "c");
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

    [Fact]
    public void DoneGoesToTheParentsInitialStateOrTheMachinesAtTheTop()
    {
        var (m, p) = Run(at: "c22");
        Go(m, "done");
        Assert.Equal("exit c22, enter c21", p.Hooks);
        Go(m, "to:b");
        p.Calls.Clear();
        Go(m, "done");
        Assert.Equal("exit b, enter a", p.Hooks);
    }

    [Fact]
    public void AMissingTargetIsBlockedNotThrown()
    {
        var (m, _) = Run();
        Assert.Equal(SendResult.Blocked, Go(m, "to:double_jump"));
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal(("a", "double_jump", TransitionKind.Blocked, "missing"), (record.From, record.To, record.Kind, record.Cause));
        Assert.Equal(1, m.Metrics.Blocked["missing"]);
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
        Assert.Equal(0.3, m.Get<Scripted>("c21").TimeInState, 6);
        Assert.Equal(0.3, m.Get<Scripted>("c").TimeInState, 6);
        Go(m, "to:c22");
        Assert.True(m.Log.TryGetLast(out TransitionRecord change));
        Assert.Equal(300, change.InStateMs);
        Assert.Equal(0.3, change.At, 6);
        Assert.Equal(0.0, m.Get<Scripted>("c22").TimeInState);
        Assert.Equal(0.3, m.Get<Scripted>("c2").TimeInState, 6);   // the parent was not left
    }

    [Fact]
    public void ABlockedTransitionLetsTheChildrenTick()
    {
        var (m, p) = Run(at: "c1", setup: machine => machine.Guard("a", probe => probe.Allow, "closed"));
        p.Allow = false;
        p.Plan["c"] = "to:a";
        m.Tick(0.1);
        Assert.Equal(new[] { "c", "c1" }, p.Ticks);
        Assert.Equal("c1", m.Current);
    }

    [Fact]
    public void TickRefusesATimeThatIsNotAFiniteNumber()
    {
        var (m, _) = Run();
        Assert.Throws<ArgumentOutOfRangeException>(() => m.Tick(double.NaN));
        Assert.Throws<ArgumentOutOfRangeException>(() => m.Tick(double.PositiveInfinity));
        Assert.Throws<ArgumentOutOfRangeException>(() => m.Tick(-0.1));
        Assert.Equal(0.0, m.Clock);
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
    public void AnEventEntryRunsBeforeTheActiveStatesSeeTheEvent()
    {
        var (m, p) = Run(at: "c1", entries: new()
        {
            ["dead"] = enter => enter.FromAny().On<Poke>((probe, poke) => poke.Command == "kill").Because("poked"),
        });
        Assert.Equal(SendResult.Handled, m.Send(new Poke("c1", "stay")));
        Assert.Equal(SendResult.Transitioned, m.Send(new Poke("c1", "kill")));
        Assert.Equal("dead", m.Current);
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal("poked", record.Cause);
    }

    [Fact]
    public void EnterCanReadTheEventThatCausedTheTransition()
    {
        var (m, p) = Run(entries: new()
        {
            ["hurt"] = enter => enter.FromAny().On<Hurt>((probe, hit) => hit.Damage > 0),
        });
        Assert.Equal(SendResult.Unhandled, m.Send(new Hurt(0)));
        m.Send(new Hurt(2));
        Assert.Equal("damage 2", p.Seen);
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal("hurt", record.Cause);                   // an event entry's cause is the event id
        Go(m, "to:a");
        Go(m, "to:p");
        p.Seen = null;
        m.Send(new Poke("p", "to:a"));
        Assert.Null(p.Seen);
    }

    [Fact]
    public void FireSendsARegisteredTriggerByName()
    {
        var (m, _) = Run(at: "dead", setup: machine => machine.Trigger("respawn", new Respawned()));
        Assert.Contains("Trigger \"respawn\" is declared twice", Errors(() => m.Trigger("respawn", new Respawned())));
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
        var (m, _) = Run(maxChain: 5);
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

    [Fact]
    public void AnExceptionInEnterStillEntersTheInitialChildren()
    {
        var (m, p) = Run();
        p.OnEnter = id =>
        {
            if (id == "c")
                throw new InvalidOperationException("boom in c");
        };
        Assert.Throws<InvalidOperationException>(() => Go(m, "to:c"));
        Assert.Equal("c/c1", m.CurrentPath);
    }

    [Fact]
    public void AnExceptionInExitStillFinishesTheTransitionThenPropagates()
    {
        var (m, p) = Run();
        var observer = new Recorder();
        m.Observe(observer);
        p.OnExit = id => throw new InvalidOperationException("boom in " + id);
        Assert.Equal("boom in a", Assert.Throws<InvalidOperationException>(() => Go(m, "to:c")).Message);
        Assert.Equal("c/c1", m.CurrentPath);
        Assert.Equal(new[] { "exited a", "entered c", "entered c1", "transition a>c1 Change poke" }, observer.Lines);
        p.OnExit = null;
        m.Stop();
        Assert.False(m.Running);
        m.Start();
        Assert.Equal("a", m.Current);
    }

    [Fact]
    public void AnExceptionInSuspendOrResumeKeepsTheStackWhole()
    {
        var (m, p) = Run(at: "c21");
        p.OnSuspend = id =>
        {
            if (id == "c2")
                throw new InvalidOperationException("suspend " + id);
        };
        Assert.Equal("suspend c2", Assert.Throws<InvalidOperationException>(() => Go(m, "push:p")).Message);
        Assert.Equal("suspend c21, suspend c2, suspend c, enter p", p.Hooks);
        Assert.Equal(("p", 1), (m.Current, m.StackDepth));
        p.OnSuspend = null;
        p.OnResume = id => throw new InvalidOperationException("resume " + id);
        Assert.Equal("resume c", Assert.Throws<InvalidOperationException>(() => Go(m, "pop")).Message);
        Assert.Equal(("c/c2/c21", 0), (m.CurrentPath, m.StackDepth));
        p.OnResume = null;
        Assert.Equal(SendResult.Transitioned, Go(m, "to:d"));
    }

    [Fact]
    public void WhatAFailedHookSentStillRunsInItsOwnStep()
    {
        var (m, p) = Run();
        p.OnEnter = id =>
        {
            if (id != "b")
                return;
            m.Send(new Poke("b", "to:q"));
            throw new InvalidOperationException("boom in b");
        };
        Assert.Throws<InvalidOperationException>(() => Go(m, "to:b"));
        Assert.Equal("q1", m.Current);                   // the step finished, its queue included
        p.OnEnter = null;
        m.Tick(0.1);
        Assert.Equal("q1", m.Current);                   // nothing was left for the next step
    }

    [Fact]
    public void AThrowingListenerDoesNotSilenceTheOthersOrLeakIntoTheNextStep()
    {
        var (m, _) = Run();
        var loud = new Recorder { Then = () => throw new InvalidOperationException("listener") };
        var quiet = new Recorder();
        m.Observe(loud);
        m.Observe(quiet);
        Assert.Throws<InvalidOperationException>(() => Go(m, "to:b"));
        Assert.Equal(new[] { "exited a", "entered b", "transition a>b Change poke" }, quiet.Lines);
        m.Unobserve(loud);
        quiet.Lines.Clear();
        Go(m, "to:a");
        Assert.Equal(new[] { "exited b", "entered a", "transition b>a Change poke" }, quiet.Lines);
    }

    [Fact]
    public void AListenerThatLeavesDuringAStepDoesNotMakeTheNextOneMissIt()
    {
        var (m, _) = Run();
        var leaving = new Recorder();
        var staying = new Recorder();
        leaving.Then = () => m.Unobserve(leaving);       // a node freed by a signal handler
        m.Observe(leaving);
        m.Observe(staying);
        Go(m, "to:b");
        Assert.Equal(new[] { "exited a", "entered b", "transition a>b Change poke" }, staying.Lines);
        Assert.Equal(3, leaving.Lines.Count);
    }

    [Fact]
    public void AListenerThatRetriesForeverIsCut()
    {
        var (m, _) = Run();
        int retries = 0;
        m.Transitioned += r =>
        {
            if (r.Kind == TransitionKind.Blocked)
            {
                retries++;
                m.Send(new Poke(m.Current, "to:nowhere"));
            }
        };
        Assert.Equal(SendResult.Blocked, Go(m, "to:nowhere"));
        Assert.InRange(retries, 2, 16 * 8 + 1);
        Assert.Equal(1, m.Metrics.Loops);
        Assert.Equal(TransitionKind.LoopAborted, m.Log[m.Log.Count - 1].Kind);
        Assert.Equal(SendResult.Transitioned, Go(m, "to:b"));
    }

    // --- Guards and entries -------------------------------------------------------------------

    [Fact]
    public void AGuardRefusesTheTransitionAndSaysWhy()
    {
        var (m, p) = Run(entries: new() { ["b"] = enter => enter.Guard(probe => probe.Allow, "cooldown") });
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

    /// <summary>
    /// A refused entry is reported and the next true entry still gets its turn. Stopping there froze
    /// the rest of the step: a refused dash kept a player running while exhausted (found by exploring
    /// every pair of actions in every situation).
    /// </summary>
    [Fact]
    public void ARefusedEntryLetsTheNextOneDecide()
    {
        var (m, p) = Run(entries: new()
        {
            ["b"] = enter =>
            {
                enter.From("a").When(_ => true).Priority(10);
                enter.Guard(probe => probe.Allow, "cooldown");
            },
            ["p"] = enter => enter.From("a").When(_ => true).Priority(5),
        });
        p.Allow = false;
        m.Tick(0.1);
        Assert.Equal("p", m.Current);
        Assert.Equal(1, m.Metrics.Blocked["cooldown"]);
    }

    [Fact]
    public void EveryGuardMustAllowTheStatesOwnFirstThenTheComposers()
    {
        var (m, p) = Run(entries: new() { ["b"] = enter => enter.Guard(probe => probe.Allow, "first") },
            setup: machine => machine.Guard("b", probe => probe.AllowToo, "second"));
        p.AllowToo = false;
        Go(m, "to:b");
        p.Allow = false;
        Go(m, "to:b");
        Assert.Equal(1, m.Metrics.Blocked["second"]);
        Assert.Equal(1, m.Metrics.Blocked["first"]);
    }

    [Fact]
    public void GuardsAlsoApplyToRestartAndToEntries()
    {
        var (m, p) = Run(at: "b", entries: new()
        {
            ["b"] = enter => enter.Guard(probe => probe.Allow, "tired"),
            ["dead"] = enter =>
            {
                enter.FromAny().When(probe => probe.Dying).Because("hp_zero");
                enter.Guard(probe => probe.Allow, "immortal");
            },
        });
        p.Allow = false;
        Assert.Equal(SendResult.Blocked, Go(m, "restart"));
        p.Dying = true;
        m.Tick(0.1);
        Assert.Equal("b", m.Current);
        Assert.Equal(1, m.Metrics.Blocked["immortal"]);
    }

    [Fact]
    public void EntriesRunBeforeTheStatesAndTheHighestPriorityWinsAndHolds()
    {
        var (m, p) = Run(entries: new()
        {
            ["p"] = enter => enter.FromAny().When(probe => probe.Dying).Because("also_true"),   // added before dead
            ["dead"] = enter => enter.FromAny().When(probe => probe.Dying).Because("hp_zero").Priority(10),
        });
        p.Dying = true;
        p.Plan["a"] = "to:b";
        m.Tick(0.1);
        Assert.Equal("dead", m.Current);
        Assert.Empty(p.Ticks);
        p.Calls.Clear();
        m.Tick(0.1);                                     // dead's entry is still true: it holds, p cannot take the turn
        Assert.Equal("", p.Hooks);
        Assert.Equal(new[] { "dead" }, p.Ticks);
    }

    [Fact]
    public void EntriesOfEqualPriorityRunInTheOrderTheStatesWereAdded()
    {
        var (m, p) = Run(entries: new()
        {
            ["p"] = enter => enter.FromAny().When(probe => probe.Dying),
            ["dead"] = enter => enter.FromAny().When(probe => probe.Dying),
        });
        p.Dying = true;
        m.Tick(0.1);
        Assert.Equal("p", m.Current);
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal("entry", record.Cause);
    }

    [Fact]
    public void AnEntryFiresOnlyWhileOneOfItsSourcesIsActive()
    {
        var (m, p) = Run(entries: new() { ["b"] = enter => enter.From("c", "d1").When(probe => probe.Stunned) });
        p.Stunned = true;
        m.Tick(0.1);
        Assert.Equal("a", m.Current);
        Go(m, "to:c21");                                 // inside c counts as c
        m.Tick(0.1);
        Assert.Equal("b", m.Current);
        Go(m, "to:d2");                                  // d is active, d1 is not
        m.Tick(0.1);
        Assert.Equal("d2", m.Current);
        Go(m, "to:d1");
        m.Tick(0.1);
        Assert.Equal("b", m.Current);
    }

    // --- The declared graph ------------------------------------------------------------------

    [Fact]
    public void ExitsAreCheckedWhenTheMachineStartsAndWhenAStateJoins()
    {
        var machine = new StateMachine<Probe>("exits", new Probe());
        machine.Add("a", new Scripted(enter => enter.Exits("b", "nope")));
        machine.Add("b", new Scripted());
        Assert.Equal(new[] { "\"a\" exits to \"nope\", which is not in this machine" }, Errors(machine.Start));
        machine.Add("nope", new Scripted());
        machine.Start();
        Assert.Contains("\"x\" exits to \"gone\", which is not in this machine",
            Errors(() => machine.Add("x", new Scripted(enter => enter.Exits("gone")))));
        Assert.Contains("\"y\": Exits(): a state id is empty", Errors(() => machine.Add("y", new Scripted(enter => enter.Exits("a", "")))));
        Assert.False(machine.Has("x"));
    }

    [Fact]
    public void RemoveRefusesAStateThatAnotherExitsTo()
    {
        var (m, _) = Run(entries: new() { ["b"] = enter => enter.Exits("q1") });
        Assert.Contains("Remove(\"q\"): \"b\" exits to \"q1\"", Errors(() => m.Remove("q")));
        Assert.True(m.Has("q1"));
        Assert.True(m.Remove("b"));
        Assert.True(m.Remove("q"));                      // nobody exits to it now
    }

    [Fact]
    public void AStrictMachineRefusesAnExitNobodyDeclared()
    {
        var (m, p) = Run(strict: true, entries: new()
        {
            ["a"] = enter => enter.Exits("b"),
            ["q"] = enter => enter.From("b").When(probe => false),      // q declares b -> q itself
        });
        Assert.Equal(SendResult.Blocked, Go(m, "to:p"));
        Assert.True(m.Log.TryGetLast(out TransitionRecord refused));
        Assert.Equal(("a", "p", TransitionKind.Blocked, "undeclared"), (refused.From, refused.To, refused.Kind, refused.Cause));
        Assert.Equal(("a", ""), (m.Current, p.Hooks));
        Assert.Equal(SendResult.Transitioned, Go(m, "to:b"));          // a lists it
        Assert.Equal(SendResult.Blocked, Go(m, "push:p"));               // a push is an exit too
        Assert.Equal(SendResult.Transitioned, Go(m, "to:q"));          // q's entry declares it
        Assert.Equal(2, m.Metrics.Blocked["undeclared"]);
    }

    [Fact]
    public void AParentsExitsCoverItsChildrenAndDoneRestartPopNeedNone()
    {
        var (m, p) = Run(initial: "c", strict: true, entries: new()
        {
            ["c"] = enter => enter.Exits("d"),
            ["d"] = enter => enter.Exits("p"),
        });
        Assert.Equal("c/c1", m.CurrentPath);
        Assert.Equal(SendResult.Transitioned, Go(m, "to:d"));          // c1 leaves through c's exit
        Assert.Equal(SendResult.Transitioned, Go(m, "restart"));
        Assert.Equal(SendResult.Transitioned, Go(m, "push:p"));         // d lists p
        Assert.Equal(SendResult.Transitioned, Go(m, "pop"));
        Assert.Equal(SendResult.Blocked, m.Send(new Poke("d1", "to:d2")));   // a sibling is an exit too
        Assert.Equal(SendResult.Blocked, Go(m, "to:a"));                    // nobody declares d -> a
        Assert.Equal("d/d1", m.CurrentPath);
    }

    [Fact]
    public void TheChartDrawsTheDeclaredExits()
    {
        var (m, _) = Run(entries: new() { ["a"] = enter => enter.Exits("b", "p") });
        string chart = m.ToMermaid();
        Assert.Contains("s_a --> s_b", chart);
        Assert.Contains("s_a --> s_p", chart);
    }

    [Fact]
    public void AnExitCarriesItsCauseIntoTheRecord()
    {
        var (m, p) = Run();
        Go(m, "to:b@dash_over");
        Assert.True(m.Log.TryGetLast(out TransitionRecord change));
        Assert.Equal(("a", "b", "dash_over"), (change.From, change.To, change.Cause));
        p.Plan["b"] = "restart@again";                  // from Tick(): the default would be "tick"
        m.Tick(0.1);
        Assert.True(m.Log.TryGetLast(out TransitionRecord restart));
        Assert.Equal((TransitionKind.Restart, "again"), (restart.Kind, restart.Cause));
        Go(m, "push:p@stun");
        m.Send(new Poke("p", "pop@recovered"));
        Assert.Equal(new[] { "dash_over", "again", "stun", "recovered" }, Enumerable.Range(0, m.Log.Count).Select(i => m.Log[i].Cause));
    }

    // --- Traps that used to be silent ---------------------------------------------------------

    [Fact]
    public void DoneFromTheInitialStateIsRefusedNotSilent()
    {
        var (m, p) = Run(at: "c1");
        Assert.Equal(SendResult.Blocked, m.Send(new Poke("c1", "done")));   // c1 is c's initial: nowhere to go
        Assert.True(m.Log.TryGetLast(out TransitionRecord refused));
        Assert.Equal(("c1", "c1", TransitionKind.Blocked, "done_in_initial"), (refused.From, refused.To, refused.Kind, refused.Cause));
        Assert.Equal("", p.Hooks);
        m.Send(new Poke("c1", "to:c22"));
        Assert.Equal(SendResult.Transitioned, m.Send(new Poke("c22", "done")));
        Assert.Equal("c21", m.Current);
    }

    [Fact]
    public void RemovingAPushedStateGivesBackWhatItSuspended()
    {
        var (m, p) = Run(at: "c21");
        Go(m, "push:q");                                // a cutscene injected with Push()
        m.Send(new Poke("q1", "to:q2"));
        p.Calls.Clear();
        Assert.True(m.Remove("q"));
        Assert.Equal("exit q2, exit q, resume c, resume c2, resume c21", p.Hooks);
        Assert.Equal(("c/c2/c21", 0), (m.CurrentPath, m.StackDepth));
        Assert.True(m.Log.TryGetLast(out TransitionRecord pop));
        Assert.Equal((TransitionKind.Pop, "removed"), (pop.Kind, pop.Cause));
    }

    [Fact]
    public void AComposersGuardIsKeptByIdAndOutlivesTheState()
    {
        var (m, p) = Run();
        m.Guard("x", probe => probe.Allow, "level");                   // before x exists: an ability not unlocked yet
        m.Add("x", new Scripted(enter => enter.From("a").When(probe => probe.Stunned)));
        p.Stunned = true;
        p.Allow = false;
        m.Tick(0.1);
        Assert.Equal("a", m.Current);
        Assert.Equal(1, m.Metrics.Blocked["level"]);
        m.Remove("x");
        m.Add("x", new Scripted(enter => enter.From("a").When(probe => probe.Stunned)));
        m.Tick(0.1);
        Assert.Equal("a", m.Current);                                  // still guarded after Remove and Add
        p.Allow = true;
        m.Tick(0.1);
        Assert.Equal("x", m.Current);
    }

    [Fact]
    public void AComposerHandlerTakesAnEventAtItsStateAfterTheStatesOwnHandler()
    {
        var (m, _) = Run(at: "c21");
        var seen = new List<string>();
        m.Handle<Hurt>("c2", (probe, hit) => false);                          // declines: the event goes on up
        m.Handle<Hurt>("c", (probe, hit) =>
        {
            seen.Add($"c {hit.Damage}");
            return true;
        });
        m.Handle<Hurt>("ghost", (probe, hit) => true);                         // no such state yet: kept and listed
        Assert.Equal(SendResult.Handled, m.Send(new Hurt(3)));
        Assert.Equal(("c 3", "c/c2/c21"), (string.Join(",", seen), m.CurrentPath));   // taken where it is: no transition
        m.Handle<Poke>("c21", (probe, poke) =>
        {
            seen.Add("composer");
            return true;
        });
        Assert.Equal(SendResult.Transitioned, m.Send(new Poke("c21", "to:a")));       // the state's own Handle() first
        Assert.Equal(SendResult.Unhandled, m.Send(new Hurt(1)));               // outside c nobody takes it
        Assert.Equal("c 3", string.Join(",", seen));
        MachineDescription d = m.Describe();
        Assert.Equal(new[] { "hurt" }, d.Handlers["c"]);
        Assert.Contains("ghost", d.UnknownIds);
    }

    // --- Describe(): the composition as data --------------------------------------------------

    [Fact]
    public void DescribeListsTheGraphAndWhatACompositionTestChecks()
    {
        var (m, _) = Run(setup: machine => machine.Guard("ghost", probe => true, "level"), entries: new()
        {
            ["dead"] = enter => enter.FromAny().When(probe => probe.Dying).Because("hp_zero").Priority(100),
            ["q"] = enter => enter.From("a", "b").When(probe => probe.Stunned).Priority(50),     // ties with p from a
            ["d"] = enter => enter.From("c").When(probe => false).Priority(50),                // same priority, other source
            ["b"] = enter => enter.From("c21").When(probe => false).Priority(50),              // ties with d: c21 is inside c
            ["hurt"] = enter => enter.From("a").On<Hurt>().Push(),
            ["p"] = enter =>
            {
                enter.From("a").When(probe => probe.Stunned).Priority(50);
                enter.Exits("b");
                enter.Guard(probe => true, "own");
            },
        });
        MachineDescription d = m.Describe();
        Assert.Equal("a", d.States[0]);
        Assert.Contains("c/c2/c21", d.States);
        Assert.Equal(new[] { "dead", "b", "d", "p", "q" }, d.TickEntries.Select(e => e.Target));   // equal: order added
        Assert.Null(d.TickEntries[0].Sources);
        Assert.Equal(("hurt", "hurt", true), (d.EventEntries[0].Target, d.EventEntries[0].Event, d.EventEntries[0].Push));
        Assert.Equal(new ExitInfo("p", "b"), Assert.Single(d.Exits));
        Assert.Equal(new[] { "own" }, d.Guards["p"]);
        Assert.Equal(new[] { ("b", "d"), ("p", "q") }, d.Ties.Select(tie => (tie.First.Target, tie.Second.Target)));
        Assert.Equal(new[] { "c", "c1", "c2", "c21", "c22", "d", "d1", "d2", "q2" }, d.Unreachable);
        Assert.Equal(new[] { "ghost" }, d.UnknownIds);
        Assert.Contains("  50 q <- a, b", d.ToString());
        Assert.Contains("p -> b", d.ToString());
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
        Assert.Equal(0.25, m.Get<Scripted>("b").TimeInState, 6);   // frozen while suspended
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
        var (m, p) = Run(maxStack: 1);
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
    public void RestartingThePushedStateKeepsWhatItSuspended()
    {
        var (m, p) = Run(at: "b");
        Go(m, "push:p");
        p.Calls.Clear();
        m.Send(new Poke("p", "restart"));                // a second hit restarts Hurt over Attack
        Assert.Equal("exit p, enter p", p.Hooks);
        Assert.Equal(1, m.StackDepth);
        p.Calls.Clear();
        Go(m, "pop");
        Assert.Equal("exit p, resume b", p.Hooks);
        Go(m, "push:q");
        m.Send(new Poke("q1", "to:q"));                  // To() the pushed composite itself
        Assert.Equal(("q1", 1), (m.Current, m.StackDepth));
        Go(m, "pop");
        Assert.Equal("b", m.Current);
    }

    [Fact]
    public void AnEntryCanPushAndStopExitsSuspendedStates()
    {
        var (m, p) = Run(at: "b", entries: new()
        {
            ["p"] = enter => enter.FromAny().When(probe => probe.Stunned).Because("stun").Push(),
        });
        p.Stunned = true;
        m.Tick(0.1);
        Assert.Equal(("p", 1), (m.Current, m.StackDepth));
        p.Calls.Clear();
        m.Stop();
        Assert.Equal("exit p, exit b", p.Hooks);
        Assert.Equal(0, m.StackDepth);
    }

    // --- Adding and removing while it runs ----------------------------------------------------

    [Fact]
    public void AStateAddedWhileRunningJoinsWithItsEntries()
    {
        var (m, p) = Run();
        m.Tick(0.1);
        m.Add("x", new Scripted(enter => enter.From("a").When(probe => probe.Stunned).Because("unlocked")));
        p.Stunned = true;
        m.Tick(0.1);
        Assert.Equal("x", m.Current);
        Assert.Equal(1, m.Metrics.Entries("x"));
        Assert.Equal("a>x", m.Log.Path());
    }

    [Fact]
    public void AnAddWhileRunningIsCheckedAtOnce()
    {
        var (m, _) = Run();
        Assert.Equal(new[] { "\"x\" enters from \"nope\", which is not in this machine" },
            Errors(() => m.Add("x", new Scripted(enter => enter.From("nope").When(probe => true)))));
        Assert.False(m.Has("x"));
        Assert.Contains("Add(\"a1\"): \"a\" is running as a plain state; give it children while it is not active",
            Errors(() => m.Add("a1", new Scripted(), parent: "a")));
    }

    [Fact]
    public void RemovingTheActiveStateLeavesItForTheParentsInitial()
    {
        var (m, p) = Run(at: "c22");
        Assert.True(m.Remove("c2"));
        Assert.Equal("exit c22, exit c2, enter c1", p.Hooks);
        Assert.True(m.Log.TryGetLast(out TransitionRecord record));
        Assert.Equal(("c22", "c1", TransitionKind.Change, "removed"), (record.From, record.To, record.Kind, record.Cause));
        Assert.False(m.Has("c21"));
        Assert.False(m.Remove("c2"));
        Assert.Equal(SendResult.Blocked, Go(m, "to:c22"));        // missing now
    }

    [Fact]
    public void RemoveRefusesInitialStatesAndStatesOthersEnterFrom()
    {
        var (m, _) = Run(entries: new() { ["b"] = enter => enter.From("p").When(probe => false) });
        Assert.Contains("Remove(\"a\"): it is the initial state of the machine", Errors(() => m.Remove("a")));
        Assert.Contains("Remove(\"c1\"): it is the initial state of \"c\"", Errors(() => m.Remove("c1")));
        Assert.Contains("Remove(\"p\"): \"b\" enters from \"p\"", Errors(() => m.Remove("p")));
        Assert.True(m.Has("p"));
        Assert.True(m.Remove("b"));
        Assert.True(m.Remove("p"));                              // nobody enters from it now
    }

    [Fact]
    public void RemovingASuspendedStateExitsItsFrame()
    {
        var (m, p) = Run(at: "b");
        Go(m, "push:p");
        p.Calls.Clear();
        var observer = new Recorder();
        m.Observe(observer);
        Assert.True(m.Remove("b"));
        Assert.Equal("exit b", p.Hooks);
        Assert.Equal((0, "p"), (m.StackDepth, m.Current));
        Assert.Equal(new[] { "exited b", "transition b>p Removed removed" }, observer.Lines);
        Assert.Equal("b>p", m.Log.Path());               // a removal moves nobody
        Assert.Equal(SendResult.Blocked, Go(m, "pop"));
    }

    [Fact]
    public void RemovingAStateWithPushesAboveAndBelowExitsEveryFrameItHeld()
    {
        // d1 waits under d2 (a push inside d), d2 waits under p: removing d2 ends both pushes.
        var (m, p) = Run(at: "d");
        m.Send(new Poke("d1", "push:d2"));
        m.Send(new Poke("d2", "push:p"));
        p.Calls.Clear();
        Assert.True(m.Remove("d2"));
        Assert.Equal("exit d2, exit d1, exit d", p.Hooks);
        Assert.Equal(("p", 0), (m.Current, m.StackDepth));

        // The same with q pushed over p: only that push is left.
        (m, p) = Run(at: "d");
        m.Send(new Poke("d1", "push:d2"));
        m.Send(new Poke("d2", "push:p"));
        m.Send(new Poke("p", "push:q"));
        p.Calls.Clear();
        Assert.True(m.Remove("d2"));
        Assert.Equal("exit d2, exit d1, exit d", p.Hooks);
        Assert.Equal(1, m.StackDepth);
        Go(m, "pop");
        Assert.Equal(("p", 0), (m.Current, m.StackDepth));
        Assert.False(m.IsIn("d"));
        Assert.Equal(SendResult.Blocked, Go(m, "pop"));
    }

    [Fact]
    public void ARemovedStateCannotBeEnteredAgainByWhatItsRemovalSent()
    {
        var (m, p) = Run(entries: new() { ["p"] = enter => enter.FromAny().On<Hurt>() });
        Go(m, "to:p");
        p.OnEnter = id =>
        {
            if (id == "a")
                m.Send(new Hurt(1));
        };
        Assert.True(m.Remove("p"));
        Assert.Equal("a", m.Current);
        Assert.False(m.Has("p"));
        p.OnEnter = null;
        Assert.Equal(SendResult.Transitioned, Go(m, "to:b"));
    }

    [Fact]
    public void ARemovedStateCanBeAddedAgain()
    {
        var (m, p) = Run();
        var x = new Scripted(enter => enter.From("a").When(probe => probe.Stunned));
        m.Add("x", x);
        Assert.True(m.Remove("x"));
        p.Stunned = true;
        m.Tick(0.1);
        Assert.Equal("a", m.Current);                    // its entry left with it
        m.Add("x", x);
        m.Tick(0.1);
        Assert.Equal("x", m.Current);
    }

    [Fact]
    public void ChangingTheStatesFromAHookThrows()
    {
        var (m, p) = Run();
        p.OnEnter = _ => m.Add("x", new Scripted());
        var error = Assert.Throws<InvalidOperationException>(() => Go(m, "to:b"));
        Assert.Contains("change the states between steps", error.Message);
        p.OnEnter = _ => m.Remove("p");
        Assert.Throws<InvalidOperationException>(() => Go(m, "to:a"));
        p.OnEnter = null;
        Assert.Equal((false, true), (m.Has("x"), m.Has("p")));
        Assert.Equal(SendResult.Transitioned, Go(m, "to:b"));
    }

    // --- Observers, log, metrics ----------------------------------------------------------------

    private sealed class Recorder : ITransitionObserver
    {
        public readonly List<string> Lines = new();

        public void OnExited(string state) => Lines.Add("exited " + state);

        public void OnEntered(string state) => Lines.Add("entered " + state);

        public Action Then;

        public void OnTransition(in TransitionRecord r)
        {
            Lines.Add($"transition {r.From}>{r.To} {r.Kind} {r.Cause}");
            Then?.Invoke();
        }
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
        var (m, _) = Run(logSize: 3);
        foreach (string target in new[] { "b", "a", "p", "b" })
            Go(m, "to:" + target);
        Assert.Equal(3, m.Log.Count);
        Assert.Equal("b>a>p>b", m.Log.Path());          // starts from the first kept record's From
        m.Log.Clear();
        Go(m, "restart");
        Assert.Equal("b>b", m.Log.Path());
    }

    [Fact]
    public void MetricsCountEntriesSecondsAndEdgesAndTheChartShowsTheEntries()
    {
        var (m, _) = Run(entries: new()
        {
            ["dead"] = enter => enter.FromAny().When(probe => probe.Dying).Because("hp_zero"),
            ["q"] = enter => enter.From("a", "b").When(probe => probe.Stunned),
        });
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
        Assert.Contains("any -.->|hp_zero| s_dead", chart);
        Assert.Contains("s_b -.-> s_q", chart);
    }

    [Fact]
    public void SnapshotAndIsInDescribeWhereTheMachineIs()
    {
        var (m, _) = Run(at: "c21");
        Assert.True(m.IsIn("c"));
        Assert.True(m.IsIn("c2"));
        Assert.False(m.IsIn("d"));
        m.Tick(0.5);
        Go(m, "push:p");
        MachineSnapshot snapshot = m.Snapshot();
        Assert.Equal("p", snapshot.Path);
        Assert.Equal(new[] { "c/c2/c21" }, snapshot.Stack);
        Assert.False(m.IsIn("c"));                        // suspended is not active
    }

    // --- Saving and loading ---------------------------------------------------------------------

    private sealed class Counter : Scripted, IPersistentState
    {
        public int Presses;
        public double Unseen;

        public override void Enter(in TransitionRecord t)
        {
            base.Enter(in t);
            Presses = 0;
            Unseen = 0.0;
        }

        public void Save(StateData data)
        {
            data.Set("presses", Presses);
            data.Set("unseen", Unseen);
        }

        public void Load(StateData data)
        {
            Presses = (int)data.Number("presses");
            Unseen = data.Number("unseen");
        }
    }

    private static MachineSnapshot ThroughJson(MachineSnapshot snapshot) =>
        System.Text.Json.JsonSerializer.Deserialize<MachineSnapshot>(System.Text.Json.JsonSerializer.Serialize(snapshot));

    [Fact]
    public void AMachineStartedFromASnapshotIsBackWhereItWasWithoutEnteringAgain()
    {
        var (m, _) = Run(at: "c21");
        m.Tick(0.5);
        Go(m, "push:q");                                 // c/c2/c21 suspended under q/q1
        m.Tick(0.25);
        MachineSnapshot saved = ThroughJson(m.Snapshot());

        var probe = new Probe();
        StateMachine<Probe> loaded = Tree(probe);
        probe.Machine = loaded;
        var observer = new Recorder();
        loaded.Observe(observer);
        loaded.Start(saved);
        Assert.Equal(("q/q1", 1, m.Clock), (loaded.CurrentPath, loaded.StackDepth, loaded.Clock));
        Assert.Equal(0.25, loaded.Get<Scripted>("q1").TimeInState, 6);
        Assert.Empty(probe.Calls);                       // no Enter(): nothing is spent twice
        Assert.Equal(new[] { "entered q", "entered q1", "transition >q1 Start restore" }, observer.Lines);
        Assert.False(loaded.IsIn("c"));                  // suspended, as before
        Go(loaded, "pop");
        Assert.Equal("c/c2/c21", loaded.CurrentPath);
        Assert.Equal(0.5, loaded.Get<Scripted>("c21").TimeInState, 6);   // kept its time while suspended
        Assert.Equal("exit q1, exit q, resume c, resume c2, resume c21", probe.Hooks);
    }

    [Fact]
    public void AStateWithFieldsKeepsThemThroughASave()
    {
        var probe = new Probe();
        var machine = new StateMachine<Probe>("saves", probe);
        var watch = new Counter();
        machine.Add("watch", watch);
        machine.Add("away", new Scripted());
        machine.Start();
        watch.Presses = 3;
        watch.Unseen = 1.25;
        MachineSnapshot saved = ThroughJson(machine.Snapshot());
        Assert.Equal("3", saved.Data["watch"]["presses"]);

        var copy = new Counter();
        var loaded = new StateMachine<Probe>("saves", new Probe());
        loaded.Add("watch", copy);
        loaded.Add("away", new Scripted());
        loaded.Start(saved);
        Assert.Equal((3, 1.25), (copy.Presses, copy.Unseen));   // Load(), not the Enter() that resets them
    }

    [Fact]
    public void ASnapshotThisCompositionCannotHoldIsRefusedAndNothingStarts()
    {
        var (m, _) = Run(at: "c21");
        MachineSnapshot saved = m.Snapshot();
        StateMachine<Probe> other = Tree(new Probe());
        Assert.Throws<ArgumentException>(() => other.Start(saved with { Path = "c/c21" }));        // not its path
        Assert.Throws<ArgumentException>(() => other.Start(saved with { Path = "c/c2/ghost" }));   // not a state
        Assert.Throws<ArgumentException>(() => other.Start(saved with { Stack = new[] { "a" }, PushedRoots = Array.Empty<string>() }));
        Assert.False(other.Running);
        other.Start(saved);
        Assert.Equal("c/c2/c21", other.CurrentPath);
        Assert.Throws<InvalidOperationException>(() => other.Start(saved));   // running: stop it first
    }

    [Fact]
    public void AnEventFromOutsideAStepIsReportedOnceWithItsTriggerAndResult()
    {
        var (m, p) = Run(setup: machine => machine.Trigger("poke_b", new Poke("a", "to:b")));
        var heard = new List<string>();
        m.Received = (e, trigger, result) => heard.Add($"{e} {trigger ?? "-"} {result}");
        p.OnEnter = id =>
        {
            if (id == "b")
                m.Send(new Poke("b", "to:c"));           // sent during a step: a replay makes it again
        };
        Assert.True(m.HasTrigger("poke_b") && !m.HasTrigger("ghost"));
        m.Fire("poke_b");
        m.Send(new Hurt(1));                             // nobody takes it
        Assert.Equal(new[] { "Poke { At = a, Command = to:b } poke_b Transitioned", "Hurt { Damage = 1 } - Unhandled" }, heard);
        Assert.Equal("c/c1", m.CurrentPath);             // the queued one still ran
    }

    // --- Time ---------------------------------------------------------------------------------

    private sealed class TimedState : State<Probe>
    {
        private readonly double _seconds;

        public TimedState(double seconds) => _seconds = seconds;

        protected override void Entries(StateEntries<Probe> enter) => enter.Exits("after");

        public override Next Tick(double dt) => Lasted(_seconds) ? To("after") : Stay;
    }

    [Fact]
    public void LastedEndsATimerOnTheStepItsTimeIsUp()
    {
        // Six steps of 1/60 add up to 0.09999999999999999: TimeInState >= 0.1 would wait a seventh.
        Assert.True(6 * (1.0 / 60.0) < 0.1 || Enumerable.Repeat(1.0 / 60.0, 6).Sum() < 0.1);
        var m = new StateMachine<Probe>("timer", new Probe());
        m.Add("wait", new TimedState(0.1));
        m.Add("after", new Scripted());
        m.Start();
        int steps = 0;
        while (m.Current == "wait" && steps < 20)
        {
            m.Tick(1.0 / 60.0);
            steps++;
        }
        Assert.Equal(("after", 6), (m.Current, steps));
        m.Stop();
        m.Start();
        m.Tick(0.05);
        Assert.Equal("wait", m.Current);                 // not before its time
    }

    // --- Cost --------------------------------------------------------------------------------

    private sealed class PingState : State<Probe>
    {
        protected override void Entries(StateEntries<Probe> enter) => enter.Exits("pong");

        public override Next Tick(double dt) => TimeInState >= 0.05 ? To("pong") : Stay;
    }

    private sealed class PongState : State<Probe>
    {
        protected override void Entries(StateEntries<Probe> enter) =>
            enter.FromAny().When(probe => probe.Dying);      // checked every tick, never true

        public override Next Tick(double dt) => TimeInState >= 0.05 ? Done : Stay;
    }

    [Fact]
    public void TicksEntriesAndTransitionsDoNotAllocate()
    {
        var machine = new StateMachine<Probe>("ping", new Probe());
        machine.Add("ping", new PingState());
        machine.Add("pong", new PongState());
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
