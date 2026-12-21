# Catalog: bug, fix and strict test for each category

Contents: 1. Values outside their range · 2. Saves in the middle of a beat · 3. Events a state
drops · 4. Delayed work that outlives its context · 5. Retry that leaves an encounter locked ·
6. One-shot rewards and dead actors · 7. Content the interpreter skips · 8. Engine defaults that
are not neutral · 9. What _Ready sees

Every section has three C# blocks in the same order: **Bad** (the shape found in a real Godot 4.8
C# game, cut down), **Fixed**, and **Test**. Both versions expose the same members, so the test
compiles against either one. Against Bad it fails with a `FAIL` line that names the broken case;
against Fixed it passes. Copy the test's shape to your own classes. Run tests with
`godot-csharp-headless-testing`'s `GodotTestRunner.cs`; `TestContext` (`t`) comes from there.

## 1. Values outside their range

Found as: a fire interval computed from an upgrade level. It only stays positive because the shop
and the save loader cap the level at 3. That cap lives in two other files.

Bad:

```csharp
using Godot;

public static class FireRate
{
    public const int MaxLevel = 3;
    public const float BaseInterval = 0.18f;
    public const float StepPerLevel = 0.15f;

    // The level comes from the save file and the shop; nothing here limits it.
    public static float Interval(int level) =>
        Mathf.Max(0.03f, BaseInterval * (1.0f - StepPerLevel * level));
}
```

Fixed:

```csharp
using Godot;

public static class FireRate
{
    public const int MaxLevel = 3;
    public const float BaseInterval = 0.18f;
    public const float StepPerLevel = 0.15f;

    // The formula owns its domain: a level outside 0..MaxLevel acts like the nearest valid one.
    public static float Interval(int level)
    {
        int clamped = Mathf.Clamp(level, 0, MaxLevel);
        return BaseInterval * (1.0f - StepPerLevel * clamped);
    }
}
```

Test:

```csharp
public class FireRateTests
{
    [GodotTest]
    public static void IntervalHoldsOverTheWholeDomain(TestContext t)
    {
        // The formula's own precondition, checked where the constants live.
        t.Check(1.0f - FireRate.StepPerLevel * FireRate.MaxLevel > 0.0f, "MaxLevel * StepPerLevel < 1");
        float previous = float.MaxValue;
        for (int level = 0; level <= FireRate.MaxLevel; level++)
        {
            float interval = FireRate.Interval(level);
            t.Check(interval > 0.0f && float.IsFinite(interval), $"level {level}: positive and finite");
            t.Check(interval < previous, $"level {level}: every upgrade shortens the interval");
            previous = interval;
        }
        // Outside the domain: a corrupted save, a shop bug, an old save from a build with a higher cap.
        foreach (int level in new[] { int.MinValue, -100, -1 })
            t.Equal(FireRate.Interval(0), FireRate.Interval(level), $"level {level} acts like 0");
        foreach (int level in new[] { FireRate.MaxLevel + 1, 100, int.MaxValue })
            t.Equal(FireRate.Interval(FireRate.MaxLevel), FireRate.Interval(level), $"level {level} acts like the cap");
    }
}
```

## 2. Saves in the middle of a beat

Found as: "relay online" triggered an autosave. The trigger that opened the gate ran after the
save, so a player who quit before the next save point and pressed Continue found the only road
to the next district closed for good.

Bad:

```csharp
using System;
using System.Collections.Generic;
using System.Text.Json;

public sealed class Campaign
{
    public HashSet<string> RelaysOnline { get; } = new();
    public HashSet<string> OpenGates { get; } = new();   // written when a gate's trigger fires
    public string LastSave { get; private set; } = "";
    public event Action<string> Triggered;

    public Campaign() => Triggered += channel => OpenGates.Add(channel);

    public void CompleteRelay(string id)
    {
        RelaysOnline.Add(id);
        LastSave = Save();                  // the autosave listens to "relay online"...
        Triggered?.Invoke("relay_" + id);   // ...and runs before the gate this relay opens
    }

    public bool GateOpen(string channel) => OpenGates.Contains(channel);

    public string Save() => JsonSerializer.Serialize(new[] { RelaysOnline, OpenGates });

    public static Campaign Load(string json)
    {
        var sets = JsonSerializer.Deserialize<List<string>[]>(json);
        var campaign = new Campaign();
        campaign.RelaysOnline.UnionWith(sets[0]);
        campaign.OpenGates.UnionWith(sets[1]);
        return campaign;
    }
}
```

