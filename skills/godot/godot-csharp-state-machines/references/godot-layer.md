# The Godot layer: StateMachineNode, signals, debugging and telemetry (Godot 4.8 .NET)

Contents: the player scene · the rest of the player · the actor's tick · StateMachineNode members ·
signal timing and payloads · listening without leaks · editor connections to Fire · pausing and
tick modes · seeing the state while the game runs · FsmTelemetry · a loop in the log

## The player scene

```
Player (CharacterBody2D, Player.cs + Player.Actions.cs)
├── CollisionShape2D
├── AttackHitbox (Area2D, Monitoring off)
├── Hurtbox (Area2D)
├── StateMachine (StateMachineNode, Mode = Manual)
│   └── FsmTelemetry (optional, Transitions on for the player only)
├── Sprite (AnimatedSprite2D, PlayerAnimation.cs, Machine = ../StateMachine)
└── StateLabel (StateDebugLabel, Machine = ../StateMachine; delete for release)
```

The `StateMachineNode` holds no game logic, so one node script serves every actor. The actor builds
the machine in `_Ready()` (children are ready before their parent) and calls `Run()`.

## The rest of the player

`Player.cs` in `SKILL.md` Pattern 3 holds the lifecycle; the `IPlayer` members live in a second
file of the same partial class. Only the file named like the class is the node's script.

```csharp
// actors/player/Player.Actions.cs: what the states ask the body to do.
using Godot;

public partial class Player
{
    public bool ConsumeAttack() => Consume(ref _attackBuffer);
    public bool ConsumeDash() => Consume(ref _dashBuffer);

    public void Walk()
    {
        _facing = _input.Normalized();
        Velocity = _input * WalkSpeed;
    }

    public void BeginDash()
    {
        _dashDirection = _facing;
        DashCooldownLeft = DashCooldown;
        SetCollisionMaskValue(3, false);     // pass through enemies (layer 3) while dashing
    }

    public void DashStep() => Velocity = _dashDirection * DashSpeed;
    public void EndDash() => SetCollisionMaskValue(3, true);
    public void SetAttackHitbox(bool on) => _hitbox.SetDeferred(Area2D.PropertyName.Monitoring, on);
    public void Revive() => Health = MaxHealth;

    private static bool Consume(ref double buffer)
    {
        bool pressed = buffer > 0.0;
        buffer = 0.0;
        return pressed;
    }
}
```

`SetDeferred` for `Monitoring` keeps the hitbox safe if a transition ever runs inside a physics
callback after all; the actor's tick below makes sure the player's hits never do.

## The actor's tick

`Mode = Manual` hands the order to the actor, and the order is part of the design:

1. Read input into intent (`_input`, the press buffers) and tick the timers that cross states.
2. Deliver what physics signals stored since the last tick: damage first, then `Send(new Hurt(...))`.
3. Zero the velocity the states own: all of it top-down, the horizontal part with gravity.
4. `Tick(delta)`: the state sets the velocity it wants this tick and picks the next state.
5. Add what the actor owns (gravity, knockback), then one `MoveAndSlide()`.
6. Send what the move found (`Landed`, `HitWall`), only when it changes.

- **Physics callbacks only store.** `area_entered` and `body_entered` run while Godot flushes
  collision queries. A transition sent from there runs `Exit()` and `Enter()` at that moment, and
  Godot logs `ERROR:` for a hitbox shape turned off, a `Monitorable` change, a new area or a
  carried body reparented (`Can't change this state while flushing queries`). Queue the hit in
  the callback and send it in step 2: every hook then runs in the tick, and a hit always reaches
  the machine before the state decides.
- **The intent to move lasts one tick** (step 3). A state that never calls `Walk()` (hurt, use a
  lever, dead) would otherwise keep the velocity the state before it set. Unit tests cannot see
  this, the fake has no velocity; an engine test with the real body can (`testing.md`).
- **Knockback belongs to the actor.** A push that `HurtState` set once would be zeroed in step 3
  on the next tick. Keep it on the actor (the `Hurt` event can carry its direction), decay it
  there and add it in step 5.

## StateMachineNode members

