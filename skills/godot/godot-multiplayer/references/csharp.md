# godot-multiplayer in C# (Godot 4.8 .NET)

Every pattern from `SKILL.md` and `references/replication-and-rpc.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, including the two-instance
smoke test, because Godot loads the last compiled assembly.

Contents: 1. host or join · 2. RPCs from client to server · 3. per-node authority ·
4. synchronizer from code · 5. command-line host or join · the [Rpc] attribute in full ·
MultiplayerSpawner · synchronizer visibility · authentication · C# gotchas

| GDScript | C# |
|---|---|
| `@rpc("any_peer", "call_local", "reliable")` | `[Rpc(MultiplayerApi.RpcMode.AnyPeer, CallLocal = true, TransferMode = MultiplayerPeer.TransferModeEnum.Reliable)]` |
| `method.rpc(args)`, `method.rpc_id(id, args)` | `Rpc(MethodName.Method, args)`, `RpcId(id, MethodName.Method, args)` |
| `multiplayer.peer_connected.connect(f)` | `Multiplayer.PeerConnected += f;` (the id arrives as `long`) |
| `set_multiplayer_authority(id)` | `SetMultiplayerAuthority(id)` (takes an `int`) |

## 1. Host or join (ENet)

```csharp
using Godot;

/// <summary>Hosts, joins and leaves. An autoload named Network, or any node in the tree.</summary>
public partial class Network : Node
{
    public const int Port = 7000;
    public const int MaxPlayers = 8;

    public void Host()
    {
        var peer = new ENetMultiplayerPeer();
        Error err = peer.CreateServer(Port, MaxPlayers);
        if (err != Error.Ok)
        {
            GD.PushError($"Cannot host: {err}");
            return;
        }
        Multiplayer.MultiplayerPeer = peer;
        Multiplayer.PeerConnected += OnPeerConnected;
    }

    public void Join(string address = "127.0.0.1")
    {
        var peer = new ENetMultiplayerPeer();
        Error err = peer.CreateClient(address, Port);
        if (err != Error.Ok)
        {
            GD.PushError($"Cannot join: {err}");
            return;
        }
        Multiplayer.MultiplayerPeer = peer;
        Multiplayer.ConnectedToServer += OnConnectedToServer;
    }

    public void Leave()
    {
        Multiplayer.MultiplayerPeer?.Close();        // C# keeps the old peer connected until GC
        Multiplayer.MultiplayerPeer = new OfflineMultiplayerPeer();
    }

    // Methods on this node, not lambdas: freeing the node then disconnects them (C# gotchas).
    private void OnPeerConnected(long id) => GD.Print("peer_connected ", id);

    private void OnConnectedToServer() => GD.Print("connected_to_server");
}
```

## 2. RPCs: client sends input to the server (any_peer, call_local)

A child of the player avatar (Pattern 3). `SetMultiplayerAuthority()` is recursive by
default, so the owning client is this node's authority too, and the server is not. A
server→clients RPC on such a node must be `AnyPeer` and check that the sender is the server.

```csharp
using Godot;

public partial class Weapon : Node
{
    [Signal] public delegate void ProjectileSpawnedEventHandler(long ownerId);

    public override void _UnhandledInput(InputEvent @event)
    {
        if (@event.IsActionPressed("fire") && IsMultiplayerAuthority())
            RpcId(1, MethodName.RequestFire);        // send only to the server (id 1)
    }

    // Clients may call this; it runs on the server (and locally if the server is a player).
    [Rpc(MultiplayerApi.RpcMode.AnyPeer, CallLocal = true, TransferMode = MultiplayerPeer.TransferModeEnum.Reliable)]
    private void RequestFire()
    {
        if (!Multiplayer.IsServer())                 // ignore copies relayed to other clients
            return;
        long sender = Multiplayer.GetRemoteSenderId();
        if (!CanFire(sender))                        // server-side validation
            return;
        Rpc(MethodName.SpawnProjectile, sender);     // tell everyone to spawn it
    }

    // Authority would make clients reject the server's call (the client is the authority),
    // so accept any peer and keep only calls that come from the server.
    [Rpc(MultiplayerApi.RpcMode.AnyPeer, CallLocal = true, TransferMode = MultiplayerPeer.TransferModeEnum.Reliable)]
    private void SpawnProjectile(long ownerId)
    {
        if (Multiplayer.GetRemoteSenderId() != 1)
            return;
        EmitSignal(SignalName.ProjectileSpawned, ownerId);   // instance the projectile here
    }