Fixed:

```csharp
using System;
using System.Collections.Generic;
using System.Text.Json;

public sealed class Campaign
{
    public HashSet<string> RelaysOnline { get; } = new();
    public string LastSave { get; private set; } = "";
    public event Action<string> Triggered;

    public void CompleteRelay(string id)
    {
        if (!RelaysOnline.Add(id))
            return;
        Triggered?.Invoke("relay_" + id);   // the whole beat runs first...
        LastSave = Save();                  // ...then the save, at a quiet point
    }

    // Derived from the one source of truth, so a loaded game cannot disagree with it.
    public bool GateOpen(string channel) =>
        channel.StartsWith("relay_") && RelaysOnline.Contains(channel["relay_".Length..]);

    public string Save() => JsonSerializer.Serialize(RelaysOnline);

    public static Campaign Load(string json)
    {
        var campaign = new Campaign();
        campaign.RelaysOnline.UnionWith(JsonSerializer.Deserialize<List<string>>(json));
        return campaign;
    }
}
```

Test:

```csharp
public class CampaignTests
{
    static readonly string[] Relays = { "market", "docks", "plant" };
    static readonly string[] Channels = { "relay_market", "relay_docks", "relay_plant", "tutorial" };

    [GodotTest]
    public static void EveryAutosaveReloadsIntoTheSameWorld(TestContext t)
    {
        var live = new Campaign();
        foreach (string relay in Relays)
        {
            live.CompleteRelay(relay);
            Campaign loaded = Campaign.Load(live.LastSave);   // quit right after the autosave, then Continue
            foreach (string channel in Channels)
                t.Equal(live.GateOpen(channel), loaded.GateOpen(channel), $"after {relay}: gate {channel}");
        }
    }
}
```

## 3. Events a state drops

Found as: the final dialogue could open while the game was paused or the player was dying.
Paused, Dying and GameOver had no case for "game won", so the win was ignored, but the save was
deleted anyway.

Bad:

```csharp
public enum Flow { Title, Playing, Paused, Dialogue, Dying, GameOver, Victory }

public enum FlowEvent { Pause, DialogueStarted, DialogueFinished, PlayerDied, GameWon }

public sealed class GameFlowMachine
{
    public Flow State { get; private set; }

    public GameFlowMachine(Flow start = Flow.Title) => State = start;

    // Each state handles the events its author thought of; everything else is dropped silently.
    public void Send(FlowEvent e)
    {
        switch (State)
        {
            case Flow.Playing:
                State = e switch
                {
                    FlowEvent.Pause => Flow.Paused,
                    FlowEvent.DialogueStarted => Flow.Dialogue,
                    FlowEvent.PlayerDied => Flow.Dying,
                    FlowEvent.GameWon => Flow.Victory,
                    _ => State,
                };
                break;
            case Flow.Paused when e == FlowEvent.Pause:
                State = Flow.Playing;
                break;
            case Flow.Dialogue:
                if (e == FlowEvent.DialogueFinished)
                    State = Flow.Playing;
                else if (e == FlowEvent.PlayerDied)
                    State = Flow.Dying;
                else if (e == FlowEvent.GameWon)
                    State = Flow.Victory;
                break;
        }
    }
}
```

Fixed:

```csharp
public enum Flow { Title, Playing, Paused, Dialogue, Dying, GameOver, Victory }

public enum FlowEvent { Pause, DialogueStarted, DialogueFinished, PlayerDied, GameWon }

public sealed class GameFlowMachine
{
    public Flow State { get; private set; }

    public GameFlowMachine(Flow start = Flow.Title) => State = start;

    public void Send(FlowEvent e)
    {
        // Events that end the run are decided before any per-state rule, so no state can drop them.
        if (e == FlowEvent.GameWon && State is not (Flow.Title or Flow.Victory))
        {
            State = Flow.Victory;
            return;
        }
        switch (State)
        {
            case Flow.Playing:
                State = e switch
                {
                    FlowEvent.Pause => Flow.Paused,
                    FlowEvent.DialogueStarted => Flow.Dialogue,
                    FlowEvent.PlayerDied => Flow.Dying,
                    _ => State,
                };
                break;
            case Flow.Paused when e == FlowEvent.Pause:
                State = Flow.Playing;
                break;
            case Flow.Dialogue:
                if (e == FlowEvent.DialogueFinished)
                    State = Flow.Playing;
                else if (e == FlowEvent.PlayerDied)
                    State = Flow.Dying;
                break;
        }
    }
}
```

