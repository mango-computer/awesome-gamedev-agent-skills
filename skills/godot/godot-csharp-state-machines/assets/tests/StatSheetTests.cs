// godot-csharp-state-machines stats v1: the stats module's own xUnit suite. Engine-free.
using System;
using System.Collections.Generic;
using System.Linq;
using GameStats;
using Xunit;

namespace GameStats.Tests;

public class StatSheetTests
{
    private sealed class Recorder : IStatObserver
    {
        public readonly List<string> Lines = new();

        public void OnStatChanged(string stat, float value) => Lines.Add($"stat {stat} {value:0.###}");

        public void OnPoolChanged(string pool, float current, float max) => Lines.Add($"pool {pool} {current:0.###}/{max:0.###}");

        public void OnModifierAdded(Modifier modifier, double seconds) => Lines.Add($"added {modifier.Id} {seconds:0.###}");

        public void OnModifierRemoved(Modifier modifier, string reason) => Lines.Add($"removed {modifier.Id} {reason}");

        public void OnStatRemoved(string id) => Lines.Add($"gone {id}");
    }

    private static StatSheet Sheet()
    {
        var stats = new StatSheet();
        stats.Add("speed", 4.5f, min: 0f);
        stats.Add("protection", 0f, min: 0f);
        stats.AddPool("stamina", 100f);
        stats.AddPool("health", 5f);
        return stats;
    }

    private static Modifier Cap() => Modifier.Decorate("carry", "speed", v => MathF.Min(v, 2.5f), source: "carry");

    private static SheetSnapshot ThroughJson(SheetSnapshot snapshot) =>
        System.Text.Json.JsonSerializer.Deserialize<SheetSnapshot>(System.Text.Json.JsonSerializer.Serialize(snapshot));

