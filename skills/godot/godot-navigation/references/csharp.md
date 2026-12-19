# godot-navigation in C# (Godot 4.8 .NET)

Every example from `SKILL.md` and `references/baking-and-queries.md` in C#, under the same
headings. Read this when the project has a `.csproj` next to `project.godot`. Targets Godot 4.8
.NET with .NET 10; run `dotnet build` before every headless run, because Godot loads the last
compiled assembly.

Contents: the reachability check · 1. agent-driven CharacterBody2D · 2. wait for the map ·
3. rebake at runtime · 4. AStarGrid2D · 7. custom path queries · C# gotchas

## The reachability check (workflow step 6)

`assets/check_navigation.gd` stays GDScript and reads only engine properties, so it runs
unchanged on scenes whose characters are C#. Build first, then run it as in `SKILL.md`:

```bash
dotnet build
godot --headless --path <project> --script <skill>/assets/check_navigation.gd -- res://level.tscn
```

## 1. An agent-driven CharacterBody2D

```csharp
using Godot;

public partial class NavigatingEnemy : CharacterBody2D
{
    [Export] public float Speed { get; set; } = 120f;

    private NavigationAgent2D _agent;

    public override void _Ready()
    {
        _agent = GetNode<NavigationAgent2D>("NavigationAgent2D");
        _agent.MaxSpeed = Speed;   // avoidance caps the safe velocity at MaxSpeed (100 by default)
        _agent.VelocityComputed += Move;
    }

    public void GoTo(Vector2 point) => _agent.TargetPosition = point;   // repaths now; skip it when the point has not moved

    public override void _PhysicsProcess(double delta)
    {
        Vector2 desired = Vector2.Zero;
        if (!_agent.IsNavigationFinished())
            desired = GlobalPosition.DirectionTo(_agent.GetNextPathPosition()) * Speed;
        if (_agent.AvoidanceEnabled)
            _agent.Velocity = desired;   // the safe velocity arrives in VelocityComputed
        else
            Move(desired);
    }

    private void Move(Vector2 safeVelocity)
    {
        Velocity = safeVelocity;
        MoveAndSlide();
    }
}
```

For 3D, swap in `CharacterBody3D`, `NavigationAgent3D` and `Vector3`.

## 2. Wait for the map before querying the server

A method of a `Node2D` (needs `using System.Threading.Tasks;`):

```csharp
/// <summary>True once the navigation map has polygons to answer queries; false after maxFrames.</summary>
public async Task<bool> WaitForNavigation(int maxFrames = 120)
{
    Rid map = GetWorld2D().NavigationMap;
    for (int i = 0; i < maxFrames; i++)
    {
        if (NavigationServer2D.MapGetIterationId(map) > 0
                && NavigationServer2D.MapGetClosestPointOwner(map, GlobalPosition).IsValid)
            return true;
        await ToSignal(GetTree(), SceneTree.SignalName.PhysicsFrame);
    }
    return false;
}
```

Start it from a method that `_Ready()` defers, then
`if (await WaitForNavigation()) { Vector2[] path = NavigationServer2D.MapGetPath(...); }`.
The iteration check comes first because a query on a never-synced map logs an error.

## 3. Change the walkable area at runtime

```csharp
public async Task Rebake(NavigationRegion2D region)
{
    if (region.IsBaking())
        return;                                  // one bake at a time; queue another request if you need it
    region.BakeNavigationPolygon(true);          // parsing runs here, baking on a worker thread
    await ToSignal(region, NavigationRegion2D.SignalName.BakeFinished);
}
```

The obstacle under the region is a `NavigationObstacle2D` with `Vertices` and
`AffectNavigationMesh = true` (or `CarveNavigationMesh = true` for the exact shape).

## 4. AStarGrid2D on a TileMapLayer

```csharp
public AStarGrid2D Grid { get; } = new();

public void BuildGrid(TileMapLayer layer)
{
    Grid.Region = layer.GetUsedRect();
    Grid.CellSize = layer.TileSet.TileSize;      // Vector2I converts to Vector2
    Grid.DiagonalMode = AStarGrid2D.DiagonalModeEnum.OnlyIfNoObstacles;
    Grid.Update();   // clears solid points when the region or cell size changed: mark them after
    foreach (Vector2I cell in layer.GetUsedCells())
    {
        TileData data = layer.GetCellTileData(cell);
        if (data != null && data.GetCollisionPolygonsCount(0) > 0)
            Grid.SetPointSolid(cell);
    }
}

public Godot.Collections.Array<Vector2I> CellsBetween(Vector2I from, Vector2I to) =>
    Grid.GetIdPath(from, to);   // empty when blocked; pass true to get the closest reachable cell
```

Turn ids into positions with `layer.MapToLocal(cell)`.

## 7. Custom path queries

```csharp
private readonly NavigationPathQueryParameters2D _params = new();
private readonly NavigationPathQueryResult2D _result = new();

public Vector2[] PathBetween(Vector2 from, Vector2 to)
{
    _params.Map = GetWorld2D().NavigationMap;
    _params.StartPosition = from;
    _params.TargetPosition = to;
    _params.NavigationLayers = 1;
    NavigationServer2D.QueryPath(_params, _result);
    return _result.Path;
}
```

One map per agent size in C#: `Rid map = NavigationServer2D.MapCreate();`,
`NavigationServer2D.MapSetActive(map, true);`, `region.SetNavigationMap(map);` and
`agent.SetNavigationMap(map);`.

## C# gotchas

- **`MapGetClosestPointOwner(...).IsValid()` does not compile (CS1955)** → `Rid.IsValid` is a
  property in C#. Drop the parentheses.
- **`_params.NavigationLayers = 1 << (layer - 1);` does not compile (CS0266)** → navigation and
  avoidance layers are `uint`. Shift an unsigned one: `1u << (layer - 1)` for layer *n*.
- **A failure inside the deferred setup only shows up as an `ERROR:` line, and the rest of the
  setup never runs** → an exception thrown after the first `await` of an `async void` method
  cannot reach any caller; Godot logs it and the game carries on. Keep helpers `async Task`,
  as above, and `async void` for the one deferred entry point, with a `try`/`catch` there.
