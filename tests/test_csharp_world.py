"""C# versions of the Godot world skills: 2D movement, physics, tilemap, navigation, 3D essentials."""
import struct
import textwrap
import zlib

from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet, input_actions

GODOT = "skills/godot/"
MOVE = GODOT + "godot-2d-movement/references/csharp.md"
MOVE_INPUT = input_actions("move_left", "move_right", "move_up", "move_down", "jump")
PHYS = GODOT + "godot-physics/references/csharp.md"
TILE = GODOT + "godot-tilemap/references/csharp.md"
NAV = GODOT + "godot-navigation/references/csharp.md"
THREE_D = GODOT + "godot-3d-essentials/references/csharp.md"
JOLT = '[physics]\n3d/physics_engine="Jolt Physics"\n'


def wrap(name, base, body, usings="using Godot;\n"):
    """A partial class around a published method-level fragment."""
    return f"{usings}\npublic partial class {name} : {base}\n{{\n{textwrap.indent(body, '    ')}\n}}\n"


def png(width, height):
    """A blank RGBA PNG, for an atlas texture that Godot imports."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\x80\x80\x80\xff" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def asset(relative):
    return (ROOT / GODOT / relative).read_text(encoding="utf-8")


def body_scene(script, base="CharacterBody2D"):
    """A scene whose root runs `script` with a 16x16 collision box."""
    return ('[gd_scene format=3]\n'
            f'[ext_resource type="Script" path="res://{script}" id="1"]\n'
            '[sub_resource type="RectangleShape2D" id="Body"]\nsize = Vector2(16, 16)\n'
            f'[node name="Player" type="{base}"]\nscript = ExtResource("1")\n'
            '[node name="Shape" type="CollisionShape2D" parent="."]\nshape = SubResource("Body")\n')


class MovementCSharpExamples(DotnetExampleCase):
    def test_behaviour_test_plays_both_csharp_controllers(self):
        files = {
            "PlatformerController.cs": csharp_snippet(MOVE, "## 1. Platformer controller"),
            "TopDownController.cs": csharp_snippet(MOVE, "## 2. Top-down 8-direction movement"),
            "platformer.tscn": body_scene("PlatformerController.cs"),
            "top_down.tscn": body_scene("TopDownController.cs"),
            "tests/test_character_controller.gd": asset("godot-2d-movement/assets/test_character_controller.gd"),
        }
        with self.dotnet_project(files) as project:
            for scene in ("platformer", "top_down"):
                with self.subTest(scene=scene):
                    code, log = project.godot("--script", "res://tests/test_character_controller.gd", "--",
                                              f"res://{scene}.tscn")
                    self.assertEqual(code, 0, log)
                    self.assertIn("controller checks failed: 0", log)
                    self.assert_clean(log)
            # C# gotcha: a script added after the last build loads as a bare body.
            (project.path / "Unbuilt.cs").write_text(
                csharp_snippet(MOVE, "## 1. Platformer controller").replace(
                    "class PlatformerController", "class Unbuilt"), encoding="utf-8")
            (project.path / "unbuilt.tscn").write_text(body_scene("Unbuilt.cs"), encoding="utf-8")
            code, log = project.godot("--script", "res://tests/test_character_controller.gd", "--",
                                      "res://unbuilt.tscn")
            self.assertEqual(code, 1, log)
            self.assertIn("Cannot instantiate C# script because the associated class could not be found", log)
            self.assertIn("FAIL pressing 'jump' on the floor gives upward velocity", log)

    def test_touch_damage_bounce_and_acceleration(self):
        files = {
            "ContactHero.cs": wrap("ContactHero", "CharacterBody2D",
                                   "public int Hits;\n\n" + csharp_snippet(MOVE, "## 3. React to what the body touched")
                                   + "\nprivate void TakeDamage(int amount) => Hits += amount;"),
            "Bouncer.cs": wrap("Bouncer", "CharacterBody2D",
                               csharp_snippet(MOVE, "## move_and_collide(): manual collision response")),
            "RampController.cs": wrap("RampController", "CharacterBody2D",
                                      "[Export] public float Speed { get; set; } = 200f;\n"
                                      + csharp_snippet(MOVE, "## Acceleration and friction")),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class TouchTests
            {
                static StaticBody2D Box(Node parent, Vector2 at, Vector2 size)
                {
                    var box = new StaticBody2D { Position = at };
                    box.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = size } });
                    parent.AddChild(box);
                    return box;
                }

                static T Body<T>(Node parent, T body, Vector2 at) where T : CharacterBody2D
                {
                    body.Position = at;
                    body.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = new Vector2(16, 16) } });
                    parent.AddChild(body);
                    return body;
                }

                [GodotTest]
                public static async Task OnlyEnemiesHurt(TestContext t)
                {
                    Box(t.Scratch, new Vector2(0, 40), new Vector2(40, 20)).AddToGroup("enemies");
                    Box(t.Scratch, new Vector2(200, 40), new Vector2(40, 20));
                    var hurt = Body(t.Scratch, new ContactHero(), Vector2.Zero);
                    var safe = Body(t.Scratch, new ContactHero(), new Vector2(200, 0));
                    hurt.Velocity = safe.Velocity = new Vector2(0, 300);
                    await t.PhysicsFrames(20);
                    t.Check(hurt.Hits >= 1, $"landing on an enemy hurts (hits {hurt.Hits})");
                    t.Equal(0, safe.Hits, "landing on a plain floor does not");
                }

                [GodotTest]
                public static async Task MoveAndCollideBounces(TestContext t)
                {
                    Box(t.Scratch, new Vector2(100, 0), new Vector2(20, 200));
                    var ball = Body(t.Scratch, new Bouncer(), Vector2.Zero);
                    ball.Velocity = new Vector2(300, 0);
                    await t.PhysicsFrames(30);
                    t.Check(ball.Velocity.X < -299f && ball.Position.X < 80f, $"bounced back: {ball.Velocity} at {ball.Position}");
                }

                [GodotTest]
                public static async Task RampsUpAndSlowsDown(TestContext t)
                {
                    var body = Body(t.Scratch, new RampController(), Vector2.Zero);
                    Input.ActionPress("move_right");
                    await t.PhysicsFrames(2);
                    float early = body.Velocity.X;
                    await t.PhysicsFrames(20);
                    t.Check(early > 0f && early < 100f, $"accelerates over several ticks (got {early})");
                    t.Equal(200f, body.Velocity.X, "reaches Speed");
                    Input.ActionRelease("move_right");
                    await t.PhysicsFrames(2);
                    float braking = body.Velocity.X;
                    await t.PhysicsFrames(20);
                    t.Check(braking > 0f && braking < 200f, $"friction slows over several ticks (got {braking})");
                    t.Equal(0f, body.Velocity.X, "stops");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=3, project_settings=MOVE_INPUT)

    def test_moving_platform_carries_a_body_and_brains_share_one_interface(self):
        brains = "## Input from a swappable brain"
        files = {
            "MovingPlatform.cs": csharp_snippet(MOVE, "## Moving platforms"),
            "Brain.cs": csharp_snippet(MOVE, brains, 0),
            "PlayerBrain.cs": csharp_snippet(MOVE, brains, 1),
            "ChaseBrain.cs": csharp_snippet(MOVE, brains, 2),
            # Pattern 1 with the brain calls the reference describes in place of Input.
            "BrainController.cs": csharp_snippet(MOVE, "## 1. Platformer controller")
                .replace("class PlatformerController", "class BrainController")
                .replace("JumpVelocity { get; set; } = -400f;",
                         "JumpVelocity { get; set; } = -400f;\n    [Export] public Brain Brain { get; set; }")
                .replace('Input.IsActionJustPressed("jump")', "Brain.WantsJump()")
                .replace('Input.GetAxis("move_left", "move_right")', "Brain.MoveAxis()"),
            "Rider.cs": wrap("Rider", "CharacterBody2D",
                             "public override void _PhysicsProcess(double delta)\n{\n"
                             "    Velocity += GetGravity() * (float)delta;\n    MoveAndSlide();\n}"),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class PlatformAndBrainTests
            {
                static T Shaped<T>(T body, Vector2 size) where T : Node2D
                {
                    body.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = size } });
                    return body;
                }

                [GodotTest]
                public static async Task PlatformCarriesTheRider(TestContext t)
                {
                    var platform = Shaped(new MovingPlatform(), new Vector2(200, 16));
                    var rider = Shaped(new Rider { Position = new Vector2(0, -20) }, new Vector2(16, 16));
                    t.Scratch.AddChild(platform);
                    t.Scratch.AddChild(rider);
                    await t.PhysicsFrames(60);
                    float platformX = platform.Position.X, riderX = rider.Position.X;
                    await t.PhysicsFrames(45);
                    float moved = platform.Position.X - platformX;
                    t.Check(moved > 20f, $"the platform moves (moved {moved})");
                    t.Check(Mathf.Abs(rider.Position.X - riderX - moved) < 3f, $"the rider moves with it ({rider.Position.X - riderX} vs {moved})");
                }

                [GodotTest]
                public static async Task BrainsShareOneInterface(TestContext t)
                {
                    var target = new Node2D { Position = new Vector2(-500, 0) };
                    t.Scratch.AddChild(target);
                    var floor = Shaped(new StaticBody2D { Position = new Vector2(0, 40) }, new Vector2(2000, 20));
                    var wall = Shaped(new StaticBody2D { Position = new Vector2(-150, 0) }, new Vector2(20, 200));
                    t.Scratch.AddChild(floor);
                    t.Scratch.AddChild(wall);
                    var chase = new ChaseBrain { Target = target };
                    var enemy = Shaped(new BrainController { Brain = chase, JumpVelocity = -100f }, new Vector2(16, 16));
                    enemy.AddChild(chase);
                    t.Scratch.AddChild(enemy);
                    t.Equal(-1f, chase.MoveAxis(), "the chase brain heads for the target");
                    var player = new PlayerBrain();
                    enemy.AddChild(player);
                    t.Check(player.MoveAxis() == 0f && !player.WantsJump(), "the player brain is idle without input");
                    Input.ActionPress("move_left");
                    t.Equal(-1f, player.MoveAxis(), "the player brain reads the Input Map");
                    Input.ActionRelease("move_left");
                    Brain idle = new Brain();
                    t.Check(idle.MoveAxis() == 0f && !idle.WantsJump(), "the base brain stands still");
                    idle.Free();
                    bool jumped = false;
                    for (int i = 0; i < 180 && !jumped; i++)
                    {
                        await t.PhysicsFrames(1);
                        jumped = enemy.Velocity.Y < 0f;
                    }
                    t.Check(enemy.Position.X < -100f, $"the controller walks to the wall ({enemy.Position})");
                    t.Check(jumped, "blocked by the wall on the floor, the chase brain jumps");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=2, project_settings=MOVE_INPUT)


class PhysicsCSharpExamples(DotnetExampleCase):
    def test_2d_ray_area_test_layers_and_hurtbox(self):
        files = {
            "Walker.cs": wrap("Walker", "CharacterBody2D", csharp_snippet(PHYS, "## 2. One-shot ray")),
            "LayerHelpers.cs": wrap("LayerHelpers", "Area2D", "public bool Apply(int bit, bool enabled)\n{\n"
                                    + csharp_snippet(PHYS, "## Collision layer/mask helpers") + "return onLayer;\n}"),
            "Hurtbox.cs": csharp_snippet(PHYS, "## C# gotchas"),
            "tests/PhysicsTests.cs": csharp_snippet(PHYS, "## 3. Headless test that an Area sees a body"),
            "levels/test_arena.tscn": (
                '[gd_scene format=3]\n'
                '[sub_resource type="RectangleShape2D" id="box"]\nsize = Vector2(32, 32)\n'
                '[node name="Arena" type="Node2D"]\n'
                '[node name="Hurtbox" type="Area2D" parent="."]\n'
                '[node name="Shape" type="CollisionShape2D" parent="Hurtbox"]\nshape = SubResource("box")\n'
                '[node name="Player" type="CharacterBody2D" parent="."]\nposition = Vector2(20, 0)\n'
                '[node name="Shape" type="CollisionShape2D" parent="Player"]\nshape = SubResource("box")\n'),
        }
        tests = """\
            using System.Collections.Generic;
            using System.Threading.Tasks;
            using Godot;

            public class QueryTests
            {
                static T Boxed<T>(T body, Vector2 at, Vector2 size, uint layer) where T : CollisionObject2D
                {
                    body.Position = at;
                    body.CollisionLayer = layer;
                    body.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = size } });
                    return body;
                }

                [GodotTest]
                public static async Task RaySkipsTheCasterAndOtherLayers(TestContext t)
                {
                    var walker = Boxed(new Walker(), Vector2.Zero, new Vector2(16, 16), 2);
                    var floor = Boxed(new StaticBody2D(), new Vector2(0, 24), new Vector2(100, 8), 2);
                    t.Scratch.AddChild(walker);
                    t.Scratch.AddChild(floor);
                    t.Scratch.AddChild(Boxed(new StaticBody2D(), new Vector2(200, 24), new Vector2(100, 8), 1));
                    await t.PhysicsFrames(2);
                    var hit = walker.GroundUnder(new Vector2(0, -32));
                    t.Check(hit.Count > 0 && hit["collider"].As<Node2D>() == floor, "the ray passes the caster and hits the floor");
                    t.Check(hit.Count > 0 && Mathf.IsEqualApprox(((Vector2)hit["position"]).Y, 20f), "hit position is the floor's top");
                    t.Equal(0, walker.GroundUnder(new Vector2(200, -32)).Count, "a floor on layer 1 is not in the mask");
                }

                [GodotTest]
                public static void LayerHelpersUseOneBasedBits(TestContext t)
                {
                    var area = new LayerHelpers();
                    t.Scratch.AddChild(area);
                    t.Check(area.Apply(3, true), "bit 3 reads back as set");
                    t.Equal(5u, area.CollisionLayer, "raw layer bitmask");
                    t.Equal(4u, area.CollisionMask, "bit 3 is 1 << 2");
                }

                [GodotTest]
                public static async Task HurtboxReportsOnceThenStops(TestContext t)
                {
                    var hurtbox = Boxed(new Hurtbox(), Vector2.Zero, new Vector2(32, 32), 1);
                    var hits = new List<string>();
                    hurtbox.Hit += body => hits.Add(body.Name);
                    t.Scratch.AddChild(hurtbox);
                    t.Scratch.AddChild(Boxed(new StaticBody2D { Name = "First" }, new Vector2(10, 0), new Vector2(16, 16), 1));
                    await t.PhysicsFrames(4);
                    t.Check(!hurtbox.Monitoring, "monitoring is off after the first hit");
                    t.Scratch.AddChild(Boxed(new StaticBody2D { Name = "Second" }, new Vector2(-10, 0), new Vector2(16, 16), 1));
                    await t.PhysicsFrames(4);
                    t.Equal("First", string.Join(",", hits), "one Hit, for the first body");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=4)

    def test_3d_rigid_bodies_and_space_queries_on_both_engines(self):
        files = {
            "Crate.cs": csharp_snippet(PHYS, "## 1. RigidBody: impulse"),
            "ControlledBody.cs": wrap("ControlledBody", "RigidBody3D",
                                      "public void Control(Vector3 v, Vector3 pos, Vector3 t)\n{\n"
                                      + csharp_snippet(PHYS, "## RigidBody control", 0) + "}"),
            "CappedBody.cs": wrap("CappedBody", "RigidBody3D",
                                  "public float MaxSpeed = 5f;\n\n" + csharp_snippet(PHYS, "## RigidBody control", 1)),
            "Prober3D.cs": wrap("Prober3D", "StaticBody3D",
                                "public (Godot.Collections.Dictionary Hit, Godot.Collections.Array<Godot.Collections.Dictionary> Hits)"
                                " Query(Vector3 from, Vector3 to)\n{\n"
                                + csharp_snippet(PHYS, "## Space-state queries") + "return (hit, hits);\n}"),
        }
        tests = """\
            using System.Linq;
            using System.Threading.Tasks;
            using Godot;

            public class RigidTests
            {
                static T Boxed<T>(Node parent, T body, Vector3 at, Vector3 size, uint layer = 1) where T : CollisionObject3D
                {
                    body.Position = at;
                    body.CollisionLayer = layer;
                    body.AddChild(new CollisionShape3D { Shape = new BoxShape3D { Size = size } });
                    parent.AddChild(body);
                    return body;
                }

                [GodotTest]
                public static async Task CratePushesAndTeleportsInsideTheStep(TestContext t)
                {
                    Boxed(t.Scratch, new StaticBody3D(), new Vector3(0, -0.5f, 0), new Vector3(40, 1, 40));
                    var crate = Boxed(t.Scratch, new Crate(), new Vector3(0, 0.5f, 0), Vector3.One);
                    await t.PhysicsFrames(10);
                    crate.Push(Vector3.Right);
                    await t.PhysicsFrames(2);
                    t.Check(crate.LinearVelocity.X > 4f, $"the impulse moves it ({crate.LinearVelocity})");
                    crate.Teleport(new Transform3D(Basis.Identity, new Vector3(-5, 10, 0)));
                    await t.PhysicsFrames(2);
                    t.Check(crate.Position.DistanceTo(new Vector3(-5, 10, 0)) < 0.2f, $"teleported ({crate.Position})");
                    t.Check(crate.LinearVelocity.Length() < 1f, $"and stopped ({crate.LinearVelocity})");
                }

                [GodotTest]
                public static async Task ControlCallsAndSpeedCap(TestContext t)
                {
                    var body = Boxed(t.Scratch, new ControlledBody(), Vector3.Zero, Vector3.One);
                    body.Control(new Vector3(1, 0, 0), new Vector3(0, 0.5f, 0), Vector3.Up);
                    t.Check(body.Freeze && body.GravityScale == 0f && body.LinearVelocity == new Vector3(1, 0, 0), "control calls apply");
                    var fast = Boxed(t.Scratch, new CappedBody { GravityScale = 0f }, new Vector3(0, 20, 0), Vector3.One);
                    fast.LinearVelocity = new Vector3(50, 0, 0);
                    await t.PhysicsFrames(3);
                    t.Check(fast.LinearVelocity.Length() <= fast.MaxSpeed + 0.01f, $"speed capped ({fast.LinearVelocity.Length()})");
                }

                [GodotTest]
                public static async Task RayAndShapeQueries(TestContext t)
                {
                    var prober = Boxed(t.Scratch, new Prober3D(), Vector3.Zero, Vector3.One, 2);
                    var wall = Boxed(t.Scratch, new StaticBody3D(), new Vector3(5, 0, 0), new Vector3(1, 4, 4), 2);
                    var near = Boxed(t.Scratch, new StaticBody3D(), new Vector3(0, 0, 1.5f), Vector3.One, 1);
                    await t.PhysicsFrames(2);
                    var (hit, hits) = prober.Query(new Vector3(-3, 0, 0), new Vector3(10, 0, 0));
                    t.Check(hit.Count > 0 && hit["collider"].As<Node3D>() == wall, "the ray skips the prober and hits the wall");
                    var found = hits.Select(h => h["collider"].As<Node3D>()).ToList();
                    t.Check(found.Contains(near) && found.Contains(prober) && !found.Contains(wall), $"the sphere finds what is within 2 m ({found.Count})");
                }
            }
        """
        for engine, settings in (("GodotPhysics3D", ""), ("Jolt", JOLT)):
            with self.subTest(engine=engine):
                self.run_csharp(files, tests, expect_passed=3, project_settings=settings)