    [Fact]
    public void ASheetComesBackFromASaveWithItsTimesLeftAndItsDecorators()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 0.5f, 10.0, "pickup", "Boost"));
        stats.Apply(Cap());
        stats.Drain("stamina", 30f);
        stats.SetBase("speed", 5f);
        stats.Tick(3.0);
        SheetSnapshot saved = ThroughJson(stats.Snapshot());

        StatSheet loaded = Sheet();
        Assert.Throws<InvalidOperationException>(() => loaded.Restore(saved));    // a decorator is a function
        Assert.False(loaded.IsActive("boost"));                                    // checked first: nothing changed
        loaded.Restore(saved, m => m.Id == "carry" ? Cap() : null);
        Assert.Equal((2.5f, 70f, 7.0), (loaded["speed"], loaded.Current("stamina"), loaded.Remaining("boost")));
        loaded.Remove("carry");
        Assert.Equal(7.5f, loaded["speed"]);                                       // base 5, +50%
        loaded.Tick(7.0);
        Assert.False(loaded.IsActive("boost"));                                    // it ends on time, not 10 s later
    }

    [Fact]
    public void ARestoreReplacesWhatWasThereAndIsReportedOnTheNextFlush()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 0.5f, 10.0));
        stats.Tick(4.0);
        stats.Drain("health", 2f);
        SheetSnapshot saved = stats.Snapshot();

        StatSheet loaded = Sheet();
        loaded.Apply(new Modifier("slow", "speed", ModifierKind.More, -0.5f));     // what the new game had
        loaded.Flush();
        var recorder = new Recorder();
        loaded.Observe(recorder);
        loaded.Restore(saved);
        Assert.Empty(recorder.Lines);
        loaded.Flush();
        Assert.Contains("removed slow removed", recorder.Lines);
        Assert.Contains("added boost 10", recorder.Lines);                         // its full seconds: a bar's length
        Assert.Contains("pool health 3/5", recorder.Lines);
        Assert.Equal(6.0, loaded.Remaining("boost"), 6);
    }

    [Fact]
    public void ASnapshotWithAStatTheSheetLacksIsRefusedBeforeAnythingChanges()
    {
        StatSheet stats = Sheet();
        stats.AddPool("sanity", 100f);                                             // a feature the new sheet lacks
        stats.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 0.5f, 10.0));
        SheetSnapshot saved = stats.Snapshot();
        StatSheet loaded = Sheet();
        Assert.Throws<KeyNotFoundException>(() => loaded.Restore(saved));
        Assert.False(loaded.IsActive("boost"));
    }

    [Fact]
    public void TheValueIsBasePlusFlatsTimesThePercentsTimesEachMore()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("shoes", "speed", ModifierKind.Flat, 0.5f));
        Assert.Equal(5f, stats["speed"], 4);
        stats.Apply(new Modifier("boots", "speed", ModifierKind.Percent, 0.5f));
        stats.Apply(new Modifier("wind", "speed", ModifierKind.Percent, 0.2f));
        Assert.Equal(8.5f, stats["speed"], 4);                 // 5 × (1 + 0.5 + 0.2)
        stats.Apply(new Modifier("run", "speed", ModifierKind.More, 0.7f));
        stats.Apply(new Modifier("mud", "speed", ModifierKind.More, -0.5f));
        Assert.Equal(7.225f, stats["speed"], 4);               // × 1.7 × 0.5
        foreach (string id in new[] { "shoes", "boots", "wind", "run", "mud" })
            stats.Remove(id);
        Assert.Equal(4.5f, stats["speed"]);
    }

    [Fact]
    public void TheRangeClampsTheValue()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("curse", "protection", ModifierKind.Flat, -3f));
        Assert.Equal(0f, stats["protection"]);
    }

    [Fact]
    public void ADecoratorWrapsTheValueAfterTheOtherModifiers()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("boots", "speed", ModifierKind.Percent, 0.5f));
        Assert.Equal(6.75f, stats["speed"], 4);
        stats.Apply(Modifier.Decorate("carry", "speed", v => MathF.Min(v, 2.7f)));
        Assert.Equal(2.7f, stats["speed"], 4);                 // the boots do not make a carry faster
        stats.Remove("carry");
        Assert.Equal(6.75f, stats["speed"], 4);
        Assert.Throws<ArgumentException>(() => stats.Apply(new Modifier("bad", "speed", ModifierKind.Decorate, 0f)));
    }

    [Fact]
    public void TimedModifiersExpireOnTickAndTheSameIdRestartsTheTime()
    {
        StatSheet stats = Sheet();
        var recorder = new Recorder();
        stats.Observe(recorder);
        var boost = new Modifier("boost", "speed", ModifierKind.Percent, 0.5f, Seconds: 1.0, Source: "pickup");
        stats.Apply(boost);
        stats.Flush();                                         // each Flush() ends a step, as in the game
        stats.Tick(0.6);
        stats.Apply(boost);                                    // picked up again: the time starts over
        stats.Flush();
        Assert.Equal(1.0, stats.Remaining("boost"), 6);
        Assert.Single(stats.Active);
        stats.Tick(0.9);
        stats.Flush();
        Assert.True(stats.IsActive("boost"));
        stats.Tick(0.2);
        stats.Flush();
        Assert.False(stats.IsActive("boost"));
        Assert.Equal(4.5f, stats["speed"]);
        Assert.Equal(new[] { "added boost 1", "removed boost replaced", "added boost 1", "removed boost expired" },
            recorder.Lines.Where(l => !l.StartsWith("pool") && !l.StartsWith("stat")).ToArray());
    }

    [Fact]
    public void AnOwnerRemovesAllOfItsModifiersAtOnce()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("run", "speed", ModifierKind.More, 0.7f, Source: "run"));
        stats.Apply(new Modifier("run_guard", "protection", ModifierKind.Flat, 1f, Source: "run"));
        stats.Apply(new Modifier("boots", "speed", ModifierKind.Percent, 0.5f, Source: "pickup"));
        Assert.Equal(2, stats.RemoveSource("run"));
        Assert.Equal((6.75f, 0f), (stats["speed"], stats["protection"]));
        Assert.Equal(0, stats.RemoveSource("run"));
    }

    [Fact]
    public void PoolsSpendDrainRestoreAndFill()
    {
        StatSheet stats = Sheet();
        Assert.True(stats.Spend("stamina", 30f));
        Assert.False(stats.Spend("stamina", 80f));             // not enough: nothing is taken
        Assert.Equal(70f, stats.Current("stamina"));
        Assert.Equal(70f, stats.Drain("stamina", 100f));
        Assert.Equal(0f, stats.Current("stamina"));
        Assert.Equal(100f, stats.Restore("stamina", 150f));
        stats.Drain("stamina", 10f);
        stats.Fill("stamina");
        Assert.Equal((100f, 100f), (stats.Current("stamina"), stats.Max("stamina")));
    }

    [Fact]
    public void ALowerMaxTakesTheExcessAndAHigherOneDoesNotFillThePool()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("wound", StatSheet.MaxOf("health"), ModifierKind.Flat, -2f));
        Assert.Equal((3f, 3f), (stats.Current("health"), stats.Max("health")));
        stats.Remove("wound");
        Assert.Equal((3f, 5f), (stats.Current("health"), stats.Max("health")));
    }

    [Fact]
    public void ChangesAreReportedOncePerFlush()
    {
        StatSheet stats = Sheet();
        stats.Flush();                                         // the initial values
        var recorder = new Recorder();
        stats.Observe(recorder);
        for (int i = 0; i < 3; i++)
            stats.Drain("stamina", 1f);
        Assert.Empty(recorder.Lines);
        stats.Flush();
        Assert.Equal(new[] { "pool stamina 97/100" }, recorder.Lines);
        stats.Flush();
        Assert.Single(recorder.Lines);
    }

    [Fact]
    public void UnregisterTakesAPoolItsMaxAndTheirModifiersAway()
    {
        StatSheet stats = Sheet();
        stats.AddPool("sanity", 100f);
        stats.Apply(new Modifier("calm", StatSheet.MaxOf("sanity"), ModifierKind.Flat, 20f));
        stats.Flush();
        var recorder = new Recorder();
        stats.Observe(recorder);
        Assert.True(stats.Unregister("sanity"));
        Assert.False(stats.Has("sanity") || stats.Has(StatSheet.MaxOf("sanity")) || stats.IsActive("calm"));
        Assert.False(stats.Unregister("sanity"));
        stats.Flush();
        Assert.Equal(new[] { "removed calm removed", "gone sanity", "gone sanity_max" }, recorder.Lines);
        stats.AddPool("sanity", 100f);                         // back: reported as new, not as gone
        recorder.Lines.Clear();
        stats.Flush();
        Assert.Contains("pool sanity 100/100", recorder.Lines);
        Assert.DoesNotContain("gone sanity", recorder.Lines);
    }

    [Fact]
    public void MistakesFailWithAClearMessage()
    {
        StatSheet stats = Sheet();
        Assert.Contains("no stat \"spede\"", Assert.Throws<KeyNotFoundException>(() => stats["spede"]).Message);
        Assert.Contains("it is a pool", Assert.Throws<KeyNotFoundException>(() => stats["stamina"]).Message);
        Assert.Throws<KeyNotFoundException>(() => stats.Apply(new Modifier("x", "spede", ModifierKind.Flat, 1f)));
        Assert.Throws<ArgumentException>(() => stats.Add("speed", 1f));
        Assert.Throws<KeyNotFoundException>(() => stats.Current("speed"));
    }

    private sealed class Model
    {
        public bool Calm;
    }

    private sealed class FocusFeature : StatFeature<Model>
    {
        public override string Id => "focus";

        public override void Install(StatSheet stats) => stats.AddPool("focus", 10f, start: 0f);

        public override void Tick(Model model, StatSheet stats, double dt)
        {
            if (model.Calm)
                stats.Restore("focus", (float)dt * 2f);
            if (stats.Current("focus") >= 10f)
                stats.Apply(new Modifier("focused", "speed", ModifierKind.More, 0.1f, Source: Id));
        }

        public override void Uninstall(StatSheet stats)
        {
            base.Uninstall(stats);
            stats.Unregister("focus");
        }
    }

    [Fact]
    public void AFeatureIsInjectedByIdRunsItsRuleAndLeavesNothingBehind()
    {
        StatSheet stats = Sheet();
        var model = new Model { Calm = true };
        var features = new StatFeatures<Model>(stats, model);
        Assert.True(features.Add(new FocusFeature()));
        Assert.False(features.Add(new FocusFeature()));
        for (int i = 0; i < 6; i++)
            features.Tick(1.0);
        Assert.Equal((10f, true), (stats.Current("focus"), stats.IsActive("focused")));
        Assert.Equal(4.95f, stats["speed"], 4);
        Assert.True(features.Remove("focus"));
        Assert.Equal((false, false, 4.5f), (stats.Has("focus"), stats.IsActive("focused"), stats["speed"]));
        Assert.False(features.Has("focus"));
    }

    [Fact]
    public void MetricsCountModifierTimeAndHowLowPoolsGot()
    {
        StatSheet stats = Sheet();
        stats.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 0.5f, Seconds: 1.0));
        for (int i = 0; i < 15; i++)
            stats.Tick(0.1);
        stats.Apply(new Modifier("boost", "speed", ModifierKind.Percent, 0.5f, Seconds: 0.4));
        stats.Tick(0.5);                                       // a step longer than what was left counts 0.4
        stats.Drain("stamina", 100f);
        stats.Restore("stamina", 40f);
        stats.Drain("stamina", 40f);
        Assert.Equal((2, 1.4), (stats.Metrics.Applied("boost"), Math.Round(stats.Metrics.Seconds("boost"), 6)));
        Assert.Equal((0f, 2), (stats.Metrics.Lowest("stamina"), stats.Metrics.Emptied("stamina")));
        Assert.Equal(5f, stats.Metrics.Lowest("health"));
    }

    // --- Flush() when listeners change the sheet, and other mistakes -----------------------------

    private sealed class Reacting : IStatObserver
    {
        public Action<string, float> OnPool;

        public void OnStatChanged(string stat, float value) { }

        public void OnPoolChanged(string pool, float current, float max) => OnPool?.Invoke(pool, current);

        public void OnModifierAdded(Modifier modifier, double seconds) { }

        public void OnModifierRemoved(Modifier modifier, string reason) { }

        public void OnStatRemoved(string id) { }
    }

    [Fact]
    public void AListenerThatChangesTheSheetDuringFlushIsHeardOnTheNextFlush()
    {
        StatSheet stats = Sheet();
        stats.Flush();
        var reacting = new Reacting
        {
            OnPool = (pool, current) =>
            {
                if (pool != "stamina" || current > 0f)
                    return;
                stats.Apply(new Modifier("winded", "speed", ModifierKind.Percent, -0.5f, Seconds: 2.0));   // a rule on a signal
                stats.Drain("health", 1f);
            },
        };
        var other = new Recorder();
        stats.Observe(reacting);
        stats.Observe(other);
        stats.Drain("stamina", 100f);
        stats.Flush();                                         // no "collection was modified", nothing lost
        Assert.Equal(new[] { "pool stamina 0/100" }, other.Lines);
        other.Lines.Clear();
        stats.Flush();
        Assert.Equal(new[] { "added winded 2", "stat speed 2.25", "pool health 4/5" }, other.Lines);
    }

    [Fact]
    public void AModifierAddedAndTakenAwayInOneStepIsNotReported()
    {
        StatSheet stats = Sheet();
        stats.Flush();
        var recorder = new Recorder();
        stats.Observe(recorder);
        stats.Apply(new Modifier("blink", "speed", ModifierKind.Flat, 1f, Seconds: 0.01));
        stats.Tick(0.02);                                      // expires in the step it came
        stats.Apply(new Modifier("twice", "speed", ModifierKind.Flat, 1f));
        stats.Apply(new Modifier("twice", "speed", ModifierKind.Flat, 2f));   // replaced before anyone heard of it
        stats.Flush();
        Assert.Equal(new[] { "added twice 0", "stat speed 6.5" }, recorder.Lines);
    }

    [Fact]
    public void AThrowingListenerDoesNotSilenceTheOthers()
    {
        StatSheet stats = Sheet();
        stats.Flush();
        var loud = new Reacting { OnPool = (_, _) => throw new InvalidOperationException("hud") };
        var quiet = new Recorder();
        stats.Observe(loud);
        stats.Observe(quiet);
        stats.Drain("stamina", 10f);
        Assert.Equal("hud", Assert.Throws<InvalidOperationException>(stats.Flush).Message);
        Assert.Equal(new[] { "pool stamina 90/100" }, quiet.Lines);
        stats.Unobserve(loud);
        stats.Flush();
        Assert.Single(quiet.Lines);                            // reported once, not again
    }

    [Fact]
    public void TheMaxOfALivePoolCannotBeUnregisteredAlone()
    {
        StatSheet stats = Sheet();
        var error = Assert.Throws<InvalidOperationException>(() => stats.Unregister("health_max"));
        Assert.Contains("\"health_max\" is the max of the pool \"health\"", error.Message);
        Assert.Equal(5f, stats.Max("health"));
    }

    [Fact]
    public void AmountsThatAreNotFiniteNumbersAreRefused()
    {
        StatSheet stats = Sheet();
        Assert.Throws<ArgumentOutOfRangeException>(() => stats.Drain("health", float.NaN));
        Assert.Throws<ArgumentOutOfRangeException>(() => stats.Restore("health", float.PositiveInfinity));
        Assert.Throws<ArgumentOutOfRangeException>(() => stats.Spend("stamina", float.NaN));
        Assert.Throws<ArgumentOutOfRangeException>(() => stats.SetBase("speed", float.NaN));
        Assert.Throws<ArgumentException>(() => stats.Apply(new Modifier("bad", "speed", ModifierKind.Flat, float.NaN)));
        Assert.Equal((5f, 4.5f), (stats.Current("health"), stats["speed"]));
    }

    [Fact]
    public void ADecoratorThatThrowsStillLeavesItsChangeReported()
    {
        StatSheet stats = Sheet();
        stats.Flush();
        var recorder = new Recorder();
        stats.Observe(recorder);
        Assert.Throws<InvalidOperationException>(() =>
            stats.Apply(Modifier.Decorate("broken", "speed", _ => throw new InvalidOperationException("bug"))));
        stats.Flush();
        Assert.Contains("added broken 0", recorder.Lines);
        Assert.True(stats.IsActive("broken"));
    }

    private sealed class Hook : StatFeature<Model>
    {
        private readonly string _id;
        private readonly Action _tick;

        public Hook(string id, Action tick)
        {
            _id = id;
            _tick = tick;
        }

        public override string Id => _id;

        public override void Install(StatSheet stats) { }

        public override void Tick(Model model, StatSheet stats, double dt) => _tick();
    }

    [Fact]
    public void AFeatureThatRemovesItselfDuringTickDoesNotSkipTheNextOne()
    {
        var features = new StatFeatures<Model>(Sheet(), new Model());
        var ran = new List<string>();
        features.Add(new Hook("once", () =>
        {
            ran.Add("once");
            features.Remove("once");                           // a one-shot rule
        }));
        features.Add(new Hook("every", () => ran.Add("every")));
        features.Tick(0.1);
        features.Tick(0.1);
        Assert.Equal(new[] { "once", "every", "every" }, ran);
    }

    private sealed class Quiet : IStatObserver
    {
        public int Count;

        public void OnStatChanged(string stat, float value) => Count++;

        public void OnPoolChanged(string pool, float current, float max) => Count++;

        public void OnModifierAdded(Modifier modifier, double seconds) => Count++;

        public void OnModifierRemoved(Modifier modifier, string reason) => Count++;

        public void OnStatRemoved(string id) => Count++;
    }

    [Fact]
    public void TicksPoolsAndFlushesDoNotAllocate()
    {
        var quiet = new StatSheet();
        quiet.AddPool("stamina", 100f);
        quiet.Add("speed", 4.5f);
        quiet.Apply(new Modifier("buff", "speed", ModifierKind.Percent, 0.5f, Seconds: 1000.0));
        var listener = new Quiet();
        quiet.Observe(listener);                               // a flush that reports must not allocate either
        for (int i = 0; i < 100; i++)
        {
            quiet.Drain("stamina", 0.1f);
            quiet.Restore("stamina", 0.05f);
            quiet.Tick(0.01);
            quiet.Flush();
        }
        long before = GC.GetAllocatedBytesForCurrentThread();
        for (int i = 0; i < 1000; i++)
        {
            quiet.Drain("stamina", 0.1f);
            quiet.Restore("stamina", 0.05f);
            quiet.Tick(0.01);
            quiet.Flush();
        }
        Assert.Equal(0, GC.GetAllocatedBytesForCurrentThread() - before);
        Assert.True(listener.Count >= 1000);
    }
}