| Member | Use |
|---|---|
| `Run(machine)` | Observe the machine and start it (once, from the actor's `_Ready()`) |
| `Mode` | `Physics` (ticks in `_PhysicsProcess`), `Process` (menus), `Manual` (the actor calls `Tick(delta)`) |
| `Tick(delta)` | One step, for `Manual` |
| `Fire(name)` | Send the event registered with `Trigger<T>(name)`; returns a `SendResult` |
| `Machine` | The `IStateMachine`: `Current`, `CurrentPath`, `Send()`, `Log`, `Metrics`, `Snapshot()`, `ToMermaid()` |
| `CurrentState` | Path of the active state, read-only in the Inspector |
| `Transitioned` | C# event with the full `TransitionRecord` (kind, in-state milliseconds); not a signal |

## Signal timing and payloads

| Signal | Payload | When |
|---|---|---|
| `StateExited(state)` | state id | one per level left, innermost first |
| `StateEntered(state)` | state id | one per level entered, outermost first |
| `StateChanged(from, to, cause)` | innermost ids, cause | once per transition, after the two above |
| `TransitionBlocked(from, to, reason)` | ids, reason | a guard's reason, `empty_stack`, `already_active`, `suspended`, `loop` |

- All four are emitted after the transition is complete, so `Machine.Current` already equals `to`
  in every handler. A handler that sends an event or fires a trigger is queued; it never runs
  inside the transition.
- Ids, not paths: `"run"`, not `"grounded/run"`, so moving a state into a composite later does not
  break listeners. `Machine.CurrentPath` has the path.
- Start emits `StateChanged("", initial, "start")`; `Stop()` emits
  `StateChanged(current, "", "stop")`.
- Push emits `StateEntered` for the pushed states only; the suspended ones get no `StateExited`.
  Pop emits `StateExited` for the popped ones and `StateChanged(popped, resumed, cause)`.
- `StringName` compares with a string literal: `if (to == "attack")`.

## Listening without leaks

`Connect()` to a method of the listener is the default: Godot removes the connection when the
listener is freed. When a listener prefers C# events, pair `+=` with `-=` on the tree callbacks:

```csharp
// Tells the player why a dash did nothing; uses += and -= instead of Connect().
using Fsm;
using Godot;

public partial class DashNotReady : Label
{
    [Export] public StateMachineNode Machine { get; set; }

    public override void _EnterTree() => Machine.TransitionBlocked += OnBlocked;

    public override void _ExitTree() => Machine.TransitionBlocked -= OnBlocked;

    private void OnBlocked(StringName from, StringName to, StringName reason)
    {
        if (reason == "cooldown")
            Text = "Dash not ready";
    }
}
```

A listener that subscribes with `+=` and never unsubscribes keeps receiving calls after it is
freed, and the first engine call it makes throws `ObjectDisposedException`. A pooled listener
that leaves and rejoins the tree must subscribe in `_EnterTree()`, not `_Ready()`.

## Editor connections to Fire

Node panel → a signal (a button's `pressed`, an `Area2D`'s `body_entered`) → connect to the
`StateMachine` node → method `Fire` → Advanced → add an extra call argument of type `String` (or
`StringName`) with the trigger name. The scene then holds:

```
[connection signal="pressed" from="RespawnButton" to="Player/StateMachine" method="Fire" binds= ["respawn"]]
```

Signals with arguments (`body_entered(body)`) cannot pass them through `Fire`; connect those to a
method on the actor that sends a typed event instead. Data such as dialogue commands calls
`Fire(command)` from code; an unknown name returns `Unhandled` and shows up in
`Metrics.Unhandled` as `trigger:name`.

## Pausing and tick modes

- The node ticks only while it processes: with the default Process Mode (`Inherit` under a
  `Pausable` root), pausing the tree stops the machine and `TimeInState` with it.
- A pause menu needs its own machine (`Mode = Process`, Process Mode `WhenPaused` or `Always`).
- `Manual` keeps the actor's order (The actor's tick, above): input and timers, stored hits,
  zero the states' velocity, `Tick(delta)`, one `MoveAndSlide()`, then post-move facts.
- Hit-stop or slow motion: tick with the scaled delta the actor already uses; the core never reads
  a clock of its own.

## Seeing the state while the game runs

- `StateDebugLabel` shows the path, the stack depth and the last transitions, with `(refused)` on
  blocked ones. It only listens, so deleting it changes nothing.
- `CurrentState` is shown read-only in the Inspector; in a running game, select the node in the
  Remote scene tree.
- `Machine.ToMermaid()` returns a flowchart: composites as subgraphs, any-state rules as dotted
  edges, and every transition taken so far with its count. Print it from a debug key:

```csharp
// Debug only: F9 prints the player's machine as Mermaid; paste it into a Markdown file.
using Fsm;
using Godot;

public partial class MachineDump : Node
{
    [Export] public StateMachineNode Machine { get; set; }

    public override void _UnhandledInput(InputEvent inputEvent)
    {
        if (inputEvent is InputEventKey { Pressed: true, Keycode: Key.F9 })
            GD.Print(Machine.Machine.ToMermaid());
    }
}
```

## FsmTelemetry

Copy `assets/godot/FsmTelemetry.cs` only into a project with `godot-telemetry`'s `Telemetry`
autoload, and add it as a child of the `StateMachineNode`. Events use the `fsm_` prefix:

| Event | Detail | `data` fields |
|---|---|---|
| `fsm_transition` | 2 (verbose) | `machine`, `from`, `to`, `kind` (`change`, `restart`, `push`, `pop`, `start`, `stop`), `cause`, `in_state_ms` |
| `fsm_summary` | 1 (standard) | `machine`, `run_ms`, `states` (`{id: {ms, entries}}` for visited states), `transitions`, `blocked`, `unhandled`, `loops` |

- `Transitions` is off by default: a player changes state several times a second. Turn it on for
  the player or the game flow in playtest builds (`telemetry/detail=2`), not for every enemy.
- `fsm_summary` is written when the machine stops or the node leaves the tree (an enemy dies, a
  level unloads). All durations are integer milliseconds of game time.
- Loop errors reach the log through `GD.PushError`, which the telemetry error logger already
  records as an `error` event.

## A loop in the log

`ERROR: ... machine 'player' stopped a transition loop at a -> b` means one step tried more than
16 transitions (`Limits(maxChain: ...)`). Typical causes: a listener that sends an event on every
`StateChanged`, or two event handlers that hand the same event back and forth. The machine kept
the last state it reached and dropped the rest of that step; read `Machine.Log` for the chain.
