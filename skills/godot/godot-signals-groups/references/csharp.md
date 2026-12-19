# Signals and groups in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md`, `references/built-in-signals.md` and
`references/signal-patterns.md` in C#, under the same headings. Read this when the project has
a `.csproj` next to `project.godot`. Targets Godot 4.8 .NET with .NET 10.

Contents: C# events, Connect() and SignalName · editor connections · 1. emit upward ·
2. one-shot and bound arguments · 3. groups · 4. headless test · 5. a value that announces ·
catalog signals from C# · events with no signal · connection flags · bind vs unbind · custom
signals · awaiting with a timeout · disconnecting safely · groups API · global event bus ·
C# gotchas

## C# events, Connect() and SignalName

| GDScript | C# |
|---|---|
| `signal died` / `signal hit(amount: int)` | `[Signal] public delegate void DiedEventHandler();` / `HitEventHandler(int amount)` |
| `died.emit()` | `EmitSignal(SignalName.Died)`, or the generated `EmitSignalDied()` inside the class |
| `area.body_entered.connect(_on_body)` | `area.BodyEntered += OnBody;` |
| `sig.connect(cb, CONNECT_ONE_SHOT)` | `Connect(SignalName.Died, Callable.From(OnDied), (uint)ConnectFlags.OneShot)` |
| `await anim.animation_finished` | `await ToSignal(anim, AnimationPlayer.SignalName.AnimationFinished)` |
| `call_group("enemies", "freeze")` | `CallGroup("enemies", Enemy.MethodName.Freeze)` |

Two kinds of `+=` behave differently in 4.8:

- **Engine signals** (`BodyEntered`, `Pressed`, `Timeout`): `+=` makes a Godot connection.
  Godot removes it when the receiving node is freed, if the handler is a method or a lambda
  that captures nothing but `this`. Adding the same method twice logs "already connected".
- **Your `[Signal]` events**: `+=` adds to a plain C# event on the emitter. Godot never removes
  it, a second `+=` adds a second call, and `GetSignalConnectionList()` shows one entry
  however many handlers there are. Unsubscribe in `_ExitTree()` unless the emitter dies first
  (a child), or use `Connect()`, which gives Godot's lifetime rules and flags.

## Editor connections to C# methods

A `[connection]` names the C# method exactly as written, in PascalCase:

```ini
[connection signal="pressed" from="UI/StartButton" to="." method="OnStartPressed"]
```

The engine signal keeps its snake_case name (`pressed`); a `[Signal]` declared in C# is
listed under its C# name (`Collected`).

## 1. Emit upward, connect from the parent

```csharp
// Coin.cs (reusable pickup; knows nothing about the player or HUD)
using Godot;

public partial class Coin : Area2D
{
    [Signal] public delegate void CollectedEventHandler(int value);

    public override void _Ready()
    {
        BodyEntered += OnBodyEntered;
    }

    private void OnBodyEntered(Node2D body)
    {
        if (body.IsInGroup("player"))
        {
            EmitSignal(SignalName.Collected, 10);
            QueueFree();
        }
    }
}
```

```csharp
// Level.cs (the parent wires coins to game state)
using Godot;

public partial class Level : Node2D
{
    public override void _Ready()
    {
        foreach (Node node in GetTree().GetNodesInGroup("coins"))
        {
            if (node is Coin coin)
                coin.Collected += OnCoinCollected;   // coins die before the level: no -= needed
        }
    }

    private void OnCoinCollected(int value)
    {
        GetNode<GameState>("/root/GameState").AddScore(value);
    }
}
```

## 2. One-shot and bound arguments

```csharp
public override void _Ready()
{
    // += takes no flags: Connect() does.
    GetNode("Door").Connect(Door.SignalName.Opened, Callable.From(OnDoorOpened), (uint)ConnectFlags.OneShot);
    // C# Callable has no bind(): a lambda adds the argument. It captures only this,
    // so Godot still removes the connection when this node is freed.
    GetNode<Button>("RedButton").Pressed += () => OnButton("red");
}

private void OnButton(string color)
{
    GD.Print($"Pressed the {color} button");
}
```

## 3. Groups: broadcast to many nodes

```csharp
public void PauseAllEnemies()
{
    // A C# method is called by its C# name; "set_paused" would skip every C# enemy silently.
    GetTree().CallGroup("enemies", Enemy.MethodName.SetPaused, true);
}
```

## 4. Headless test that a signal reaches its handler once

With `godot-csharp-headless-testing`'s runner copied to `res://tests/GodotTestRunner.cs`:

```csharp
// res://tests/SignalTests.cs
using System.Threading.Tasks;
using Godot;

public class SignalTests
{
    [GodotTest]
    public static async Task CoinScoresOnce(TestContext t)
    {
        Node level = t.Load<PackedScene>("res://level.tscn").Instantiate();
        t.Scratch.AddChild(level);                   // Level._Ready() subscribes to the coins
        await t.ProcessFrames(1);
        var coin = (Coin)t.Tree.GetFirstNodeInGroup("coins");
        var state = t.Tree.Root.GetNode<GameState>("GameState");
        int before = state.Score;
        // C# event handlers do not show in GetSignalConnectionList(): check the effect.
        coin.EmitSignal(Coin.SignalName.Collected, 10);
        t.Equal(before + 10, state.Score, "one emission scores once");
    }
}
```