Test:

```csharp
using System;

public class GameFlowTests
{
    // Every (state, event) pair, each checked against the rule that applies to it.
    [GodotTest]
    public static void EveryStateAnswersEveryEvent(TestContext t)
    {
        foreach (Flow state in Enum.GetValues<Flow>())
        {
            foreach (FlowEvent e in Enum.GetValues<FlowEvent>())
            {
                var flow = new GameFlowMachine(state);
                flow.Send(e);
                string label = $"{state} + {e}";
                if (state is Flow.Title or Flow.Victory)
                    t.Equal(state, flow.State, label + ": menus ignore run events");
                else if (e == FlowEvent.GameWon)
                    t.Equal(Flow.Victory, flow.State, label + ": a win is never lost");
                else if (e == FlowEvent.PlayerDied && state is Flow.Playing or Flow.Dialogue)
                    t.Equal(Flow.Dying, flow.State, label);
                else if (e == FlowEvent.Pause && state is Flow.Playing or Flow.Paused)
                    t.Equal(state == Flow.Playing ? Flow.Paused : Flow.Playing, flow.State, label);
            }
        }
    }
}
```

## 4. Delayed work that outlives its context

Found as: `CreateTimer(1.6)` after the boss fell kept counting with the game paused, and opened the
ending dialogue over the pause menu. Missiles already in flight killed the player after the boss
was dead.

Bad:

```csharp
using Godot;

// A mortar: a warning now, the blast after Delay seconds.
public partial class Mortar : Node3D
{
    public static int Blasts;   // stands in for the damage a real game would deal
    [Export] public double Delay { get; set; } = 0.3;

    public void Launch()
    {
        // processAlways defaults to true: this timer runs while the game is paused, and the
        // lambda still runs after the mortar is freed.
        GetTree().CreateTimer(Delay).Timeout += () => Blasts++;
    }
}
```

Fixed:

```csharp
using Godot;

public partial class Mortar : Node3D
{
    public static int Blasts;
    [Export] public double Delay { get; set; } = 0.3;

    public void Launch()
    {
        // A child Timer pauses with the mortar and is freed with it.
        var fuse = new Timer { WaitTime = Delay, OneShot = true, ProcessCallback = Timer.TimerProcessCallback.Physics };
        AddChild(fuse);
        fuse.Timeout += Explode;
        fuse.Start();
    }

    private void Explode() => Blasts++;
}
```

Test:

```csharp
using System.Threading.Tasks;

public class MortarTests
{
    static Mortar Arm(TestContext t)
    {
        Mortar.Blasts = 0;
        var mortar = new Mortar { Delay = 0.2 };
        t.Scratch.AddChild(mortar);
        mortar.Launch();
        return mortar;
    }

    [GodotTest]
    public static async Task NoBlastWhilePaused(TestContext t)
    {
        Arm(t);
        t.Tree.Paused = true;
        try
        {
            await t.Seconds(0.5);   // TestContext.Seconds keeps counting while paused
            t.Equal(0, Mortar.Blasts, "no blast while paused");
        }
        finally
        {
            t.Tree.Paused = false;
        }
        await t.Seconds(0.4);
        t.Equal(1, Mortar.Blasts, "the blast lands after resuming");
    }

    [GodotTest]
    public static async Task NoBlastAfterTheOwnerIsFreed(TestContext t)
    {
        // Interrupt at several points of the window, not just one.
        foreach (double after in new[] { 0.0, 0.05, 0.15 })
        {
            Mortar mortar = Arm(t);
            await t.Seconds(after);
            mortar.QueueFree();
            await t.Seconds(0.4);
            t.Equal(0, Mortar.Blasts, $"freed after {after}s: no blast");
        }
    }
}
```