    // Add your rules (cooldown, ammo, alive). At least: only the owner fires its weapon.
    private bool CanFire(long sender) => sender == GetMultiplayerAuthority();
}
```

## 3. Per-node authority (each player controls their own avatar)

```csharp
using Godot;

public partial class Avatar : CharacterBody2D
{
    public override void _EnterTree()
    {
        // The node name is the owning peer's id; that peer is the authority. Set it here,
        // not in _Ready(): a MultiplayerSpawner applies spawn data before _Ready() runs.
        SetMultiplayerAuthority(Name.ToString().ToInt());
    }

    public override void _PhysicsProcess(double delta)
    {
        if (!IsMultiplayerAuthority())
            return;                                  // only the owner reads input and moves
        Velocity = Input.GetVector("left", "right", "up", "down") * 200f;
        MoveAndSlide();
    }
}
```

## 4. MultiplayerSynchronizer configured from code

```csharp
using Godot;

public partial class SyncedPlayer : CharacterBody2D
{
    [Export] public int Health { get; set; } = 100;

    public override void _EnterTree()
    {
        // Before the synchronizer enters the tree, so spawned copies get the config.
        // Paths are relative to RootPath (default "..", the synchronizer's parent). Engine
        // properties keep their snake_case names; C# properties keep their C# names.
        var sync = GetNode<MultiplayerSynchronizer>("MultiplayerSynchronizer");
        var config = new SceneReplicationConfig();
        config.AddProperty(".:position");
        config.PropertySetReplicationMode(".:position",
            SceneReplicationConfig.ReplicationMode.Always);     // unreliable, every interval
        config.AddProperty(".:Health");
        config.PropertySetReplicationMode(".:Health",
            SceneReplicationConfig.ReplicationMode.OnChange);   // reliable, only when changed
        sync.ReplicationConfig = config;
    }
}
```

On an avatar that also uses Pattern 3, both go in the same `_EnterTree()`.

## 5. Host or join from the command line (for the smoke test)

```csharp
using System;
using Godot;

/// <summary>The main scene: hosts or joins through the Network autoload (Pattern 1).</summary>
public partial class Main : Node
{
    public override void _Ready()
    {
        string[] args = OS.GetCmdlineUserArgs();     // only the arguments after `--`
        var network = GetNode<Network>("/root/Network");
        int join = Array.IndexOf(args, "--join");
        if (Array.IndexOf(args, "--host") >= 0)
            network.Host();
        else if (join >= 0)
            network.Join(join + 1 < args.Length ? args[join + 1] : "127.0.0.1");
    }
}
```

The smoke test in step 8 runs unchanged after `dotnet build`.

## The @rpc annotation in full

`[Rpc]` alone is `[Rpc(MultiplayerApi.RpcMode.Authority)]` with `CallLocal = false`,
`TransferMode = Reliable` and `TransferChannel = 0`. The mode is the constructor argument; the
rest are named properties in any order.

```csharp
using Godot;

public partial class Chat : Node
{
    [Signal] public delegate void MessageReceivedEventHandler(long sender, string text);

    // Any client may call it, it also runs on the caller, and chat has its own channel.
    [Rpc(MultiplayerApi.RpcMode.AnyPeer, CallLocal = true,
        TransferMode = MultiplayerPeer.TransferModeEnum.Reliable, TransferChannel = 1)]
    private void Say(string text) =>
        EmitSignal(SignalName.MessageReceived, Multiplayer.GetRemoteSenderId(), text);   // who invoked it

    public void SayToAll(string text) => Rpc(MethodName.Say, text);            // every peer, per mode and CallLocal
    public void SayToServer(string text) => RpcId(1, MethodName.Say, text);    // one peer (1 = server)
}
```

## MultiplayerSpawner

```csharp
using Godot;

public partial class World : Node
{
    private const string PlayerScene = "res://player.tscn";

    // The same spawnable list on every peer (or set the Auto Spawn List in the editor).
    public override void _Ready() =>
        GetNode<MultiplayerSpawner>("MultiplayerSpawner").AddSpawnableScene(PlayerScene);