Run `dotnet build`, then `godot --headless --path . --script res://tests/GodotTestRunner.cs`.

## 5. A value that announces its changes

```csharp
// Health.cs: the HUD and the death logic listen; Health calls neither of them.
using Godot;

[GlobalClass]
public partial class Health : Node
{
    [Signal] public delegate void ChangedEventHandler(int current, int maximum);
    [Signal] public delegate void DepletedEventHandler();

    [Export] public int Maximum { get; set; } = 5;

    private int _current;

    public int Current
    {
        get => _current;
        set
        {
            int clamped = Mathf.Clamp(value, 0, Maximum);
            if (clamped == _current)
                return;                   // no signal when nothing changed
            _current = clamped;
            EmitSignal(SignalName.Changed, _current, Maximum);
            if (_current == 0)
                EmitSignal(SignalName.Depleted);
        }
    }

    public override void _Ready()
    {
        Current = Maximum;
    }
}
```

```csharp
// HealthBar.cs: subscribe, then read the value once, because the first emission may be over.
using Godot;

public partial class HealthBar : ProgressBar
{
    [Export] public Health Health { get; set; }

    public override void _EnterTree()
    {
        Health.Changed += OnHealthChanged;
        OnHealthChanged(Health.Current, Health.Maximum);
    }

    // Changed is a C# event that Godot never unsubscribes; without this, a Health that
    // outlives the bar calls into a freed node.
    public override void _ExitTree()
    {
        Health.Changed -= OnHealthChanged;
    }

    private void OnHealthChanged(int current, int maximum)
    {
        MaxValue = maximum;
        SetValueNoSignal(current);        // does not fire this bar's own ValueChanged
    }
}
```

For data shared by many nodes, put the setter on a `Resource` and call `EmitChanged()`;
holders subscribe to its `Changed` event.

## Catalog signals from C#

Every signal in `references/built-in-signals.md` is an event with the PascalCase name
(`tree_exited` → `TreeExited`, `animation_looped` → `AnimationLooped`), and each class has
matching `SignalName` constants for `Connect()` and `ToSignal()`. The catalog's examples:

```csharp
using System.Threading.Tasks;
using Godot;

public partial class WaveSpawner : Node2D
{
    public int Alive { get; private set; }

    public override void _Ready()
    {
        GetWindow().FocusExited += PauseGame;    // auto-pause on Alt+Tab
    }

    public void Track(Node enemy)
    {
        Alive++;
        enemy.TreeExited += OnEnemyGone;         // also fires on QueueFree()
    }

    public async Task WaitUntilReady(Node node)
    {
        if (!node.IsNodeReady())
            await ToSignal(node, Node.SignalName.Ready);
    }

    private void OnEnemyGone() => Alive--;

    private void PauseGame() => GetTree().Paused = true;
}
```

## Events with no signal: notifications and callbacks

```csharp
public override void _Ready()
{
    GetTree().AutoAcceptQuit = false;    // closing the window now only sends the notification
}

public override void _Notification(int what)
{
    if (what == NotificationWMCloseRequest)
    {
        SaveGame();
        GetTree().Quit();
    }
}
```

The other notifications in the table are `Node` constants with the same PascalCase spelling
(`NotificationApplicationPaused`, `NotificationTranslationChanged`).

## Connection flags

```csharp
using Godot;

public partial class FlagExamples : Node
{
    public int Timeouts { get; private set; }
    public Button LastPressed { get; private set; }

    public void Wire(Timer timer, Button button)
    {
        timer.Connect(Timer.SignalName.Timeout, Callable.From(OnTimeout),
            (uint)(ConnectFlags.OneShot | ConnectFlags.Deferred));
        // AppendSourceObject (4.5+): the emitter arrives as the last argument.
        button.Connect(BaseButton.SignalName.Pressed, Callable.From<Button>(OnAnyPressed),
            (uint)ConnectFlags.AppendSourceObject);
    }

    private void OnTimeout() => Timeouts++;

    private void OnAnyPressed(Button source) => LastPressed = source;
}
```

`ConnectFlags.Persist` and `ConnectFlags.ReferenceCounted` are the other two flags.

## bind vs unbind

C#'s `Callable` has neither: a lambda does both jobs. `Callable.From(() => OnButton("red"))`
adds an argument, and `health.Changed += (current, maximum) => Refresh();` drops them.

## Custom signals with typed arguments

```csharp
using Godot;
using Godot.Collections;

public partial class Stats : Node
{
    [Signal] public delegate void StatChangedEventHandler(string statName, int oldValue, int newValue);

    private readonly Dictionary<string, int> _stats = new();

    public void SetStat(string stat, int value)
    {
        int old = _stats.TryGetValue(stat, out int current) ? current : 0;
        _stats[stat] = value;
        EmitSignalStatChanged(stat, old, value);   // generated from the delegate: typed arguments
    }
}
```