## 5. Retry that leaves an encounter locked

Found as: entering the arena fired a one-shot trigger that locked the walls. Every checkpoint was
outside the arena, so after Retry the player stood in front of locked walls with the boss still
fighting inside.

Bad:

```csharp
public sealed class Arena
{
    public bool DoorsLocked { get; private set; }
    public bool PlayerInside { get; private set; }
    public bool FightRunning { get; private set; }
    private bool _entryArmed = true;

    public bool TryEnter()
    {
        if (DoorsLocked)
            return false;            // locked doors keep the player out
        PlayerInside = true;
        if (_entryArmed)
        {
            _entryArmed = false;     // one-shot trigger
            DoorsLocked = true;
            FightRunning = true;
        }
        return true;
    }

    // Retry puts the player at the last checkpoint, which is outside; nothing else changes.
    public void Respawn() => PlayerInside = false;
}
```

Fixed:

```csharp
public sealed class Arena
{
    public bool DoorsLocked { get; private set; }
    public bool PlayerInside { get; private set; }
    public bool FightRunning { get; private set; }
    private bool _entryArmed = true;

    public bool TryEnter()
    {
        if (DoorsLocked)
            return false;
        PlayerInside = true;
        if (_entryArmed)
        {
            _entryArmed = false;
            DoorsLocked = true;
            FightRunning = true;
        }
        return true;
    }

    // The lock belongs to the fight: a respawn outside undoes both and re-arms the entry.
    public void Respawn()
    {
        PlayerInside = false;
        if (!FightRunning)
            return;
        FightRunning = false;
        DoorsLocked = false;
        _entryArmed = true;
    }
}
```

Test:

```csharp
public class ArenaTests
{
    [GodotTest]
    public static void RetryCanAlwaysFinishTheFight(TestContext t)
    {
        // Die zero, one and two times inside, retry, walk back in.
        for (int deaths = 0; deaths <= 2; deaths++)
        {
            var arena = new Arena();
            for (int i = 0; i < deaths; i++)
            {
                arena.TryEnter();
                arena.Respawn();
            }
            bool entered = arena.TryEnter();
            t.Check(entered && arena.PlayerInside && arena.FightRunning, $"after {deaths} deaths: back in a running fight");
        }
    }
}
```

## 6. One-shot rewards and dead actors

Found as: talking to the guide again replayed the intro. Each replay added trust, which unlocked a
special ending without earning it, and reset the objective to the finished tutorial. A charge
station healed the player's sliding corpse on the game-over screen.

Bad:

```csharp
using System.Collections.Generic;

public sealed class Run
{
    public int Health = 100;
    public int MaxHealth = 100;
    public double Trust;
    public string Objective = "";
    public readonly HashSet<string> Done = new();
    public bool Alive => Health > 0;
}

public static class Interactions
{
    // Talking to the guide plays the intro: +1 trust and the first objective.
    public static void TalkToGuide(Run run)
    {
        run.Trust += 1;
        run.Objective = "Break the barricade";
    }

    // A charge station heals whoever touches it.
    public static void TouchStation(Run run) => run.Health = run.MaxHealth;
}
```

Fixed:

```csharp
using System.Collections.Generic;

public sealed class Run
{
    public int Health = 100;
    public int MaxHealth = 100;
    public double Trust;
    public string Objective = "";
    public readonly HashSet<string> Done = new();
    public bool Alive => Health > 0;
}

public static class Interactions
{
    public static void TalkToGuide(Run run)
    {
        if (!run.Alive || !run.Done.Add("intro"))
            return;              // the reward belongs to the first conversation only
        run.Trust += 1;
        run.Objective = "Break the barricade";
    }

    public static void TouchStation(Run run)
    {
        if (!run.Alive)
            return;              // a body sliding into the station is not a visit
        run.Health = run.MaxHealth;
    }
}
```

Test:

