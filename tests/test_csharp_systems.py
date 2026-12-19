"""C# versions of godot-multiplayer, godot-export and godot-android-performance."""
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

from tests.csharp_harness import EDITOR, NUGET_CACHE, ROOT, DotnetExampleCase, csharp_snippet, input_actions

MULTIPLAYER = "skills/godot/godot-multiplayer/references/csharp.md"
EXPORT = "skills/godot/godot-export/references/csharp.md"
ANDROID = "skills/godot/godot-android-performance"
ANDROID_CS = ANDROID + "/references/csharp.md"


def free_udp_port():
    """A UDP port nothing listens on right now, so parallel runs do not collide on 7000."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def network_cs(port):
    source = csharp_snippet(MULTIPLAYER, "## 1. Host or join (ENet)")
    patched = source.replace("Port = 7000;", f"Port = {port};")
    assert patched != source, "Pattern 1 no longer declares Port = 7000"
    return patched


# Two peers in one process: a server branch and a client branch of the tree, each with its
# own SceneMultiplayer, so node paths below each branch match as they would across machines.
TWO_PEERS = """\
using System;
using System.Threading.Tasks;
using Godot;

public sealed class TwoPeers
{
    private readonly TestContext _t;

    public TwoPeers(TestContext t)
    {
        _t = t;
        Server = new Node { Name = "Server" };
        Client = new Node { Name = "Client" };
        t.Scratch.AddChild(Server);
        t.Scratch.AddChild(Client);
        t.Tree.SetMultiplayer(new SceneMultiplayer(), Server.GetPath());
        t.Tree.SetMultiplayer(new SceneMultiplayer(), Client.GetPath());
        ServerNet = Add(Server, new Network { Name = "Network" });
        ClientNet = Add(Client, new Network { Name = "Network" });
    }

    public Node Server { get; }
    public Node Client { get; }
    public Network ServerNet { get; }
    public Network ClientNet { get; }
    public int ClientId => Client.Multiplayer.GetUniqueId();

    /// <summary>Adds the same node under both branches, at the same relative path.</summary>
    public static T Add<T>(Node branch, T node) where T : Node
    {
        branch.AddChild(node);
        return node;
    }

    public async Task<bool> Connect()
    {
        ServerNet.Host();
        ClientNet.Join();
        return await Until(() => Client.Multiplayer.GetPeers().Length == 1 && Server.Multiplayer.GetPeers().Length == 1);
    }

    public async Task<bool> Until(Func<bool> condition, double seconds = 4.0)
    {
        ulong end = Time.GetTicksMsec() + (ulong)(seconds * 1000);
        while (!condition())
        {
            if (Time.GetTicksMsec() > end)
                return false;
            await _t.ProcessFrames(1);
        }
        return true;
    }

    /// <summary>Waits a little while for something that must NOT happen.</summary>
    public async Task Settle(double seconds = 0.5) => await Until(() => false, seconds);

