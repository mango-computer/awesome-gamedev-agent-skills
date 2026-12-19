"""C# versions of godot-state-machines (references/csharp.md and the C# templates)."""
from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet, input_actions

SKILL = "skills/godot/godot-state-machines"
CS = SKILL + "/references/csharp.md"
INPUT = input_actions("move_left", "move_right", "jump", "dash")
STATES = ("Idle", "Run", "Jump", "Fall", "Dash")


def templates():
    return {name: (ROOT / SKILL / "assets" / name).read_text(encoding="utf-8")
            for name in ("State.cs", "StateMachine.cs")}


def player_files():
    """The full C# player as a project would hold it, plus a level with a floor."""
    files = templates()
    files["PlayerState.cs"] = csharp_snippet(CS, "## 3. A typed family", 0)
    files["JumpState.cs"] = csharp_snippet(CS, "## 3. A typed family", 1)
    for index, name in enumerate(["Player.cs", "IdleState.cs", "RunState.cs", "FallState.cs", "DashState.cs"]):
        files[name] = csharp_snippet(CS, "## The full player", index)
    scripts = "".join(f'[ext_resource type="Script" path="res://{name}State.cs" id="{name}"]\n' for name in STATES)
    nodes = "".join(f'[node name="{name}" type="Node" parent="Player/StateMachine"]\n'
                    f'unique_name_in_owner = true\nscript = ExtResource("{name}")\n' for name in STATES)
    files["tests/flat_floor.tscn"] = (
        '[gd_scene format=3]\n'
        '[ext_resource type="Script" path="res://Player.cs" id="player"]\n'
        '[ext_resource type="Script" path="res://StateMachine.cs" id="machine"]\n' + scripts +
        '[sub_resource type="RectangleShape2D" id="floor_shape"]\nsize = Vector2(400, 20)\n'
        '[sub_resource type="RectangleShape2D" id="body_shape"]\nsize = Vector2(16, 16)\n'
        '[node name="Level" type="Node2D"]\n'
        '[node name="Floor" type="StaticBody2D" parent="."]\n'
        '[node name="Shape" type="CollisionShape2D" parent="Floor"]\nshape = SubResource("floor_shape")\n'
        '[node name="Player" type="CharacterBody2D" parent="."]\nposition = Vector2(0, -19)\nscript = ExtResource("player")\n'
        '[node name="Shape" type="CollisionShape2D" parent="Player"]\nshape = SubResource("body_shape")\n'
        '[node name="StateMachine" type="Node" parent="Player" node_paths=PackedStringArray("InitialState")]\n'
        'script = ExtResource("machine")\nInitialState = NodePath("Fall")\nDrivePhysics = false\n' + nodes)
    return files