```csharp
using System;

public class InteractionTests
{
    static string Snapshot(Run r) => $"{r.Health}|{r.Trust}|{r.Objective}|{string.Join(",", r.Done)}";

    static readonly (string Name, Action<Run> Use)[] OneShot = { ("guide", Interactions.TalkToGuide) };
    static readonly (string Name, Action<Run> Use)[] All = { ("guide", Interactions.TalkToGuide), ("station", Interactions.TouchStation) };

    [GodotTest]
    public static void OneShotRewardsAreIdempotent(TestContext t)
    {
        foreach ((string name, Action<Run> use) in OneShot)
        {
            var run = new Run();
            use(run);
            run.Objective = "Reach the relay";   // the story moved on in between
            string before = Snapshot(run);
            use(run);
            t.Equal(before, Snapshot(run), $"{name}: a second use changes nothing");
        }
    }

    [GodotTest]
    public static void DeadPlayersDoNotInteract(TestContext t)
    {
        foreach ((string name, Action<Run> use) in All)
        {
            var run = new Run { Health = 0 };
            string before = Snapshot(run);
            use(run);
            t.Equal(before, Snapshot(run), $"{name}: no effect on a dead player");
        }
    }
}
```

## 7. Content the interpreter skips

Found as: the dialogue runner checked `end` before showing a node's line. The closing line of all
three endings was never shown. The data validator only counted exits, so every test passed.

Bad:

```csharp
using System.Collections.Generic;

public sealed class ConversationNode
{
    public string Text;   // null: a silent node
    public string Next;
    public bool End;
}

public sealed class ConversationRunner
{
    private readonly Dictionary<string, ConversationNode> _nodes;
    private string _current;

    public List<string> Shown { get; } = new();
    public bool Finished { get; private set; }

    public ConversationRunner(Dictionary<string, ConversationNode> nodes) => _nodes = nodes;

    public void Start(string id) => Goto(id);

    public void Continue()
    {
        if (!Finished)
            Goto(_nodes[_current].Next);
    }

    private void Goto(string id)
    {
        ConversationNode node = _nodes[id];
        _current = id;
        if (node.End)
        {
            Finished = true;      // ends before the node's line is shown
            return;
        }
        if (node.Text != null)
        {
            Shown.Add(node.Text);
            return;               // wait for Continue
        }
        Goto(node.Next);
    }
}
```

Fixed:

```csharp
using System.Collections.Generic;

public sealed class ConversationNode
{
    public string Text;
    public string Next;
    public bool End;
}

public sealed class ConversationRunner
{
    private readonly Dictionary<string, ConversationNode> _nodes;
    private string _current;

    public List<string> Shown { get; } = new();
    public bool Finished { get; private set; }

    public ConversationRunner(Dictionary<string, ConversationNode> nodes) => _nodes = nodes;

    public void Start(string id) => Goto(id);

    // The last line waits for Continue like any other; then the conversation ends.
    public void Continue()
    {
        if (Finished)
            return;
        if (_nodes[_current].End)
            Finished = true;
        else
            Goto(_nodes[_current].Next);
    }

    private void Goto(string id)
    {
        ConversationNode node = _nodes[id];
        _current = id;
        if (node.Text != null)
        {
            Shown.Add(node.Text);
            return;
        }
        if (node.End)
            Finished = true;
        else
            Goto(node.Next);
    }
}
```

Test:

```csharp
using System.Collections.Generic;

public class ConversationCoverageTests
{
    // In a project, build this from every dialogue file instead of a literal.
    static Dictionary<string, ConversationNode> Graph() => new()
    {
        ["start"] = new ConversationNode { Text = "Hello", Next = "silent" },
        ["silent"] = new ConversationNode { Next = "bye" },
        ["bye"] = new ConversationNode { Text = "See you", End = true },
    };

    [GodotTest]
    public static void EveryAuthoredLineIsShown(TestContext t)
    {
        Dictionary<string, ConversationNode> graph = Graph();
        var shown = new HashSet<string>();
        foreach (string start in graph.Keys)
        {
            var runner = new ConversationRunner(graph);
            runner.Start(start);
            for (int guard = 0; !runner.Finished && guard < 100; guard++)
                runner.Continue();
            t.Check(runner.Finished, $"from {start}: the conversation ends");
            shown.UnionWith(runner.Shown);
        }
        foreach ((string id, ConversationNode node) in graph)
            if (node.Text != null)
                t.Check(shown.Contains(node.Text), $"node {id}: \"{node.Text}\" is shown");
    }
}
```