    /// <summary>Frees both branches while their multiplayer is still set, then drops it.</summary>
    public void Close()
    {
        foreach (Node branch in new[] { Server, Client })
        {
            NodePath path = branch.GetPath();
            MultiplayerApi api = branch.Multiplayer;
            branch.Free();
            api.MultiplayerPeer?.Close();
            _t.Tree.SetMultiplayer(null, path);
        }
    }
}
"""


class MultiplayerCSharpExamples(DotnetExampleCase):
    def files(self, port):
        files = {"Network.cs": network_cs(port), "tests/TwoPeers.cs": TWO_PEERS}
        for heading, name in [("## 2. RPCs", "Weapon.cs"), ("## 3. Per-node authority", "Avatar.cs"),
                              ("## 4. MultiplayerSynchronizer", "SyncedPlayer.cs"), ("## 5. Host or join", "Main.cs"),
                              ("## The @rpc annotation", "Chat.cs"), ("## MultiplayerSpawner", "World.cs"),
                              ("## MultiplayerSynchronizer\n", "TeamSynchronizer.cs"),
                              ("## SceneMultiplayer authentication", "LobbyAuth.cs")]:
            files[name] = csharp_snippet(MULTIPLAYER, heading)
        files["player.tscn"] = (
            '[gd_scene format=3]\n[ext_resource type="Script" path="res://SyncedPlayer.cs" id="p"]\n'
            '[node name="Player" type="CharacterBody2D"]\nscript = ExtResource("p")\n'
            '[node name="MultiplayerSynchronizer" type="MultiplayerSynchronizer" parent="."]\n')
        files["tests/world.tscn"] = (
            '[gd_scene format=3]\n[ext_resource type="Script" path="res://World.cs" id="w"]\n'
            '[node name="World" type="Node"]\nscript = ExtResource("w")\n'
            '[node name="MultiplayerSpawner" type="MultiplayerSpawner" parent="."]\nspawn_path = NodePath("../Players")\n'
            '[node name="Players" type="Node" parent="."]\n')
        return files

    def test_rpcs_authority_spawner_sync_visibility_and_auth(self):
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class MultiplayerTests
            {
                [GodotTest]
                public static async Task HostJoinAndLeave(TestContext t)
                {
                    var peers = new TwoPeers(t);
                    try
                    {
                        t.Check(await peers.Connect(), "client and server connect over ENet");
                        t.Check(peers.ClientId > 1 && peers.Server.Multiplayer.GetUniqueId() == 1, "server id 1, client a random id");
                        peers.ClientNet.Leave();
                        t.Check(await peers.Until(() => peers.Server.Multiplayer.GetPeers().Length == 0), "Leave() disconnects");
                        t.Check(peers.Client.Multiplayer.MultiplayerPeer is OfflineMultiplayerPeer, "offline peer after Leave()");
                    }
                    finally { peers.Close(); }
                }

                [GodotTest]
                public static async Task ChatRpcModesAndSender(TestContext t)
                {
                    var peers = new TwoPeers(t);
                    try
                    {
                        var serverChat = TwoPeers.Add(peers.Server, new Chat { Name = "Chat" });
                        var clientChat = TwoPeers.Add(peers.Client, new Chat { Name = "Chat" });
                        var log = new List<string>();
                        serverChat.MessageReceived += (sender, text) => log.Add($"server<-{sender}:{text}");
                        clientChat.MessageReceived += (sender, text) => log.Add($"client<-{sender}:{text}");
                        t.Check(await peers.Connect(), "connected");
                        clientChat.SayToServer("hi");
                        t.Check(await peers.Until(() => log.Count == 1), "RpcId reaches the server");
                        t.Equal($"server<-{peers.ClientId}:hi", log[0], "GetRemoteSenderId names the client; not run on the caller");
                        log.Clear();
                        serverChat.SayToAll("yo");
                        t.Check(await peers.Until(() => log.Count == 2), "Rpc reaches every peer");
                        log.Sort();
                        t.Equal("client<-1:yo|server<-1:yo", string.Join("|", log), "CallLocal also runs it on the caller");
                    }
                    finally { peers.Close(); }
                }

                [GodotTest]
                public static async Task OwnerFiresThroughTheServer(TestContext t)
                {
                    var peers = new TwoPeers(t);
                    try
                    {
                        t.Check(await peers.Connect(), "connected");
                        var spawned = new List<string>();
                        var weapons = new Dictionary<string, Weapon>();
                        var avatars = new Dictionary<string, Avatar>();
                        foreach (Node branch in new[] { peers.Server, peers.Client })
                        {
                            var players = TwoPeers.Add(branch, new Node { Name = "Players" });
                            foreach (int owner in new[] { 1, peers.ClientId })
                            {
                                var avatar = new Avatar { Name = owner.ToString() };
                                var weapon = new Weapon { Name = "Weapon" };
                                avatar.AddChild(weapon);
                                players.AddChild(avatar);
                                string key = $"{branch.Name}/{owner}";
                                weapons[key] = weapon;
                                avatars[key] = avatar;
                                weapon.ProjectileSpawned += ownerId => spawned.Add($"{key}:{ownerId}");
                            }
                        }
                        string mine = $"Client/{peers.ClientId}", theirs = $"Server/{peers.ClientId}";
                        t.Check(avatars[mine].IsMultiplayerAuthority() && weapons[mine].IsMultiplayerAuthority(), "client owns its avatar and weapon");
                        t.Check(!avatars[theirs].IsMultiplayerAuthority() && avatars["Server/1"].IsMultiplayerAuthority(), "server owns only avatar 1");
                        Input.ActionPress("right");
                        await t.PhysicsFrames(3);
                        Input.ActionRelease("right");
                        t.Check(avatars[mine].Position.X > 0f && avatars[theirs].Position.X == 0f, "only the authority moves");
                        weapons["Client/1"].RpcId(1, Weapon.MethodName.RequestFire);   // a client firing the host's weapon
                        await peers.Settle();
                        t.Equal("", string.Join("|", spawned), "the server rejects a client firing someone else's weapon");
                        Input.ParseInputEvent(new InputEventAction { Action = "fire", Pressed = true });
                        Input.ParseInputEvent(new InputEventAction { Action = "fire", Pressed = false });
                        // The client fires its avatar's weapon; the host, also a player, fires avatar 1's.
                        t.Check(await peers.Until(() => spawned.Count == 4), "each shot spawns on both peers");
                        await peers.Settle(0.2);
                        spawned.Sort();
                        t.Equal($"Client/1:1|{mine}:{peers.ClientId}|Server/1:1|{theirs}:{peers.ClientId}", string.Join("|", spawned),
                                "once per peer and shot, with the shooter as owner");
                    }
                    finally { peers.Close(); }
                }

                [GodotTest]
                public static async Task SpawnerReplicatesThePlayerAndItsHealth(TestContext t)
                {
                    var peers = new TwoPeers(t);
                    try
                    {
                        var scene = t.Load<PackedScene>("res://tests/world.tscn");
                        var serverWorld = TwoPeers.Add(peers.Server, scene.Instantiate<World>());
                        var clientWorld = TwoPeers.Add(peers.Client, scene.Instantiate<World>());
                        t.Check(await peers.Connect(), "connected");
                        string id = peers.ClientId.ToString();
                        serverWorld.ServerSpawnPlayer(peers.ClientId);
                        t.Check(await peers.Until(() => clientWorld.GetNode("Players").HasNode(id)), "the spawner creates the player on the client");
                        var copy = clientWorld.GetNode<SyncedPlayer>("Players/" + id);
                        var original = serverWorld.GetNode<SyncedPlayer>("Players/" + id);
                        original.Health = 42;
                        original.Position = new Vector2(5f, 6f);
                        t.Check(await peers.Until(() => copy.Health == 42 && copy.Position == new Vector2(5f, 6f)), "Health and position replicate");
                    }
                    finally { peers.Close(); }
                }

                [GodotTest]
                public static async Task VisibilityKeepsStateFromOtherTeams(TestContext t)
                {
                    var peers = new TwoPeers(t);
                    try
                    {
                        var copies = new List<SyncedPlayer>();
                        foreach (Node branch in new[] { peers.Server, peers.Client })
                        {
                            var player = new SyncedPlayer { Name = "Flag" };
                            player.AddChild(new TeamSynchronizer { Name = "MultiplayerSynchronizer" });
                            copies.Add(TwoPeers.Add(branch, player));
                        }
                        t.Check(await peers.Connect(), "connected");
                        copies[0].Health = 7;
                        await peers.Settle();
                        t.Equal(100, copies[1].Health, "a peer outside the team receives nothing");
                        var sync = copies[0].GetNode<TeamSynchronizer>("MultiplayerSynchronizer");
                        sync.AddToTeam(peers.ClientId);
                        t.Check(await peers.Until(() => copies[1].Health == 7), "a team member receives the state");
                        sync.CanSee = peer => false;
                        await t.ProcessFrames(2);
                        copies[0].Health = 9;
                        await peers.Settle();
                        t.Equal(7, copies[1].Health, "the filter hides it again");
                    }
                    finally { peers.Close(); }
                }

                [GodotTest]
                public static async Task AuthAcceptsTheTokenAndRejectsOthers(TestContext t)
                {
                    foreach (string clientToken in new[] { "open sesame", "guess" })
                    {
                        var peers = new TwoPeers(t);
                        try
                        {
                            var serverAuth = TwoPeers.Add(peers.Server, new LobbyAuth { Name = "Auth", Token = "open sesame" });
                            var clientAuth = TwoPeers.Add(peers.Client, new LobbyAuth { Name = "Auth", Token = clientToken });
                            serverAuth.SetupServerAuth();
                            clientAuth.SetupClientAuth();
                            var scene = (SceneMultiplayer)peers.Server.Multiplayer;
                            bool failed = false, joined = false;
                            scene.PeerAuthenticationFailed += id => failed = true;
                            peers.Client.Multiplayer.ConnectedToServer += () => joined = true;
                            if (clientToken == "open sesame")
                            {
                                t.Check(await peers.Connect() && await peers.Until(() => joined), "the right token connects");
                                continue;
                            }
                            scene.AuthTimeout = 0.5;             // fail fast in the test
                            peers.ServerNet.Host();
                            peers.ClientNet.Join();
                            t.Check(await peers.Until(() => failed), "a wrong token times out on the server");
                            t.Check(!joined && peers.Server.Multiplayer.GetPeers().Length == 0, "and never connects");
                        }
                        finally { peers.Close(); }
                    }
                }
            }
        """
        port = free_udp_port()
        self.run_csharp(self.files(port), tests, expect_passed=6,
                        project_settings=input_actions("fire", "left", "right", "up", "down"))

    def test_two_headless_instances_handshake(self):
        """SKILL.md step 8 on a C# project: a --host and a --join process connect."""
        port = free_udp_port()
        files = self.files(port)
        files["main.tscn"] = ('[gd_scene format=3]\n[ext_resource type="Script" path="res://Main.cs" id="m"]\n'
                              '[node name="Main" type="Node"]\nscript = ExtResource("m")\n')
        settings = ('[application]\nrun/main_scene="res://main.tscn"\nrun/max_fps=60\n'
                    '[autoload]\nNetwork="*res://Network.cs"\n')
        with self.dotnet_project(files, settings) as project:
            def launch(frames, *args):
                return subprocess.Popen([str(Path(EDITOR).resolve()), "--headless", "--path", str(project.path),
                                         "--quit-after", str(frames), "--", *args],
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                                        errors="replace")
            server = launch(360, "--host")
            try:
                client = launch(180, "--join", "127.0.0.1")
                client_log = client.communicate(timeout=30)[0]
            finally:
                server_log = server.communicate(timeout=30)[0]
        self.assertIn("connected_to_server", client_log, client_log)
        self.assertRegex(server_log, r"peer_connected \d+", server_log)
        self.assert_clean(server_log)
        self.assert_clean(client_log)


