# Headless testing in C# (Godot 4.8 .NET)

The C# version of each pattern in `SKILL.md`, under the same headings. Read this when the
project has a `.csproj` next to `project.godot`. C# tests do not use a hand-written runner:
copy `godot-csharp-headless-testing`'s `assets/GodotTestRunner.cs` to
`res://tests/GodotTestRunner.cs` and write `[GodotTest]` methods. That skill owns C# tests,
xUnit for engine-free code and the full CI job; this page only maps the GDScript patterns.

## 1. Minimal SceneTree test runner with a real exit code

```csharp
// res://tests/BasicTests.cs
using Godot;

public class BasicTests
{
    [GodotTest]
    public static void Add(TestContext t)
    {
        t.Equal(4, 2 + 2, "add");
    }

    [GodotTest]
    public static void Load(TestContext t)
    {
        t.Check(t.Load<Texture2D>("res://icon.svg") != null, "icon loads");
    }
}
```

The runner does what Pattern 1 does by hand, and more: it counts failed checks, turns an
exception into a `FAIL` line (a C# exception before `Quit()` would leave the process
running), fails a test that made no checks, and quits with 1 on any failure. Run it with
`dotnet build`, then `godot --headless --path . --script res://tests/GodotTestRunner.cs`.

## 2. Tests that need a frame, a timer or a signal

```csharp
// res://tests/TimerTests.cs
using System.Threading.Tasks;
using Godot;

public class TimerTests
{
    [GodotTest]
    public static async Task TimerFiresOnce(TestContext t)
    {
        var timer = new Timer { OneShot = true };
        t.Scratch.AddChild(timer);          // tests start once the tree runs; Scratch is freed after
        timer.Start(0.1);
        await t.Tree.ToSignal(timer, Timer.SignalName.Timeout);   // past --timeout the test fails
        t.Check(timer.IsStopped(), "timer_fires_once");
    }
}
```

## 3. CI step (GitHub Actions)

```yaml
- name: Build, import and test in Godot (.NET)
  shell: bash
  timeout-minutes: 10
  run: |
    set -euo pipefail
    dotnet build --disable-build-servers
    godot --headless --path . --import 2>&1 | tee import.log
    godot --headless --path . --script res://tests/GodotTestRunner.cs 2>&1 | tee test.log
    if grep -E '^[[:space:]]*(SCRIPT ERROR:|ERROR:)' import.log test.log; then
      exit 1
    fi
    grep -Eq '^Results: [1-9][0-9]* passed, 0 failed' test.log
```

Build before importing, or C# autoloads fail to load. The job needs a .NET 10 SDK and the
.NET build of the Godot editor; `godot-csharp-headless-testing` has a complete job.

## C# gotchas

- **A test change has no effect** → Godot ran the previous build. Run `dotnet build` before
  every run; Godot never compiles C# on its own.
- **`Cannot instantiate C# script because the associated class could not be found` for the
  runner** → it was copied after the last build, or its file was renamed.
- **A failed `Debug.Assert` does not fail the run** → in a debug build it prints
  `Assertion failed:` (no `ERROR:` prefix, so the log scan misses it) and carries on. Use
  `t.Check` and `t.Equal`.