# A TileSet built in code: wall (2, 1) with damage 5 and a collision square, a plain tile (3, 0),
# and terrain 0 in "match sides" mode with all 16 side combinations at (4 + mask % 4, mask / 4)
# (mask bits: 1 right, 2 bottom, 4 left, 8 top), because autotiling needs every combination.
TILESET_CS = """\
    using Godot;

    public static class TestTiles
    {
        public static readonly TileSet.CellNeighbor[] Sides =
        {
            TileSet.CellNeighbor.RightSide, TileSet.CellNeighbor.BottomSide,
            TileSet.CellNeighbor.LeftSide, TileSet.CellNeighbor.TopSide,
        };

        public static TileSet Build()
        {
            var tiles = new TileSet { TileSize = new Vector2I(16, 16) };
            tiles.AddPhysicsLayer();
            tiles.AddCustomDataLayer();
            tiles.SetCustomDataLayerName(0, "damage");
            tiles.SetCustomDataLayerType(0, Variant.Type.Int);
            tiles.AddTerrainSet();
            tiles.SetTerrainSetMode(0, TileSet.TerrainMode.Sides);
            tiles.AddTerrain(0);
            var atlas = new TileSetAtlasSource
            {
                Texture = ImageTexture.CreateFromImage(Image.CreateEmpty(128, 64, false, Image.Format.Rgba8)),
                TextureRegionSize = new Vector2I(16, 16),
            };
            tiles.AddSource(atlas, 0);
            atlas.CreateTile(new Vector2I(2, 1));
            atlas.CreateTile(new Vector2I(3, 0));
            TileData wall = atlas.GetTileData(new Vector2I(2, 1), 0);
            wall.AddCollisionPolygon(0);
            wall.SetCollisionPolygonPoints(0, 0, new[] { new Vector2(-8, -8), new Vector2(8, -8), new Vector2(8, 8), new Vector2(-8, 8) });
            wall.SetCustomData("damage", 5);
            for (int mask = 0; mask < 16; mask++)
            {
                var coords = new Vector2I(4 + mask % 4, mask / 4);
                atlas.CreateTile(coords);
                TileData grass = atlas.GetTileData(coords, 0);
                grass.TerrainSet = 0;
                grass.Terrain = 0;
                for (int bit = 0; bit < 4; bit++)
                    if ((mask & (1 << bit)) != 0)
                        grass.SetTerrainPeeringBit(Sides[bit], 0);
            }
            return tiles;
        }

        /// <summary>Which sides of the cell's tile connect, as "R", "RL", "BLT"...</summary>
        public static string Joins(TileMapLayer layer, Vector2I cell)
        {
            TileData data = layer.GetCellTileData(cell);
            if (data == null || data.Terrain != 0)
                return "none";
            string joins = "";
            for (int bit = 0; bit < 4; bit++)
                if (data.GetTerrainPeeringBit(Sides[bit]) == 0)
                    joins += "RBLT"[bit];
            return joins;
        }
    }
"""