EXPORT_PRESETS = """\
[preset.0]
name="Linux"
platform="Linux"
runnable=true
custom_features="demo"
export_filter="all_resources"
include_filter=""
exclude_filter=""
export_path=""

[preset.0.options]
binary_format/embed_pck=false

[preset.1]
name="Web"
platform="Web"
runnable=true
custom_features=""
export_filter="all_resources"
include_filter=""
exclude_filter=""
export_path=""

[preset.1.options]
variant/thread_support=false
"""


def export_files():
    return {"Boot.cs": csharp_snippet(EXPORT, "## 2. Detect the build at runtime"),
            "SaveGame.cs": csharp_snippet(EXPORT, "## 3. Write paths that survive export"),
            "Dlc.cs": csharp_snippet(EXPORT, "## PCK patching & DLC"),
            "main.tscn": ('[gd_scene format=3]\n[ext_resource type="Script" path="res://Boot.cs" id="b"]\n'
                          '[node name="Main" type="Node"]\nscript = ExtResource("b")\n')}


class ExportCSharpExamples(DotnetExampleCase):
    def test_boot_save_path_and_dlc_pack(self):
        tests = """\
            using System;
            using Godot;

            public class ExportTests
            {
                [GodotTest]
                public static void BootAndSavePath(TestContext t)
                {
                    t.Scratch.AddChild(new Boot());
                    t.Scratch.AddChild(new SaveGame());
                    t.Equal("headless", DisplayServer.GetName(), "a headless run");
                    t.Check(SaveGame.SavePath.StartsWith("user://"), "saves go to user://");
                }

                [GodotTest]
                public static void MountsADlcPackThatReusesGameClasses(TestContext t)
                {
                    string id = Guid.NewGuid().ToString("N");
                    string pack = $"user://dlc_{id}.pck", known = $"user://known_{id}.tscn", extra = $"user://extra_{id}.cs";
                    string scene = $"user://only_{id}.tscn";
                    Write(known, "[gd_scene format=3]\\n[ext_resource type=\\"Script\\" path=\\"res://SaveGame.cs\\" id=\\"s\\"]\\n"
                                 + "[node name=\\"Bonus\\" type=\\"Node\\"]\\nscript = ExtResource(\\"s\\")\\n");
                    Write(extra, "using Godot;\\npublic partial class Extra : Node { }\\n");
                    Write(scene, "[gd_scene format=3]\\n[ext_resource type=\\"Script\\" path=\\"res://dlc/Extra.cs\\" id=\\"e\\"]\\n"
                                 + "[node name=\\"Bonus\\" type=\\"Node\\"]\\nscript = ExtResource(\\"e\\")\\n");
                    var packer = new PckPacker();
                    packer.PckStart(pack);
                    packer.AddFile("res://dlc/known.tscn", known);
                    packer.AddFile("res://dlc/Extra.cs", extra);
                    packer.AddFile("res://dlc/only.tscn", scene);
                    packer.Flush();
                    t.Check(!Dlc.Mount($"user://missing_{id}.pck"), "a missing pack is not mounted");
                    t.Check(Dlc.Mount(pack), "the pack mounts");
                    Node bonus = GD.Load<PackedScene>("res://dlc/known.tscn").Instantiate();
                    t.Check(bonus is SaveGame, "a DLC scene uses a class the game already has");
                    bonus.Free();
                    Node orphan = GD.Load<PackedScene>("res://dlc/only.tscn").Instantiate();
                    t.Check(orphan.GetScript().VariantType == Variant.Type.Nil, "a script only in the pack does not instance");
                    orphan.Free();
                    foreach (string path in new[] { pack, known, extra, scene })
                        DirAccess.RemoveAbsolute(ProjectSettings.GlobalizePath(path));
                }

                private static void Write(string path, string text)
                {
                    using var file = FileAccess.Open(path, FileAccess.ModeFlags.Write);
                    file.StoreString(text);
                }
            }
        """
        log = self.run_csharp(export_files(), tests, expect_passed=2,
                              allowed_errors=r"Cannot instantiate C# script because the associated class could not be found")
        self.assertIn("Boot: server only", log)
        self.assertNotIn("Boot: web settings", log)
        self.assertNotIn("Boot: demo content", log)
        self.assertRegex(log, r"app_userdata/Examples")
        self.assertIn("Cannot instantiate C# script because the associated class could not be found", log)

    def test_csharp_export_rules(self):
        """Every claim in csharp.md's "Exporting a C# project", reproduced with the 4.8 CLI."""
        files = export_files()
        files["export_presets.cfg"] = EXPORT_PRESETS
        files["tests/README.txt"] = "Exported by test_csharp_systems.\n"
        settings = '[application]\nrun/main_scene="res://main.tscn"\n'
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", NUGET_PACKAGES=str(NUGET_CACHE))
        editor = str(Path(EDITOR).resolve())

        def run(command, cwd, extra_env=None):
            done = subprocess.run(command, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace",
                                  env=dict(env, **(extra_env or {})), timeout=180)
            return done.returncode, done.stdout + done.stderr

        with self.dotnet_project(files, settings) as project, tempfile.TemporaryDirectory() as elsewhere:
            path = project.path
            (path / "build").mkdir()
            code, log = run(["dotnet", "new", "sln", "-n", "Examples"], path)
            self.assertEqual(code, 0, log)
            self.assertTrue((path / "Examples.slnx").is_file(), "dotnet new sln no longer writes .slnx by default")
            code, log = project.godot("--export-pack", "Linux", "build/game.pck")
            self.assertEqual(code, 0, log)
            self.assertIn("no solution file was found", log)     # an error line, yet exit 0
            (path / "Examples.slnx").unlink()
            for command in (["dotnet", "new", "sln", "-n", "Examples", "--format", "sln"],
                            ["dotnet", "sln", "Examples.sln", "add", "Examples.csproj"]):
                code, log = run(command, path)
                self.assertEqual(code, 0, log)
            code, log = project.godot("--export-pack", "Linux", "build/game.pck")
            self.assertEqual(code, 0, log)
            self.assertNotIn("no solution file was found", log)
            self.assertIn("dotnet_publish_project", log)
            # The harness feed has no runtime packs, as in a CI without NuGet access.
            self.assertIn("Export .NET Project: Failed to build project", log)
            self.assertNotIn(b"Examples.dll", (path / "build/game.pck").read_bytes())

            code, log = project.godot("--main-pack", "build/game.pck", "--quit-after", "30")
            self.assertEqual(code, 0, log)
            self.assertIn("Boot: demo content", log)                 # the preset's custom feature
            self.assertIn("Boot: server only", log)
            self.assert_clean(log)
            code, log = run([editor, "--headless", "--main-pack", str(path / "build/game.pck"), "--quit-after", "30"],
                            elsewhere)
            self.assertIn("Cannot instantiate C# script because the associated class could not be found", log)
            self.assertNotIn("Boot: demo content", log)

            (path / "build/web").mkdir()
            code, log = project.godot("--export-release", "Web", "build/web/index.html")
            self.assertNotEqual(code, 0, log)
            self.assertIn("Exporting to Web is currently not supported in Godot 4 when using C#/.NET", log)
            (path / "build/linux").mkdir()
            code, log = run([editor, "--headless", "--path", str(path), "--export-release", "Linux",
                             "build/linux/game.x86_64"], path, {"XDG_DATA_HOME": elsewhere})
            self.assertNotEqual(code, 0, log)
            self.assertIn("godot/export_templates/4.8.stable.mono/linux_release.x86_64", log)


