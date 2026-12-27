---
name: godot-csharp-headless-testing
description: >
  Godot 4 C# tests that run headless and in CI: a bundled SceneTree runner in C# that exits 1
  on a failed check, a thrown exception or a hung await, plus xUnit tests for engine-free
  logic with dotnet test. Use when testing Godot .NET code from the command line, when a C#
  test run hangs or always exits 0, or when dotnet test reports "Test host process crashed"
  on Godot types. Not for GDScript tests (`godot-gdscript-headless-testing`) or C# build and
  export errors (`godot-csharp`).
---

# Godot C# headless testing (4.x .NET)

Run Godot C# tests from a terminal or CI and get an exit code that means something. Targets
**Godot 4.8 .NET** with **.NET 10**; read the `.csproj` (`Godot.NET.Sdk/x.y.z`,
`TargetFramework`) and keep an older project on its own toolchain.

Two layers, because only one of them needs the engine:

| Code under test | Runner | Command |
|---|---|---|
| Nodes, scenes, signals, physics, autoloads | `assets/GodotTestRunner.cs` in the game assembly | `godot --headless --script res://tests/GodotTestRunner.cs` |
| Rules with no node calls, Godot math structs (`Vector2`, `Color`, `Mathf`) | xUnit project | `dotnet test` |

The rule behind most of this skill: **Godot exits with whatever the script passes to
`Quit()`**. An exception thrown before `Quit()` is logged as `ERROR:` and the process keeps
running, so a CI job hangs until its timeout. The bundled runner catches everything and quits.

## Workflow