class TilemapCSharpExamples(DotnetExampleCase):
    def test_tileset_tool_then_the_published_tile_test(self):
        files = {
            "tools/MakeTileset.cs": csharp_snippet(TILE, "## 1. Generate a TileSet"),
            "tests/TileTests.cs": csharp_snippet(TILE, "## 4. Headless test"),
            "tiles/README.txt": "The generated TileSet lands here.\n",
        }
        with self.dotnet_project(files) as project:
            (project.path / "art").mkdir()
            (project.path / "art/tiles.png").write_bytes(png(64, 32))
            code, log = project.godot("--import")
            self.assertEqual(code, 0, log)
            code, log = project.godot("--script", "res://tools/MakeTileset.cs")
            self.assertEqual(code, 0, log)
            self.assertIn("saved tileset: Ok", log)
            self.assert_clean(log)
            saved = (project.path / "tiles/world_tileset.tres").read_text(encoding="utf-8")
            self.assertIn('custom_data_layer_0/name = "damage"', saved)
            code, log = project.godot("--script", "res://tests/GodotTestRunner.cs")
            self.assertEqual(code, 0, log)
            self.assertIn("Results: 1 passed, 0 failed", log)
            self.assert_clean(log)

    def test_mouse_cell_runtime_edits_conversions_and_overrides(self):
        files = {
            "TestTiles.cs": textwrap.dedent(TILESET_CS),
            "DamageLayer.cs": csharp_snippet(TILE, "## 2. Mouse position to a cell"),
            "EditableLayer.cs": wrap("EditableLayer", "TileMapLayer",
                                     csharp_snippet(TILE, "## 3. Place, erase and autotile")
                                     + "\npublic void Paint(Godot.Collections.Array<Vector2I> cells, Godot.Collections.Array<Vector2I> pathCells,"
                                       " int terrainSet, int terrain, bool ignoreEmptyTerrains)\n{\n"
                                     + csharp_snippet(TILE, "## Terrains (autotiling)") + "}"),
            "CoordsLayer.cs": wrap("CoordsLayer", "TileMapLayer",
                                   "public (Vector2I, Vector2, Vector2I, Godot.Collections.Array<Vector2I>) Convert(Vector2 localPos)\n{\n"
                                   + csharp_snippet(TILE, "## Coordinate conversions") + "return (cell, centre, right, around);\n}"),
            "TintedLayer.cs": csharp_snippet(TILE, "## Runtime tile-data overrides"),
            "CountingTintedLayer.cs": wrap("CountingTintedLayer", "TintedLayer",
                                           "public System.Collections.Generic.List<Vector2I> Updated = new();\n\n"
                                           "public override void _TileDataRuntimeUpdate(Vector2I coords, TileData tileData)\n{\n"
                                           "    base._TileDataRuntimeUpdate(coords, tileData);\n"
                                           "    Updated.Add(coords);\n}"),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;
            using Godot.Collections;

            public class TileLayerTests
            {
                [GodotTest]
                public static async Task ClickReadsTheCellUnderACamera(TestContext t)
                {
                    var layer = new DamageLayer { TileSet = TestTiles.Build(), Position = new Vector2(100, 50) };
                    t.Scratch.AddChild(layer);
                    var camera = new Camera2D { Position = new Vector2(400, 300), Zoom = new Vector2(2, 2) };
                    t.Scratch.AddChild(camera);
                    camera.MakeCurrent();
                    layer.SetCell(new Vector2I(2, 1), 0, new Vector2I(2, 1));
                    await t.ProcessFrames(3);
                    foreach (var cell in new[] { new Vector2I(2, 1), new Vector2I(5, 5) })
                    {
                        Vector2 screen = layer.GetGlobalTransformWithCanvas() * layer.MapToLocal(cell);
                        t.Tree.Root.PushInput(new InputEventMouseButton { ButtonIndex = MouseButton.Left, Pressed = true, Position = screen });
                    }
                    await t.ProcessFrames(1);
                    t.Check(true, "clicks sent; the log is checked by the Python test");
                }

                [GodotTest]
                public static void PlaceDigAndAutotile(TestContext t)
                {
                    var layer = new EditableLayer { TileSet = TestTiles.Build() };
                    t.Scratch.AddChild(layer);
                    layer.PlaceWall(new Vector2I(4, 4));
                    t.Equal(new Vector2I(2, 1), layer.GetCellAtlasCoords(new Vector2I(4, 4)), "PlaceWall puts the wall tile");
                    layer.Dig(new Vector2I(4, 4));
                    t.Equal(-1, layer.GetCellSourceId(new Vector2I(4, 4)), "Dig empties the cell");
                    var row = new Array<Vector2I> { new(0, 0), new(1, 0), new(2, 0) };
                    layer.FillWithGrass(row);
                    t.Equal("R,RL,L", $"{TestTiles.Joins(layer, new(0, 0))},{TestTiles.Joins(layer, new(1, 0))},{TestTiles.Joins(layer, new(2, 0))}",
                            "connect joins the row's tiles to each other");
                    var block = new Array<Vector2I> { new(0, 3), new(1, 3), new(0, 4), new(1, 4) };
                    var path = new Array<Vector2I> { new(5, 0), new(6, 0), new(6, 1), new(5, 1) };   // a U: the ends touch
                    layer.Paint(block, path, 0, 0, true);
                    t.Equal("RB,LT", $"{TestTiles.Joins(layer, new(0, 3))},{TestTiles.Joins(layer, new(1, 4))}", "connect fills a block");
                    t.Equal("R,BL,LT,R", string.Join(",", System.Linq.Enumerable.Select(path, c => TestTiles.Joins(layer, c))),
                            "path joins only along the stroke");
                }

                [GodotTest]
                public static void ConvertsBetweenPixelsAndCells(TestContext t)
                {
                    var layer = new CoordsLayer { TileSet = TestTiles.Build() };
                    t.Scratch.AddChild(layer);
                    var (cell, centre, right, around) = layer.Convert(new Vector2(40, 20));
                    t.Equal(new Vector2I(2, 1), cell, "pixel to cell");
                    t.Equal(new Vector2(40, 24), centre, "cell to its centre");
                    t.Equal(new Vector2I(3, 1), right, "right neighbour");
                    t.Equal(4, around.Count, "four edge neighbours on a square grid");
                }

                [GodotTest]
                public static async Task RuntimeUpdateOnlyForChosenTiles(TestContext t)
                {
                    var layer = new CountingTintedLayer { TileSet = TestTiles.Build() };
                    t.Scratch.AddChild(layer);
                    layer.SetCell(new Vector2I(0, 0), 0, new Vector2I(3, 0));
                    layer.SetCell(new Vector2I(1, 0), 0, new Vector2I(2, 1));
                    await t.ProcessFrames(2);
                    t.Equal("(0, 0)", string.Join(",", layer.Updated), "only the (3, 0) tile is updated");
                }
            }
        """
        log = self.run_csharp(files, tests, expect_passed=4)
        self.assertIn("Cell (2, 1) deals 5 damage", log)
        self.assertNotIn("Cell (5, 5)", log)


NAV_SCENE = """\
[gd_scene format=3]
[ext_resource type="Script" path="res://NavigatingEnemy.cs" id="enemy"]
[sub_resource type="NavigationPolygon" id="np"]
vertices = PackedVector2Array(0, 0, 400, 0, 400, 400, 0, 400)
polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3)])
outlines = Array[PackedVector2Array]([PackedVector2Array(0, 0, 400, 0, 400, 400, 0, 400)])
[sub_resource type="CircleShape2D" id="body"]
radius = 10.0
[node name="Level" type="Node2D"]
[node name="NavigationRegion2D" type="NavigationRegion2D" parent="."]
navigation_polygon = SubResource("np")
[node name="Enemy" type="CharacterBody2D" parent="."]
position = Vector2(50, 50)
script = ExtResource("enemy")
[node name="Shape" type="CollisionShape2D" parent="Enemy"]
shape = SubResource("body")
[node name="NavigationAgent2D" type="NavigationAgent2D" parent="Enemy"]
[node name="Goal" type="Marker2D" parent="." groups=["nav_target"]]
position = Vector2(350, 350)
"""


class NavigationCSharpExamples(DotnetExampleCase):
    def test_reachability_check_runs_on_a_csharp_scene(self):
        split = NAV_SCENE.replace(
            "vertices = PackedVector2Array(0, 0, 400, 0, 400, 400, 0, 400)\n"
            "polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3)])",
            "vertices = PackedVector2Array(0, 0, 150, 0, 150, 400, 0, 400, 250, 0, 400, 0, 400, 400, 250, 400)\n"
            "polygons = Array[PackedInt32Array]([PackedInt32Array(0, 1, 2, 3), PackedInt32Array(4, 5, 6, 7)])")
        self.assertNotEqual(split, NAV_SCENE)
        files = {
            "NavigatingEnemy.cs": csharp_snippet(NAV, "## 1. An agent-driven CharacterBody2D"),
            "tests/check_navigation.gd": asset("godot-navigation/assets/check_navigation.gd"),
            "level.tscn": NAV_SCENE,
            "split.tscn": split,
            "off_mesh.tscn": NAV_SCENE.replace("position = Vector2(50, 50)", "position = Vector2(-80, 50)"),
        }
        with self.dotnet_project(files) as project:
            code, log = project.godot("--script", "res://tests/check_navigation.gd", "--", "res://level.tscn")
            self.assertEqual(code, 0, log)
            self.assertIn("navigation problems: 0 (regions: 1, agents: 1, targets: 1", log)
            self.assert_clean(log)
            code, log = project.godot("--script", "res://tests/check_navigation.gd", "--", "res://split.tscn")
            self.assertEqual(code, 1, log)
            self.assertIn("Enemy/NavigationAgent2D cannot reach Goal", log)
            code, log = project.godot("--script", "res://tests/check_navigation.gd", "--", "res://off_mesh.tscn")
            self.assertEqual(code, 1, log)
            self.assertIn("starts 80.00 units off the navigation mesh", log)

    def test_agent_walks_around_a_wall_with_and_without_avoidance(self):
        files = {"NavigatingEnemy.cs": csharp_snippet(NAV, "## 1. An agent-driven CharacterBody2D")}
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class AgentTests
            {
                static async Task WalkAroundTheWall(TestContext t, bool avoid)
                {
                    var outline = new NavigationPolygon { AgentRadius = 12f };
                    outline.AddOutline(new[] { new Vector2(0, 0), new Vector2(400, 0), new Vector2(400, 400), new Vector2(0, 400) });
                    var region = new NavigationRegion2D { NavigationPolygon = outline };
                    t.Scratch.AddChild(region);
                    var wall = new StaticBody2D { Position = new Vector2(200, 150) };
                    wall.AddChild(new CollisionShape2D { Shape = new RectangleShape2D { Size = new Vector2(40, 300) } });
                    region.AddChild(wall);
                    region.BakeNavigationPolygon(false);
                    var enemy = new NavigatingEnemy { Speed = 300f, Position = new Vector2(50, 50) };
                    enemy.AddChild(new CollisionShape2D { Shape = new CircleShape2D { Radius = 10f } });
                    var agent = new NavigationAgent2D { Name = "NavigationAgent2D", AvoidanceEnabled = avoid };
                    enemy.AddChild(agent);
                    t.Scratch.AddChild(enemy);
                    enemy.GoTo(new Vector2(350, 50));
                    int frames = 0;
                    while (frames < 400 && !(frames > 10 && agent.IsNavigationFinished()))
                    {
                        await t.PhysicsFrames(1);
                        frames++;
                    }
                    t.Check(agent.IsNavigationFinished() && enemy.GlobalPosition.DistanceTo(new Vector2(350, 50)) < 15f,
                            $"agent (avoidance {avoid}) stopped at {enemy.GlobalPosition}");
                    t.Check(frames <= 300, $"agent (avoidance {avoid}) took {frames} frames; MaxSpeed is not applied");
                }

                [GodotTest]
                public static Task WithoutAvoidance(TestContext t) => WalkAroundTheWall(t, false);

                [GodotTest]
                public static Task WithAvoidance(TestContext t) => WalkAroundTheWall(t, true);
            }
        """
        self.run_csharp(files, tests, expect_passed=2)

    def test_wait_rebake_grid_and_custom_query(self):
        body = "\n".join(csharp_snippet(NAV, heading) for heading in (
            "## 2. Wait for the map", "## 3. Change the walkable area", "## 4. AStarGrid2D", "## 7. Custom path queries"))
        files = {
            "NavHelper.cs": wrap("NavHelper", "Node2D", body, usings="using System.Threading.Tasks;\nusing Godot;\n"),
            "TestTiles.cs": textwrap.dedent(TILESET_CS),
        }
        tests = """\
            using System.Threading.Tasks;
            using Godot;

            public class NavHelperTests
            {
                static NavigationRegion2D Region(Node parent)
                {
                    var outline = new NavigationPolygon();
                    outline.AddOutline(new[] { new Vector2(0, 0), new Vector2(400, 0), new Vector2(400, 400), new Vector2(0, 400) });
                    var region = new NavigationRegion2D { NavigationPolygon = outline };
                    parent.AddChild(region);
                    return region;
                }

                [GodotTest]
                public static async Task WaitsForTheMapThenQueries(TestContext t)
                {
                    var world = new SubViewport();   // its own World2D, so its own, empty navigation map
                    t.Scratch.AddChild(world);
                    var helper = new NavHelper { Position = new Vector2(50, 50) };
                    world.AddChild(helper);
                    t.Check(!await helper.WaitForNavigation(10), "false while no region exists");
                    Region(world).BakeNavigationPolygon(false);
                    t.Check(await helper.WaitForNavigation(), "true once the baked region synced");
                    Vector2[] path = NavigationServer2D.MapGetPath(helper.GetWorld2D().NavigationMap, new Vector2(50, 50), new Vector2(300, 300), true);
                    t.Check(path.Length > 0, "the server path is ready after the wait");
                    Vector2[] custom = helper.PathBetween(new Vector2(50, 50), new Vector2(300, 300));
                    t.Check(custom.Length > 1 && custom[^1].DistanceTo(new Vector2(300, 300)) < 1f, $"the custom query reaches the target ({custom.Length} points)");
                }

                [GodotTest]
                public static async Task RebakeCutsTheObstacleOnce(TestContext t)
                {
                    var helper = new NavHelper { Position = new Vector2(50, 50) };
                    t.Scratch.AddChild(helper);
                    var region = Region(t.Scratch);
                    region.BakeNavigationPolygon(false);
                    await helper.WaitForNavigation();
                    int before = region.NavigationPolygon.GetPolygonCount();
                    var obstacle = new NavigationObstacle2D
                    {
                        Position = new Vector2(200, 200),
                        Vertices = new[] { new Vector2(-50, -50), new Vector2(50, -50), new Vector2(50, 50), new Vector2(-50, 50) },
                        AffectNavigationMesh = true,
                    };
                    region.AddChild(obstacle);
                    Task first = helper.Rebake(region);
                    Task second = helper.Rebake(region);
                    t.Check(second.IsCompleted && !first.IsCompleted, "a second request while baking returns at once");
                    await first;
                    t.Check(!region.IsBaking() && region.NavigationPolygon.GetPolygonCount() > before, "the bake finished with a hole");
                    await t.PhysicsFrames(10);
                    Vector2[] around = helper.PathBetween(new Vector2(120, 200), new Vector2(280, 200));
                    t.Check(around.Length > 2, $"the path bends around the obstacle ({around.Length} points)");
                }

                [GodotTest]
                public static void GridPathAvoidsWallsAndCorners(TestContext t)
                {
                    var helper = new NavHelper();
                    t.Scratch.AddChild(helper);
                    var layer = new TileMapLayer { TileSet = TestTiles.Build() };
                    t.Scratch.AddChild(layer);
                    for (int x = 0; x < 5; x++)
                        for (int y = 0; y < 5; y++)
                            layer.SetCell(new Vector2I(x, y), 0, new Vector2I(3, 0));
                    for (int y = 0; y < 4; y++)
                        layer.SetCell(new Vector2I(2, y), 0, new Vector2I(2, 1));
                    helper.BuildGrid(layer);
                    var cells = helper.CellsBetween(new Vector2I(0, 0), new Vector2I(4, 0));
                    t.Check(cells.Count > 0 && cells[^1] == new Vector2I(4, 0), $"a grid path around the wall ({cells})");
                    for (int i = 1; i < cells.Count; i++)
                    {
                        Vector2I a = cells[i - 1], b = cells[i];
                        t.Check(!helper.Grid.IsPointSolid(b), $"no wall tile at {b}");
                        bool diagonal = a.X != b.X && a.Y != b.Y;
                        t.Check(!diagonal || !(helper.Grid.IsPointSolid(new Vector2I(a.X, b.Y)) || helper.Grid.IsPointSolid(new Vector2I(b.X, a.Y))),
                                $"no corner cut from {a} to {b}");
                    }
                    layer.SetCell(new Vector2I(2, 4), 0, new Vector2I(2, 1));
                    helper.BuildGrid(layer);
                    t.Equal(0, helper.CellsBetween(new Vector2I(0, 0), new Vector2I(4, 0)).Count, "no path through a closed wall");
                }
            }
        """
        self.run_csharp(files, tests, expect_passed=3)