class AndroidPerformanceCSharpExamples(DotnetExampleCase):
    def test_probe_quality_split_notice_flags_and_autostart(self):
        files = {"PerfProbe.cs": (ROOT / ANDROID / "assets/PerfProbe.cs").read_text(encoding="utf-8"),
                 "Quality.cs": csharp_snippet(ANDROID_CS, "## 1. One quality preset"),
                 "RenderStats.cs": csharp_snippet(ANDROID_CS, "## 2. Split the triangle cost"),
                 "LevelLoader.cs": csharp_snippet(ANDROID_CS, "## 3. Show the notice"),
                 "DebugFlags.cs": csharp_snippet(ANDROID_CS, "## 4. Runtime flags"),
                 "MainMenu.cs": csharp_snippet(ANDROID_CS, "## 7. Testing without touch input"),
                 "tests/level.tscn": '[gd_scene format=3]\n[node name="Level" type="Node"]\n'}
        tests = """\
            using System;
            using System.Threading.Tasks;
            using Godot;

            public class AndroidPerfTests
            {
                [GodotTest]
                public static async Task ProbeReportsAStallAndTimesSteps(TestContext t)
                {
                    t.Scratch.AddChild(new PerfProbe { Interval = 0.05, StallMs = 300.0 });
                    await t.ProcessFrames(3);
                    OS.DelayMsec(450);
                    await t.ProcessFrames(4);
                    OS.DelayMsec(60);
                    await t.ProcessFrames(1);
                    t.Equal(42, PerfProbe.Measure("double", () => 21 * 2), "Measure returns the step's result");
                    int ran = 0;
                    PerfProbe.Measure("count", () => { ran++; });
                    t.Equal(1, ran, "the Action overload runs the step once");
                }

                [GodotTest]
                public static void QualityPresetReachesCodeBuiltNodes(TestContext t)
                {
                    var scene = new Node3D();
                    t.Scratch.AddChild(scene);
                    var env = new WorldEnvironment { Environment = new Godot.Environment { GlowEnabled = true } };
                    var sun = new DirectionalLight3D();
                    var lamp = new OmniLight3D();
                    lamp.AddToGroup("decor_lights");
                    scene.AddChild(env);
                    scene.AddChild(sun);
                    scene.AddChild(lamp);
                    Quality.Apply(scene, true);
                    Viewport vp = scene.GetViewport();
                    t.Check(vp.Msaa3D == Viewport.Msaa.Disabled && vp.MeshLodThreshold == 8.0f, "MSAA off, LOD threshold up");
                    t.Equal(Viewport.Scaling3DModeEnum.Bilinear, vp.Scaling3DMode, "bilinear outside Forward+");
                    t.Check(!env.Environment.GlowEnabled && !lamp.Visible, "glow and decor lights off");
                    t.Equal(DirectionalLight3D.ShadowMode.Parallel2Splits, sun.DirectionalShadowMode, "two shadow splits");
                    Quality.Apply(scene);                     // desktop: no "mobile" feature
                    t.Check(vp.Msaa3D == Viewport.Msaa.Msaa2X && env.Environment.GlowEnabled && lamp.Visible, "full quality on desktop");
                    t.Equal(DirectionalLight3D.ShadowMode.Parallel4Splits, sun.DirectionalShadowMode, "four shadow splits");
                }

                [GodotTest]
                public static void RenderSplitIsZeroHeadless(TestContext t)
                {
                    var stats = new RenderStats();
                    t.Scratch.AddChild(stats);
                    t.Equal("visible: 0k tris, 0 draws | shadows: 0k tris, 0 draws", stats.RenderSplit(), "headless reports zeros");
                }

                [GodotTest]
                public static async Task NoticeShowsBeforeTheContentAndLeavesAfter(TestContext t)
                {
                    var content = new PackedScene();
                    var level = new Node3D { Name = "Level" };
                    content.Pack(level);
                    level.Free();
                    var loader = new LevelLoader { Content = content };
                    t.Scratch.AddChild(loader);
                    t.Check(loader.GetChildCount() == 1 && loader.GetChild(0) is Label, "the notice comes first");
                    for (int i = 0; i < 10 && !loader.HasNode("Level"); i++)
                        await t.ProcessFrames(1);
                    t.Check(loader.HasNode("Level") && loader.GetChild(0) is Label, "content built while the notice is up");
                    await t.ProcessFrames(10);
                    t.Check(loader.GetChildCount() == 1 && loader.HasNode("Level"), "the notice leaves afterwards");
                    var freed = new LevelLoader { Content = content };
                    t.Scratch.AddChild(freed);
                    await t.ProcessFrames(1);
                    freed.Free();                              // the player backs out during the notice
                    await t.ProcessFrames(10);
                }

                [GodotTest]
                public static void FlagFilesToggleDebugFeatures(TestContext t)
                {
                    string name = "test_" + Guid.NewGuid().ToString("N");
                    t.Check(!DebugFlags.Has(name), "no file, no flag");
                    FileAccess.Open("user://debug_" + name, FileAccess.ModeFlags.Write).Close();
                    t.Check(OS.IsDebugBuild() && DebugFlags.Has(name), "the file turns it on in a debug build");
                    DirAccess.RemoveAbsolute(ProjectSettings.GlobalizePath("user://debug_" + name));
                }

                [GodotTest]
                public static async Task AutostartFlagStartsTheGame(TestContext t)
                {
                    string flag = ProjectSettings.GlobalizePath("user://autostart");
                    DirAccess.RemoveAbsolute(flag);
                    t.Scratch.AddChild(new MainMenu { FirstLevel = "res://tests/level.tscn" });
                    await t.Seconds(2.3);
                    t.Check(t.Tree.CurrentScene == null, "without the flag the menu waits");
                    FileAccess.Open("user://autostart", FileAccess.ModeFlags.Write).Close();
                    try
                    {
                        t.Scratch.AddChild(new MainMenu { FirstLevel = "res://tests/level.tscn" });
                        await t.Seconds(2.3);
                        t.Check(t.Tree.CurrentScene != null && t.Tree.CurrentScene.Name == "Level", "the flag starts the first level");
                    }
                    finally
                    {
                        DirAccess.RemoveAbsolute(flag);
                        t.Tree.CurrentScene?.QueueFree();
                    }
                }
            }
        """
        # A Spanish locale: the probe's numbers must still use a dot, as the PERF format expects.
        with mock.patch.dict(os.environ, {"LC_ALL": "es_ES.UTF-8", "LANG": "es_ES.UTF-8"}):
            log = self.run_csharp(files, tests, expect_passed=6)
        self.assertRegex(log, r"PERF start renderer=")
        self.assertRegex(log, r"PERF stall \d+ ms in .*pipelines compiled meanwhile: \d+")
        self.assertRegex(log, r"PERF \S+ fps=\d+\.\d worst=\d+ms gpu=\d+\.\dms .*tris=\d+k draws=\d+ "
                              r"vram=\d+MB pipelines=\d+ scale3d=\d\.\d\d")
        self.assertIn("PERF step double:", log)
        self.assertIn("PERF step count:", log)