## 8. Engine defaults that are not neutral

Found as: actions built in code with `new InputEventJoypadButton { ButtonIndex = ... }` only
answered the first pad. An event's `Device` starts at 0, and an action event with device 0
matches device 0 only. The Input Map editor saves -1, "All Devices".

Bad:

```csharp
using Godot;

public static class Bindings
{
    // The project has no [input] section: actions are built at startup.
    public static void AddJump()
    {
        if (InputMap.HasAction("jump"))
            InputMap.EraseAction("jump");
        InputMap.AddAction("jump");
        InputMap.ActionAddEvent("jump", new InputEventKey { PhysicalKeycode = Key.Space });
        InputMap.ActionAddEvent("jump", new InputEventJoypadButton { ButtonIndex = JoyButton.A });
    }
}
```

Fixed:

```csharp
using Godot;

public static class Bindings
{
    public const int AllDevices = -1;   // what the Input Map editor saves as "All Devices"

    public static void AddJump()
    {
        if (InputMap.HasAction("jump"))
            InputMap.EraseAction("jump");
        InputMap.AddAction("jump");
        InputMap.ActionAddEvent("jump", new InputEventKey { PhysicalKeycode = Key.Space });
        InputMap.ActionAddEvent("jump", new InputEventJoypadButton { ButtonIndex = JoyButton.A, Device = AllDevices });
    }
}
```

Test:

```csharp
using Godot;

public class InputBindingTests
{
    [GodotTest]
    public static void EveryPadTriggersTheAction(TestContext t)
    {
        Bindings.AddJump();
        foreach (int device in new[] { 0, 1, 2, 7 })
        {
            var press = new InputEventJoypadButton { Device = device, ButtonIndex = JoyButton.A, Pressed = true };
            t.Check(press.IsAction("jump"), $"pad {device} jumps");
        }
        t.Check(new InputEventKey { PhysicalKeycode = Key.Space, Pressed = true }.IsAction("jump"), "the keyboard jumps");
        t.Check(!new InputEventJoypadButton { Device = 1, ButtonIndex = JoyButton.B, Pressed = true }.IsAction("jump"), "B does not jump");
    }
}
```

## 9. What _Ready sees

Found as: a spawn effect played its sound from `_Ready`, but the spawner set `GlobalPosition` after
`AddChild`. `_Ready` runs inside `AddChild`, so the sound always came from the parent's origin,
(0,0,0). The audio code took that position as "no position" and played the sound as UI.

Bad:

```csharp
using Godot;

public partial class SpawnFlash : Node3D
{
    public static Vector3 LastSoundAt;   // stands in for Events.Sound("teleport", GlobalPosition)

    public override void _Ready() => LastSoundAt = GlobalPosition;

    public static SpawnFlash Spawn(Node3D parent, Vector3 at)
    {
        var flash = new SpawnFlash();
        parent.AddChild(flash);      // _Ready runs here, at the parent's origin...
        flash.GlobalPosition = at;   // ...and only then the node moves
        return flash;
    }
}
```

Fixed:

```csharp
using Godot;

public partial class SpawnFlash : Node3D
{
    public static Vector3 LastSoundAt;

    public override void _Ready() => LastSoundAt = GlobalPosition;

    public static SpawnFlash Spawn(Node3D parent, Vector3 at)
    {
        // What _Ready reads is set before the node enters the tree.
        var flash = new SpawnFlash { Position = parent.ToLocal(at) };
        parent.AddChild(flash);
        return flash;
    }
}
```

Test:

```csharp
using Godot;

public class SpawnOrderTests
{
    [GodotTest]
    public static void ReadySeesTheSpawnPosition(TestContext t)
    {
        var parent = new Node3D { Position = new Vector3(10, 0, -4) };   // a parent away from the origin
        t.Scratch.AddChild(parent);
        foreach (Vector3 at in new[] { Vector3.Zero, new Vector3(3, 0, 5), new Vector3(-20, 2, 7) })
        {
            SpawnFlash.Spawn(parent, at);
            t.Check(SpawnFlash.LastSoundAt.IsEqualApprox(at), $"spawned at {at}: _Ready saw {SpawnFlash.LastSoundAt}");
        }
    }
}
```