STAGE_SCENE = """\
[gd_scene format=3]
[ext_resource type="Script" path="res://Stage.cs" id="stage"]
[sub_resource type="BoxMesh" id="box"]
[node name="Stage" type="Node3D"]
script = ExtResource("stage")
[node name="Camera" type="Camera3D" parent="."]
transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 1, 5)
[node name="Crate" type="MeshInstance3D" parent="."]
mesh = SubResource("box")
"""


class Essentials3DCSharpExamples(DotnetExampleCase):
    def test_scene_check_runs_on_a_csharp_lit_scene(self):
        files = {
            "Stage.cs": wrap("Stage", "Node3D", csharp_snippet(THREE_D, "## 1. Sun and environment from code")),
            "tests/check_3d_scene.gd": asset("godot-3d-essentials/assets/check_3d_scene.gd"),
            "stage.tscn": STAGE_SCENE,
            "no_camera.tscn": STAGE_SCENE.replace('type="Camera3D"', 'type="Node3D"'),
            "unlit.tscn": STAGE_SCENE.replace('script = ExtResource("stage")\n', ""),
        }
        with self.dotnet_project(files) as project:
            def check(scene, code):
                exit_code, log = project.godot("--script", "res://tests/check_3d_scene.gd", "--", f"res://{scene}.tscn")
                self.assertEqual(exit_code, code, log)
                return log
            log = check("stage", 0)
            self.assertIn("3D scene problems: 0 (current camera: Camera, visible lights: 1, ambient: true)", log)
            self.assert_clean(log)
            self.assertIn("no current Camera3D", check("no_camera", 1))
            # The project uses the Compatibility renderer: without the C# sun and sky nothing lights the crate.
            self.assertIn("nothing lights the meshes", check("unlit", 1))

    def test_material_gridmap_and_transforms(self):
        files = {
            "Stage.cs": wrap("Stage", "Node3D", csharp_snippet(THREE_D, "## 1. Sun and environment from code")
                             + "\n" + csharp_snippet(THREE_D, "## 2. A material from code")),
            "FloorBuilder.cs": wrap("FloorBuilder", "Node3D", csharp_snippet(THREE_D, "## 3. Fill a GridMap from code")
                                    + "\n" + csharp_snippet(THREE_D, "## GridMap & MeshLibrary")),
            "Mover.cs": wrap("Mover", "Node3D", "public void Move(Vector3 targetGlobalPos)\n{\n"
                             + csharp_snippet(THREE_D, "## Transform3D") + "}"),
        }
        tests = """\
            using Godot;

            public class SceneTests
            {
                static FloorBuilder Builder(TestContext t)
                {
                    var library = new MeshLibrary();
                    library.CreateItem(0);
                    library.SetItemMesh(0, new BoxMesh());
                    var builder = new FloorBuilder();
                    builder.AddChild(new GridMap { Name = "GridMap", MeshLibrary = library });
                    t.Scratch.AddChild(builder);
                    return builder;
                }

                [GodotTest]
                public static void SunEnvironmentAndTint(TestContext t)
                {
                    var stage = new Stage();
                    t.Scratch.AddChild(stage);
                    var sun = stage.GetChild<DirectionalLight3D>(0);
                    t.Check(sun.ShadowEnabled && sun.RotationDegrees.IsEqualApprox(new Vector3(-50, -30, 0)), "a shadowed sun tilted down");
                    Environment env = stage.GetChild<WorldEnvironment>(1).Environment;
                    t.Check(env.BackgroundMode == Environment.BGMode.Sky && env.Sky.SkyMaterial is ProceduralSkyMaterial, "a procedural sky");
                    t.Check(env.AmbientLightSource == Environment.AmbientSource.Sky && env.TonemapMode == Environment.ToneMapper.Agx, "sky ambient and AgX");
                    var mesh = new MeshInstance3D { Mesh = new BoxMesh() };
                    stage.AddChild(mesh);
                    stage.Tint(mesh, Colors.Orange);
                    var mat = mesh.MaterialOverride as StandardMaterial3D;
                    t.Check(mat != null && mat.AlbedoColor == Colors.Orange && Mathf.IsEqualApprox(mat.Roughness, 0.6f), "material override");
                }

                [GodotTest]
                public static void BuildsAFloorAndRoundTripsCells(TestContext t)
                {
                    var builder = Builder(t);
                    var grid = builder.GetNode<GridMap>("GridMap");
                    builder.BuildFloor(3, 2, 0);
                    t.Equal(6, grid.GetUsedCells().Count, "3 x 2 cells");
                    t.Equal(0, grid.GetCellItem(new Vector3I(2, 0, 1)), "the far corner holds item 0");
                    t.Equal(GridMap.InvalidCellItem, grid.GetCellItem(new Vector3I(3, 0, 0)), "outside the floor is empty");
                    int turned = grid.GetOrthogonalIndexFromBasis(new Basis(Vector3.Up, Mathf.Pi / 2));
                    builder.GridmapCalls(grid, new Vector3I(7, 1, -2), 0, turned);
                    t.Equal(0, grid.GetUsedCells().Count, "Clear() empties the grid");
                }

                [GodotTest]
                public static void MovesAlongItsOwnForward(TestContext t)
                {
                    var mover = new Mover();
                    t.Scratch.AddChild(mover);
                    mover.Move(new Vector3(1, 0, -10));
                    t.Check(mover.GlobalPosition.IsEqualApprox(new Vector3(1, 0, 0)), $"moved 2 m toward the target ({mover.GlobalPosition})");
                    t.Check(mover.Basis.IsEqualApprox(mover.Basis.Orthonormalized()) && (-mover.Basis.Z).IsEqualApprox(Vector3.Forward), "looks along -Z at the target");
                }
            }
        """
        log = self.run_csharp(files, tests, expect_passed=3)
        self.assertRegex(log, r"(?m)^0\n\[\(0, 0, 0\), .*\(7, 1, -2\)\]\nTrue$")   # item, used cells, round trip

    def test_modular_outfit_rides_the_body_skeleton_and_the_body_keeps_its_head(self):
        files = {"ModularBody.cs": csharp_snippet(THREE_D, "## Modular characters on one skeleton")}
        tests = """\
            using System.Linq;
            using Godot;
            using Godot.Collections;

            public class ModularTests
            {
                // Two triangles on two bones: the first goes with "Head", the second with "spine".
                static Array Arrays(int[] bones, float[] weights)
                {
                    var arrays = new Array();
                    arrays.Resize((int)Mesh.ArrayType.Max);
                    arrays[(int)Mesh.ArrayType.Vertex] = new[] { new Vector3(0, 2, 0), new Vector3(1, 2, 0), new Vector3(0, 3, 0),
                        new Vector3(0, 0, 0), new Vector3(1, 0, 0), new Vector3(0, 1, 0) };
                    arrays[(int)Mesh.ArrayType.Bones] = bones;
                    arrays[(int)Mesh.ArrayType.Weights] = weights;
                    arrays[(int)Mesh.ArrayType.Index] = new[] { 0, 1, 2, 3, 4, 5 };
                    return arrays;
                }

                static (Skeleton3D, Skin) Rig(Node3D owner, params string[] bones)
                {
                    var skeleton = new Skeleton3D { Name = "Skeleton3D" };
                    var skin = new Skin();
                    foreach (string bone in bones)
                    {
                        skeleton.AddBone(bone);
                        skin.AddNamedBind(bone, Transform3D.Identity);
                    }
                    owner.AddChild(skeleton);
                    return (skeleton, skin);
                }

                [GodotTest]
                public static void TheBodyKeepsOnlyItsHead(TestContext t)
                {
                    var body = new Node3D { Name = "Body" };
                    var (skeleton, skin) = Rig(body, "spine", "Head");
                    var mesh = new ArrayMesh();
                    int[] bones = Enumerable.Repeat(1, 12).Concat(Enumerable.Repeat(0, 12)).ToArray();
                    float[] weights = Enumerable.Range(0, 24).Select(i => i % 4 == 0 ? 1f : 0f).ToArray();
                    mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, Arrays(bones, weights));
                    var skinned = new MeshInstance3D { Name = "Skin", Mesh = mesh, Skin = skin };
                    skeleton.AddChild(skinned);
                    skinned.Skeleton = skinned.GetPathTo(skeleton);
                    t.Scratch.AddChild(body);
                    ModularBody.KeepOnly(skinned, "Head", "neck_01");
                    int[] index = skinned.Mesh.SurfaceGetArrays(0)[(int)Mesh.ArrayType.Index].AsInt32Array();
                    t.Equal("0,1,2", string.Join(",", index), "only the head's triangle is drawn");
                    t.Check(skinned.Mesh.GetAabb().Size.Y > 2.9f, "the AABB still covers the cut vertices");
                    ModularBody.KeepOnly(skinned, "Head");
                    t.Equal(3, skinned.Mesh.SurfaceGetArrays(0)[(int)Mesh.ArrayType.Index].AsInt32Array().Length, "a second cut keeps it");
                }

                [GodotTest]
                public static void TheOutfitRidesTheBodySkeleton(TestContext t)
                {
                    var outfit = new Node3D { Name = "Outfit" };
                    var (own, skin) = Rig(outfit, "Head", "spine");   // another bone order
                    own.Owner = outfit;
                    var mesh = new ArrayMesh();
                    mesh.AddBlendShape("Size");
                    Array arrays = Arrays(new int[24], Enumerable.Range(0, 24).Select(i => i % 4 == 0 ? 1f : 0f).ToArray());
                    var size = new Array();
                    size.Resize((int)Mesh.ArrayType.Max);
                    size[(int)Mesh.ArrayType.Vertex] = arrays[(int)Mesh.ArrayType.Vertex];
                    mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays, new Array<Array> { size });
                    var shirt = new MeshInstance3D { Name = "Shirt", Mesh = mesh, Skin = skin };
                    own.AddChild(shirt);
                    shirt.Owner = outfit;
                    var scene = new PackedScene();
                    t.Equal(Error.Ok, scene.Pack(outfit), "packed");
                    outfit.Free();

                    var body = new Node3D { Name = "Body" };
                    var (skeleton, _) = Rig(body, "spine", "Head");
                    t.Scratch.AddChild(body);
                    var worn = ModularBody.Dress(scene, skeleton);
                    t.Equal(1, worn.Count, "one piece");
                    t.Check(worn[0].GetParent() == skeleton && worn[0].GetNode(worn[0].Skeleton) == skeleton, "on the body's skeleton");
                    t.Check(worn[0].Owner == null, "no owner left from the outfit's scene");
                    t.Equal(1f, worn[0].GetBlendShapeValue(0), "the Size shape fits it to the body");
                }
            }
        """
        log = self.run_csharp(files, tests, expect_passed=2)
        self.assertNotIn("inconsistent", log)   # the owner warning of a reparented node