`EmitSignal(SignalName.StatChanged, ...)` takes `Variant`s and checks nothing: a string where
an `int` is declared reaches the handler as `0`. The generated `EmitSignal<Name>()` method is
`protected`, so it exists only inside the class.

## Awaiting a signal with a timeout

```csharp
using System.Threading.Tasks;
using Godot;

public partial class SignalRace : Node
{
    // True if `signal` fired on `source` within `seconds`, false on timeout.
    public async Task<bool> AwaitSignalOrTimeout(GodotObject source, StringName signal, double seconds)
    {
        Task fired = Wait(ToSignal(source, signal));
        Task timeout = Wait(ToSignal(GetTree().CreateTimer(seconds), SceneTreeTimer.SignalName.Timeout));
        return await Task.WhenAny(fired, timeout) == fired;
    }

    private static async Task Wait(SignalAwaiter awaiter) => await awaiter;
}

// Usage: if (!await race.AwaitSignalOrTimeout(door, Door.SignalName.Opened, 2.0)) GD.Print("door stuck");
```

`ToSignal()` works for a signal with any number of arguments, and races may overlap. Each
wait is a one-shot connection: the loser stays connected until its signal fires once or its
emitter is freed, so a signal that may never fire keeps one idle connection.

## Disconnecting safely

For a `Connect()`-made connection:

```csharp
public void StopListening(Timer timer, Callable callback)
{
    if (timer.IsConnected(Timer.SignalName.Timeout, callback))
        timer.Disconnect(Timer.SignalName.Timeout, callback);
}
```

For `+=`, keep the exact delegate and `-=` it. A lambda that captures a local variable gets a
compiler-made `Target`, so Godot cannot tie it to the node and never removes it:

```csharp
using System;
using Godot;

public partial class TimerWatcher : Node
{
    [Export] public Timer Timer { get; set; }

    public int Ticks { get; private set; }

    private Action _onTimeout;   // the delegate that was added, so -= can remove it

    public override void _EnterTree()
    {
        int step = 1;
        _onTimeout = () => Ticks += step;   // captures step: no automatic disconnection
        Timer.Timeout += _onTimeout;
    }

    public override void _ExitTree()
    {
        Timer.Timeout -= _onTimeout;
    }
}
```

## Groups: full API

```csharp
public void GroupApiTour()
{
    AddToGroup("saveable");                                    // optional 2nd argument: persistent
    bool member = IsInGroup("saveable");
    Godot.Collections.Array<Node> all = GetTree().GetNodesInGroup("saveable");
    Node player = GetTree().GetFirstNodeInGroup("player");    // first match or null
    GetTree().CallGroup("enemies", CanvasItem.MethodName.Hide);   // engine methods keep snake_case names
    GetTree().SetGroup("enemies", CanvasItem.PropertyName.Modulate, Colors.Red);   // set a property on all
    RemoveFromGroup("saveable");
}
```

`CallGroupFlags((long)SceneTree.GroupCallFlags.Deferred, "enemies", ...)` is the flag variant.

## Global event bus (autoload)

```csharp
// Events.cs (autoload). Emit: events.EmitSignal(Events.SignalName.PlayerDied).
// Listen: events.PlayerDied += OnPlayerDied in _EnterTree, and -= in _ExitTree.
using Godot;

public partial class Events : Node
{
    [Signal] public delegate void PlayerDiedEventHandler();
    [Signal] public delegate void LevelCompletedEventHandler(int levelId);
}
```

Fetch it with `GetNode<Events>("/root/Events")`. The bus outlives every listener, so each
`+=` needs its `-=`.

## C# gotchas

- **`ObjectDisposedException` inside a handler after its node was freed** → it was added with
  `+=` to a `[Signal]` event, which Godot never unsubscribes, or it is a lambda that captures
  a local variable. `-=` it in `_ExitTree()` (Pattern 5), or connect with `Connect()` and a
  method.
- **`Signal 'pressed' is already connected to given callable 'Delegate::Invoke'`** → the same
  method was added twice to an engine signal. On a `[Signal]` event the second `+=` is
  accepted silently and the handler runs twice.
- **`Attempt to disconnect a nonexistent connection`** → `-=` on an engine signal for a
  handler that is not connected. On a `[Signal]` event it is a silent no-op.
- **A test that counts `GetSignalConnectionList()` passes with two handlers** → `+=` handlers
  on a `[Signal]` event share one Godot connection. Emit and count the effect (Pattern 4).
- **`CallGroup("enemies", "set_paused", true)` does nothing, with no error** → C# methods keep
  their C# names. Use `Enemy.MethodName.SetPaused`.
- **`error GD0201: The name of the delegate ... must end with 'EventHandler'`** → name the
  delegate `DiedEventHandler`; the event is `Died`. `GD0202` means a parameter type that a
  `Variant` cannot carry, such as `List<int>`.
- **A handler gets `0` instead of the value** → `EmitSignal()` converted a wrong-typed
  argument. Use the generated `EmitSignal<Name>()` inside the class.
- **An editor connection never calls the C# method** → `method=` holds a snake_case name such
  as `_on_start_pressed`. Rename it to the C# method name.