class StateMachineCSharpExamples(DotnetExampleCase):
    def test_templates_queue_lock_force_and_forward(self):
        files = templates()
        files["tests/ProbeState.cs"] = """\
            using System.Collections.Generic;
            using Godot;

            public partial class ProbeState : State
            {
                public List<string> Events;
                public State OnEnter;
                public State OnTick;
                public int Ticks;

                public override void Enter(State previous)
                {
                    Events.Add($"enter {Name}<-{(previous == null ? "-" : previous.Name)}");
                    if (OnEnter == null)
                        return;
                    State next = OnEnter;
                    OnEnter = null;
                    Machine.TransitionTo(next);
                    Events.Add($"after request in {Name}");
                }

                public override void Exit(State next) => Events.Add($"exit {Name}->{(next == null ? "-" : next.Name)}");

                public override State PhysicsUpdate(double delta)
                {
                    Ticks++;
                    State next = OnTick;
                    OnTick = null;
                    return next;
                }

                public override State HandleInput(InputEvent inputEvent) =>
                    inputEvent.IsActionPressed("ui_accept") ? GetParent().GetNode<State>("C") : null;
            }
        """
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class TemplateTests
            {
                [GodotTest]
                public static async Task QueuesLocksForcesAndForwards(TestContext t)
                {
                    var events = new List<string>();
                    var actor = new Node();
                    var machine = new StateMachine();
                    actor.AddChild(machine);
                    var states = new Dictionary<string, ProbeState>();
                    foreach (string name in new[] { "A", "B", "C" })
                    {
                        var state = new ProbeState { Name = name, Events = events };
                        machine.AddChild(state);
                        states[name] = state;
                    }
                    machine.InitialState = states["A"];
                    states["A"].OnEnter = states["B"];
                    var changes = new List<string>();
                    machine.StateChanged += (from, to) => changes.Add($"{(from == null ? "-" : from.Name)}>{to.Name}");
                    t.Scratch.AddChild(actor);
                    t.Check(machine.Current == null && machine.Actor == actor, "start is deferred; actor defaults to the parent");
                    await t.ProcessFrames(1);
                    t.Equal("enter A<--|after request in A|exit A->B|enter B<-A", string.Join("|", events), "request inside Enter is queued");
                    t.Equal("->A|A>B", string.Join("|", changes), "StateChanged per step");
                    t.Check(machine.Current == states["B"] && machine.Previous == states["A"], "Current and Previous");
                    await t.PhysicsFrames(2);
                    t.Check(states["B"].Ticks >= 1 && states["A"].Ticks == 0 && states["C"].Ticks == 0, "only the active state ticks");
                    states["B"].OnTick = states["C"];
                    await t.PhysicsFrames(1);
                    t.Check(machine.Current == states["C"] && machine.TimeInState < 0.02, "returned state applied, time reset");
                    machine.TransitionTo(states["C"]);
                    t.Equal("enter C<-B", events[^1], "same state ignored");
                    machine.TransitionTo(states["C"], force: true);
                    t.Equal("exit C->C|enter C<-C", string.Join("|", events.GetRange(events.Count - 2, 2)), "force re-enters");
                    machine.Locked = true;
                    machine.TransitionTo(states["A"]);
                    t.Check(machine.Current == states["C"], "Locked ignores requests");
                    machine.TransitionTo(states["A"], force: true);
                    t.Check(machine.Current == states["A"], "force passes the lock");
                    machine.Locked = false;
                    Input.ParseInputEvent(new InputEventAction { Action = "ui_accept", Pressed = true });
                    await t.ProcessFrames(2);
                    t.Check(machine.Current == states["C"], "HandleInput's return switches state");
                    machine.Stop();
                    t.Check(machine.Current == null && events[^1] == "exit C->-", "Stop exits");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1)

    def test_enum_player_lands_jumps_falls_and_runs(self):
        files = {"SimplePlayer.cs": csharp_snippet(CS, "## 1. A few states with enum and switch")}
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class EnumPlayerTests
            {
                [GodotTest]
                public static async Task LandsJumpsFallsAndRuns(TestContext t)
                {
                    var floor = new StaticBody2D();
                    floor.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = new Vector2(400, 20) } });
                    t.Scratch.AddChild(floor);
                    var player = new SimplePlayer { Position = new Vector2(0, -19) };
                    player.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = new Vector2(16, 16) } });
                    var path = new List<string>();
                    player.StateChanged += to => path.Add(to.ToString());
                    t.Scratch.AddChild(player);
                    await t.PhysicsFrames(10);
                    t.Equal("Idle", string.Join(",", path), "starts in Fall and lands");
                    Input.ActionPress("jump");
                    await t.PhysicsFrames(2);
                    Input.ActionRelease("jump");
                    await t.PhysicsFrames(90);
                    t.Equal("Idle,Jump,Fall,Idle", string.Join(",", path), "jump, fall, land");
                    Input.ActionPress("move_right");
                    await t.PhysicsFrames(5);
                    Input.ActionRelease("move_right");
                    t.Check(player.Current == SimplePlayer.State.Run && player.Velocity.X > 0f, "runs right");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1, project_settings=INPUT)

    def test_player_family_runs_jumps_dashes_and_coyote_jumps(self):
        files = player_files()
        files["tests/PlayerStateTests.cs"] = csharp_snippet(CS, "## 4. Headless test")  # the published test
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class PlayerFamilyTests
            {
                [GodotTest]
                public static async Task RunDashAndCoyoteJump(TestContext t)
                {
                    Node level = t.Load<PackedScene>("res://tests/flat_floor.tscn").Instantiate();
                    t.Scratch.AddChild(level);
                    var player = level.GetNode<Player>("Player");
                    var machine = level.GetNode<StateMachine>("Player/StateMachine");
                    var path = new List<string>();
                    machine.StateChanged += (from, to) => path.Add(to.Name);
                    await t.PhysicsFrames(10);
                    t.Equal("Fall,Idle", string.Join(",", path), "spawns in Fall, lands in Idle");
                    Input.ActionPress("move_right");
                    await t.PhysicsFrames(10);
                    t.Check(machine.Current.Name == "Run" && player.Velocity.X > 0f, "runs right");
                    Input.ActionRelease("move_right");
                    await t.PhysicsFrames(3);
                    Input.ActionPress("dash");
                    await t.PhysicsFrames(2);
                    Input.ActionRelease("dash");
                    t.Check(machine.Current.Name == "Dash" && Mathf.Abs(player.Velocity.X) == player.DashSpeed, "dash starts");
                    await t.PhysicsFrames(30);
                    t.Check(machine.Current.Name == "Idle", "dash ends on the floor in Idle");
                    player.Position = new Vector2(190, -19);
                    player.ResetPhysicsInterpolation();
                    await t.PhysicsFrames(3);
                    Input.ActionPress("move_right");
                    for (int i = 0; i < 60 && machine.Current.Name != "Fall"; i++)
                        await t.PhysicsFrames(1);
                    Input.ActionRelease("move_right");
                    t.Equal("Fall", (string)machine.Current.Name, "walked off the ledge");
                    Input.ActionPress("jump");
                    await t.PhysicsFrames(2);
                    Input.ActionRelease("jump");
                    t.Equal("Jump", (string)machine.Current.Name, "coyote jump from Fall");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=2, project_settings=INPUT)

    def test_pushdown_pause_and_nested_grounded_machine(self):
        files = player_files()
        for index, name in enumerate(["StackStateMachine.cs", "PlayingState.cs", "PausedState.cs"]):
            files[name] = csharp_snippet(CS, "## Pushdown interruptions", index)
        files["GroundedState.cs"] = csharp_snippet(CS, "## A nested machine", 0)
        files["GroundedIdleState.cs"] = csharp_snippet(CS, "## A nested machine", 1)
        files["GroundedRunState.cs"] = """\
            using Godot;

            public partial class GroundedRunState : PlayerState
            {
                public override State PhysicsUpdate(double delta)
                {
                    Player.Velocity = Player.Velocity with { X = Player.MoveAxis() * Player.Speed };
                    return Player.MoveAxis() == 0f ? Idle : null;
                }
            }
        """
        fall = files["FallState.cs"]
        files["NestedFallState.cs"] = fall.replace("class FallState", "class NestedFallState").replace(
            "return axis == 0f ? Idle : Run;", 'return GetNode<State>("%Grounded");')
        self.assertNotIn("? Idle : Run", files["NestedFallState.cs"])
        files["level.tscn"] = '[gd_scene format=3]\n[node name="Level" type="Node2D"]\n'
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class PushdownAndNestedTests
            {
                [GodotTest]
                public static async Task PausePushesAndPops(TestContext t)
                {
                    var flow = new StackStateMachine { ProcessMode = Node.ProcessModeEnum.Always };
                    var playing = new PlayingState { Name = "Playing", LevelPath = "res://level.tscn" };
                    var paused = new PausedState { Name = "Paused" };
                    foreach (State state in new State[] { playing, paused })
                    {
                        flow.AddChild(state);
                        state.Owner = flow;
                        state.UniqueNameInOwner = true;
                    }
                    flow.InitialState = playing;
                    t.Scratch.AddChild(flow);
                    await t.ProcessFrames(2);
                    Node level = t.Tree.CurrentScene;
                    t.Check(level != null && level.Name == "Level", "Playing loads the level");
                    var escape = new InputEventAction { Action = "ui_cancel", Pressed = true };
                    Input.ParseInputEvent(escape);
                    await t.ProcessFrames(2);
                    t.Check(flow.Current == paused && t.Tree.Paused, "Escape pushes Paused");
                    Input.ParseInputEvent(escape);
                    await t.ProcessFrames(2);
                    t.Check(flow.Current == playing && !t.Tree.Paused && t.Tree.CurrentScene == level, "Escape pops back without reloading");
                }

                [GodotTest]
                public static async Task GroundedRunsItsOwnMachine(TestContext t)
                {
                    Node scene = t.Load<PackedScene>("res://tests/flat_floor.tscn").Instantiate();
                    var outer = scene.GetNode<StateMachine>("Player/StateMachine");
                    outer.GetNode("Idle").Free();
                    outer.GetNode("Run").Free();
                    var grounded = new GroundedState { Name = "Grounded" };
                    outer.AddChild(grounded);
                    grounded.Owner = scene;
                    grounded.UniqueNameInOwner = true;
                    var sub = new StateMachine { Name = "StateMachine", Autostart = false, DrivePhysics = false };
                    grounded.AddChild(sub);
                    sub.Owner = scene;
                    var idle = new GroundedIdleState { Name = "Idle" };
                    var run = new GroundedRunState { Name = "Run" };
                    foreach (State state in new State[] { idle, run })
                    {
                        sub.AddChild(state);
                        state.Owner = scene;
                        state.UniqueNameInOwner = true;
                    }
                    sub.InitialState = idle;
                    outer.GetNode("Fall").Free();      // a C# node cannot swap its script: replace the node
                    var fall = new NestedFallState { Name = "Fall" };
                    outer.AddChild(fall);
                    fall.Owner = scene;
                    fall.UniqueNameInOwner = true;
                    outer.InitialState = fall;
                    var player = scene.GetNode<Player>("Player");
                    var outerPath = new List<string>();
                    t.Scratch.AddChild(scene);
                    outer.StateChanged += (from, to) => outerPath.Add(to.Name);
                    await t.PhysicsFrames(10);
                    t.Check(outer.Current == grounded && sub.Current == idle, "lands in Grounded > Idle");
                    Input.ActionPress("move_right");
                    await t.PhysicsFrames(5);
                    Input.ActionRelease("move_right");
                    t.Check(sub.Current == run && player.Velocity.X > 0f, "Grounded > Run");
                    Input.ActionPress("jump");
                    await t.PhysicsFrames(2);
                    Input.ActionRelease("jump");
                    t.Check(outer.Current.Name == "Jump" && sub.Current == null, "Jump stops the sub-machine");
                    await t.PhysicsFrames(90);
                    t.Check(outer.Current == grounded && sub.Current == idle, "lands back in Grounded > Idle");
                    t.Equal("Jump,Fall,Grounded", string.Join(",", outerPath.GetRange(outerPath.Count - 3, 3)), "outer path");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=2, project_settings=INPUT)

    def test_await_sequence_stops_when_left_and_debug_label(self):
        files = player_files()
        files["ChargeState.cs"] = csharp_snippet(CS, "## Timed steps with await")
        files["StateLabel.cs"] = csharp_snippet(CS, "## A debug label")
        files["HoldState.cs"] = "using Godot;\n\npublic partial class HoldState : State\n{\n}\n"
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class TimedStepTests
            {
                [GodotTest]
                public static async Task LungeOnlyWhileStillCharging(TestContext t)
                {
                    Node level = t.Load<PackedScene>("res://tests/flat_floor.tscn").Instantiate();
                    var machine = level.GetNode<StateMachine>("Player/StateMachine");
                    var charge = new ChargeState { Name = "Charge" };
                    var hold = new HoldState { Name = "Hold" };
                    foreach (State state in new State[] { charge, hold })
                    {
                        machine.AddChild(state);
                        state.Owner = level;
                    }
                    var label = new StateLabel { Machine = machine };
                    level.AddChild(label);
                    t.Scratch.AddChild(level);
                    var player = level.GetNode<Player>("Player");
                    await t.PhysicsFrames(10);
                    t.Equal("Idle", label.Text, "label follows the state");
                    machine.TransitionTo(charge);
                    await t.Seconds(0.05);
                    machine.TransitionTo(hold);
                    await t.Seconds(0.3);
                    t.Check(player.Velocity.X == 0f && label.Text == "Hold", "no late lunge after leaving Charge");
                    machine.TransitionTo(charge);
                    await t.Seconds(0.3);
                    t.Check(machine.Current == charge && player.Velocity.X == player.DashSpeed, "lunges while charging");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=1, project_settings=INPUT)

    def test_checker_reads_csharp_machines(self):
        files = player_files()
        files["check_state_machine.gd"] = (ROOT / SKILL / "assets/check_state_machine.gd").read_text(encoding="utf-8")
        files["LeakyState.cs"] = ("using Godot;\n\npublic partial class LeakyState : State\n{\n"
                                  "    public override void _PhysicsProcess(double delta) { }\n}\n")
        files["leaky.tscn"] = (
            '[gd_scene format=3]\n'
            '[ext_resource type="Script" path="res://StateMachine.cs" id="machine"]\n'
            '[ext_resource type="Script" path="res://LeakyState.cs" id="leaky"]\n'
            '[node name="Thing" type="Node2D"]\n'
            '[node name="Machine" type="Node" parent="." node_paths=PackedStringArray("InitialState")]\n'
            'script = ExtResource("machine")\nInitialState = NodePath("Leaky")\n'
            '[node name="Leaky" type="Node" parent="Machine"]\nscript = ExtResource("leaky")\n')
        with self.dotnet_project(files, INPUT) as project:
            code, log = project.godot("--script", "res://check_state_machine.gd", "--", "res://tests/flat_floor.tscn")
            self.assertEqual(code, 0, log)
            self.assertIn("Player/StateMachine: Fall -> Idle", log)
            self.assertIn("Results: 0 error(s), 0 warning(s)", log)
            code, log = project.godot("--script", "res://check_state_machine.gd", "--", "res://leaky.tscn")
            self.assertEqual(code, 0, log)
            self.assertRegex(log, r"Machine/Leaky defines _(PhysicsProcess|physics_process)\(\)")
            self.assertIn("Machine: Leaky", log)