1. **Check the toolchain.** `godot --version` must contain `.mono.` (a standard editor cannot
   load C# scripts) and `dotnet --list-sdks` must list a 10.x SDK for Godot 4.8. If several
   SDKs are installed, make sure the `dotnet` on `PATH` is the right one.
2. **Split the code.** Move rules that never call into the engine (damage maths, inventory
   counts, save-data validation) into plain classes or static methods. xUnit runs those in
   milliseconds; the engine runner covers everything that needs a node.
3. **Add the engine runner.** Copy `assets/GodotTestRunner.cs` (path relative to this skill)
   to `res://tests/GodotTestRunner.cs`. Unlike GDScript checks it cannot run in place: Godot
   only runs C# that was compiled into the project's own assembly. Write tests as
   `[GodotTest]` methods (Pattern 1).
4. **Build, then run.** Godot never compiles C# at run time; it loads the last build.
   ```bash
   dotnet build
   godot --headless --path . --script res://tests/GodotTestRunner.cs
   ```
   Pass `-- --filter Wallet` to run matching tests and `-- --timeout 5` to change the
   per-test limit (default 10 s). A pass prints `Results: N passed, 0 failed` and exits 0.
   Each failure prints `FAIL Class.Method: reason` and the run exits 1. A run where no test
   matched also exits 1, so a stale build cannot pass by running nothing.
5. **Add unit tests** for the engine-free code in a separate xUnit project (Pattern 2).
6. **Wire CI** in this order: build, `dotnet test`, import, engine tests, log scan
   (Pattern 3). Importing before building fails on C# autoloads.
7. **Prove the runner can fail.** Break one check on purpose, confirm the exit code is 1 and
   a `FAIL` line names it, then restore it. Also confirm `N` in the `Results:` line is the
   number of tests you expect.

## Patterns

### 1. Engine tests with the bundled runner

```csharp
using System;
using System.Threading.Tasks;
using Godot;

// Wallet is a game Node with a CoinsChanged(int) [Signal] and Add(int), which rejects amounts <= 0.
public class WalletTests
{
    [GodotTest]
    public static async Task AddingCoinsEmitsSignal(TestContext t)
    {
        var wallet = new Wallet();
        t.Scratch.AddChild(wallet);                 // Scratch is freed after every test
        int seen = -1;
        wallet.CoinsChanged += coins => seen = coins;
        wallet.Add(5);
        await t.ProcessFrames(1);
        t.Equal(5, wallet.Coins, "coins");
        t.Equal(5, seen, "CoinsChanged value");
    }

    [GodotTest]
    public static void RejectsNegativeAmounts(TestContext t)
    {
        var wallet = new Wallet();
        t.Scratch.AddChild(wallet);
        Exception error = null;
        try { wallet.Add(-1); } catch (ArgumentOutOfRangeException e) { error = e; }
        t.Check(error != null, "Add(-1) throws");
        t.Equal(0, wallet.Coins, "coins unchanged");
    }
}
```

A test is a static or instance method marked `[GodotTest]` that takes a `TestContext` and
returns `void` or `Task`. The context gives `Tree`, `Scratch`, `Check(bool, label)`,
`Equal(expected, actual, label)`, `ProcessFrames(n)`, `PhysicsFrames(n)`, `Seconds(s)` and
`Load<T>(path)`. Autoloads are already in the tree: `t.Tree.Root.GetNode<GameState>("GameState")`.
A test that makes no checks fails, so an early `return` cannot pass silently.

### 2. Engine-free logic with xUnit

```xml
<!-- tests/Unit/Unit.csproj -->
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <IsPackable>false</IsPackable>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Microsoft.NET.Test.Sdk" Version="17.14.1" />
    <PackageReference Include="xunit" Version="2.9.3" />
    <PackageReference Include="xunit.runner.visualstudio" Version="3.1.4" />
    <ProjectReference Include="../../MyGame.csproj" />
  </ItemGroup>
</Project>
```

```csharp
using Godot;
using Xunit;

public class KnockbackTests
{
    [Fact]
    public void PointsAwayFromTheAttacker()
    {
        Vector2 push = Knockback.From(Vector2.Zero, new Vector2(3, 4), 10f);   // plain static method
        Assert.Equal(6f, push.X, 3);
        Assert.Equal(8f, push.Y, 3);
    }
}
```

The game `.csproj` compiles every `.cs` under the project folder, including the test
project's. Exclude it there, and add an empty `tests/Unit/.gdignore` so the editor skips the
xUnit `bin/` and `obj/` folders:

```xml
<ItemGroup>
  <Compile Remove="tests/Unit/**" />
</ItemGroup>
```

### 3. CI order

```bash
set -euo pipefail
dotnet build --disable-build-servers
dotnet test tests/Unit/Unit.csproj --disable-build-servers
godot --headless --path . --import 2>&1 | tee import.log
godot --headless --path . --script res://tests/GodotTestRunner.cs 2>&1 | tee test.log
if grep -E '^[[:space:]]*(SCRIPT ERROR:|ERROR:)' import.log test.log; then exit 1; fi
grep -Eq '^Results: [1-9][0-9]* passed, 0 failed' test.log
```

`pipefail` keeps the runner's exit code through `tee`. The `ERROR:` scan catches exceptions
thrown inside engine callbacks, which never reach the test (see Gotchas). Read
`references/xunit-and-ci.md` for a full GitHub Actions job.

## Gotchas

- **The run hangs until the CI timeout** → a `SceneTree` script threw before calling
  `Quit()`; Godot logged `ERROR: System...` and kept the process alive. Use the bundled
  runner (it quits from `finally`), or wrap your own runner the same way.
- **An edited test still reports the old result** → the project was not rebuilt; Godot ran
  the previous assembly without warning. Run `dotnet build` before every test run.
- **`Cannot instantiate C# script because the associated class could not be found`** for
  the runner → it was added after the last build, or the class name differs from the file
  name (case-sensitive).
- **`Failed to create an autoload, script ... is not compiling`** on a fresh checkout →
  Godot imported or ran before `dotnet build` created the assembly. Build first.
- **Adding the xUnit project breaks the game build with `CS0246: 'Xunit' could not be found`**
  → the Godot `.csproj` picked up the test files. Add `<Compile Remove="tests/Unit/**" />`,
  or keep the test project outside the game folder.
- **`dotnet test` stops with "Test host process crashed"** → an xUnit test touched the
  engine (`new Node()`, `GD.Print`, `GD.Load`, `Engine`). That is a native crash, not an
  exception, so `Assert.Throws` cannot catch it. Move the test to the engine runner and keep
  only node-free code and math structs in xUnit.
- **A test passes but the log shows `ERROR: System.InvalidOperationException`** →
  exceptions in `_Ready`, `_Process` or signal handlers are caught and logged by Godot; they
  never reach the test. Scan the log for `ERROR:` (Pattern 3) and assert on the effect.
- **All tests pass, then the process aborts at exit** (`FATAL: Condition "!rc_owner"`,
  `Leaked unsafe reference to object`) → .NET finalized Godot objects the tests made from C#
  (timers, shapes, input events) while the engine shut down. The bundled runner collects and
  finalizes them before it quits; in a test, `using` a short-lived event or shape releases it at
  once.
- **`FAIL ...: timed out after 10 s`** → the test awaited a signal that never fired. Check
  the emitter and the signal name; raise `--timeout` only for genuinely slow tests. The limit is
  game time (a `SceneTreeTimer`): with `--fixed-fps 60` it is 600 frames however fast they run,
  so a test that plays 12 s of game (a bot soak) fails after 600 frames, which a headless run
  may get through in 2 s. Pass `-- --timeout` above the game time the test plays.
- **`no [GodotTest] methods matched`** → a typo in `--filter`, a test file added since the
  last build, or a build configuration that removes `tests/**`.
- **Test code ships in the release build** → add
  `<Compile Remove="tests/**" Condition="'$(Configuration)' == 'ExportRelease'" />` to the
  game `.csproj`, and exclude `tests/*` in the export preset's resource filters.

## References

- `assets/GodotTestRunner.cs`: the engine runner and its `[GodotTest]`/`TestContext` API.
  Copy it into the project (step 3); edit only if you need another output format.
- Read `references/xunit-and-ci.md` for linking files instead of a project reference, an
  offline NuGet feed, a full GitHub Actions job and keeping tests out of exports.

## Related skills

- `godot-csharp`: C# scripts, the `.csproj`, build and export errors.
- `godot-csharp-state-machines`: a state machine core whose xUnit suite follows this split.
- `godot-gdscript-headless-testing`: the same job for GDScript projects.
- `godot-dev-cycle`: the test-first iteration cycle and the gate that runs this runner with
  the build, import and smoke stages.
- `godot-export`: export presets and command-line exports after the tests pass.
- `godot-2d-movement`, `godot-physics`: behaviours worth covering with engine tests.

## Version notes

Last verified 2026-12-17 on Linux x86_64 with the Godot 4.8-stable .NET editor, .NET SDK
10.0.405 and `Godot.NET.Sdk` 4.8.0. Ran the bundled runner on passing tests, a failed check,
a thrown exception, a hung await, a test with no checks, an unmatched filter and an
exception in `_Ready`; checked the exit codes above. Ran xUnit 2.9.3 with
Microsoft.NET.Test.Sdk 17.14.1, xunit.runner.visualstudio 3.1.4 and GodotSharp 4.8.0 through
both a project reference and linked files, and saw the test host crash on `new Node()` and
`GD.Print`. Checked that an `ExportRelease` build leaves the runner out. On 2026-12-25 a
3D project's 81 engine tests aborted at exit on 2 runs out of 3 without the collection before
`Quit()`, and 4 out of 4 ran clean with it. The CI job in the reference was not run on a hosted
runner.

- `--script` accepts a C# `SceneTree` subclass in the .NET editor; the class must be in the
  last build.
- Sources: [Command line tutorial](https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html),
  [C# basics](https://docs.godotengine.org/en/stable/tutorials/scripting/c_sharp/c_sharp_basics.html),
  [SceneTree @ 4.8-stable](https://github.com/godotengine/godot/blob/4.8-stable/doc/classes/SceneTree.xml),
  [dotnet test](https://learn.microsoft.com/dotnet/core/tools/dotnet-test).