    public void ServerSpawnPlayer(long id)
    {
        Node player = GD.Load<PackedScene>(PlayerScene).Instantiate();
        player.Name = id.ToString();                 // deterministic name = authority id
        GetNode("Players").AddChild(player, forceReadableName: true);   // readable, replicated name
    }
}
```

The spawner's Spawn Path points at `Players`; `spawn()` still needs a `SpawnFunction`.

## MultiplayerSynchronizer

```csharp
using System;
using Godot;

/// <summary>Sends its properties only to the peers added with AddToTeam(), and only while
/// CanSee(peer) holds, for example while that peer's character is in range.</summary>
public partial class TeamSynchronizer : MultiplayerSynchronizer
{
    public Func<int, bool> CanSee { get; set; } = peer => true;

    public override void _Ready()
    {
        PublicVisibility = false;                    // otherwise every peer still receives it
        AddVisibilityFilter(Callable.From((int peer) => CanSee(peer)));
    }

    public void AddToTeam(int peerId)
    {
        SetVisibilityFor(peerId, true);
        UpdateVisibility();                          // filters also re-run every frame (Idle mode)
    }
}
```

## SceneMultiplayer authentication

```csharp
using Godot;
using Godot.Collections;

/// <summary>A lobby password, checked in SceneMultiplayer's handshake before any RPC.</summary>
public partial class LobbyAuth : Node
{
    [Export] public string Token { get; set; } = "";

    private SceneMultiplayer _scene;                 // the auth API lives on SceneMultiplayer

    public override void _Ready() => _scene = (SceneMultiplayer)Multiplayer;

    // Both sides call their setup BEFORE assigning MultiplayerPeer.
    public void SetupServerAuth()
    {
        _scene.AuthTimeout = 3.0;
        _scene.AuthCallback = Callable.From((int peerId, byte[] data) =>
        {
            Variant info = Json.ParseString(data.GetStringFromUtf8());
            if (info.VariantType == Variant.Type.Dictionary && IsValid(info.AsGodotDictionary()))
                _scene.CompleteAuth(peerId);
        });
    }

    public void SetupClientAuth()
    {
        // The client needs an AuthCallback too, or it skips the handshake entirely.
        _scene.AuthCallback = Callable.From((int peerId, byte[] data) => { });   // the server's reply, if any
        _scene.PeerAuthenticating += peerId =>
        {
            byte[] payload = Json.Stringify(new Dictionary { ["token"] = Token }).ToUtf8Buffer();
            _scene.SendAuth((int)peerId, payload);
            _scene.CompleteAuth((int)peerId);        // the client must complete its side too
        };
    }

    private bool IsValid(Dictionary info) =>
        info.TryGetValue("token", out Variant token) && token.AsString() == Token;
}
```

## C# gotchas

- **`Unable to get the RPC configuration for the function "request_fire"`** → the RPC name is
  the C# method name, and the method needs `[Rpc]`. Call `RpcId(1, MethodName.RequestFire)`
  so the compiler checks the name; a missing `[Rpc]` prints the same error.
- **The server still lists a client after `Leave()`** → assigning a new `MultiplayerPeer`
  drops only the engine's reference. The C# wrapper of the old `ENetMultiplayerPeer` keeps it
  alive, and connected, until the garbage collector runs. `Close()` it first (Pattern 1).
- **A handler on `Multiplayer` still runs after its node is freed** → a lambda that never
  uses the node is not tied to it, so freeing the node does not disconnect it from the
  long-lived `MultiplayerApi`. Connect methods of the node (Pattern 1), or `-=` in
  `_ExitTree()`.
- **`Property '.:health' not found.`, and spawned nodes never reach clients** → a replication
  path used the GDScript spelling of a C# property. C# properties keep their C# names
  (`.:Health`); engine properties stay snake_case (`.:position`).
- **`CS1503: cannot convert from 'long' to 'int'`** → signals pass peer ids as `long`
  (`PeerConnected`, `PeerAuthenticating`), but `SendAuth()`, `CompleteAuth()`,
  `SetVisibilityFor()` and `SetMultiplayerAuthority()` take an `int`. Cast with `(int)peerId`;
  `RpcId()` takes a `long`.
