# C# versions of the Godot examples

Every example in `skills/godot/` exists in GDScript and in C#, and both are tested. This page
is the contract for the C# half. The reference implementation is
[`godot-state-machines`](../skills/godot/godot-state-machines/): its
`references/csharp.md`, `assets/*.cs` and `tests/test_csharp_state_machines.py`.

Some skills are C# only and have no GDScript twin: `godot-csharp`,
`godot-csharp-headless-testing`, `godot-csharp-state-machines`, `godot-csharp-bug-patterns` and
`godot-csharp-dialogue`. Their examples follow the same rules and live in their own `SKILL.md`
and references.

## Where the C# goes

- One `references/csharp.md` per skill holds the C# version of every GDScript block in that
  skill's `SKILL.md` and references. The `SKILL.md` stays GDScript-first and links it from its
  References section: "Read `references/csharp.md` when the project uses C# (a `.csproj` next
  to `project.godot`)...".
- **Headings mirror the GDScript ones** (`### 1. Platformer controller` in `SKILL.md` becomes
  `## 1. Platformer controller` in `csharp.md`; a reference section keeps its `##` title), so a
  reader and a test can find the counterpart by heading.
- A file over 100 lines starts with a `Contents:` line. It does not link to other references.
- Copy-ready templates (`assets/*.gd` that a project copies, such as `state_machine.gd`) get a
  C# twin in `assets/` (`StateMachine.cs`). Check and test tools (`check_*.gd`,
  `test_*.gd`) stay GDScript: they run unchanged in a .NET project once it is built. When a
  tool reads script source (bus names, translation keys) or member names, teach it the C#
  spellings too, and test that.
- C#-only traps go in a `## C# gotchas` section at the end of `csharp.md`, in the same
  symptom → cause → fix shape as `## Gotchas`.
- Add one line to the skill's `## Version notes` naming the C# test module.
- `scripts/validate-skills.py` enforces the first point: a skill in `skills/godot/` with GDScript
  examples fails validation without a `references/csharp.md` that holds C# and is linked from
  its `SKILL.md`.

## How the C# is written

- Godot 4.8 .NET, .NET 10 (`Godot.NET.Sdk/4.8.0`, `net10.0`). No third-party packages.
- `public partial class Name : BaseType`, one Godot class per file, file name = class name.
  Classes that only a test or the editor instantiates still follow this rule.
- Members are PascalCase and use the engine's C# API: `_Ready()`, `_PhysicsProcess(double
  delta)`, `MoveAndSlide()`, `GetNode<T>("%Name")`, `Input.IsActionJustPressed("jump")`.
- `[Export]` properties with `{ get; set; }` and a default; `[Export(PropertyHint.Range,
  "0,600,10,suffix:px/s")]` where the GDScript used `@export_range`.
- Signals: `[Signal] public delegate void HealthChangedEventHandler(int current, int maximum);`,
  raised with `EmitSignal(SignalName.HealthChanged, current, maximum)`, connected with
  `+=`. Use `SignalName`/`MethodName`/`PropertyName` constants instead of strings.
- Structs returned by properties are copies: `Velocity = Velocity with { X = 0f };`, never
  `Velocity.X = 0f`.
- `await ToSignal(obj, SignalName.X)` for coroutines; keep the cancellation checks the
  GDScript version has (`IsInstanceValid`, a visit counter).
- Collections that cross into the engine (`[Export]`, signal arguments) are
  `Godot.Collections.Array<T>` and `Dictionary<TKey, TValue>`; internal ones may be
  `System.Collections.Generic`.
- Keep the GDScript comments' meaning, not their wording, and the same tuning numbers, so
  both versions behave identically.

## How it is tested

`tests/csharp_harness.py` builds a throwaway Godot .NET project and runs
`godot-csharp-headless-testing`'s `GodotTestRunner.cs` in it.

```python
from tests.csharp_harness import ROOT, DotnetExampleCase, csharp_snippet, input_actions

CS = "skills/godot/godot-audio/references/csharp.md"

class AudioCSharpExamples(DotnetExampleCase):
    def test_variants(self):
        files = {"SoundVariants.cs": csharp_snippet(CS, "## 5. Variants without repeats")}
        tests = '''
            using Godot;
            public class VariantTests
            {
                [GodotTest]
                public static void BuildsThree(TestContext t) { /* t.Check / t.Equal ... */ }
            }
        '''
        self.run_csharp(files, tests, expect_passed=1)
```

- One module per group of skills: `tests/test_csharp_<group>.py`. Import only from
  `tests.csharp_harness`, never from another test module (unittest would run its tests twice).
- Every published C# block is compiled by some test, and every behaviour the GDScript tests
  check is checked for C# too. `expect_passed` must equal the number of `[GodotTest]` methods.
- `self.dotnet_project(files, project_settings)` yields a built and imported project for
  anything that is not a `[GodotTest]` (running a `check_*.gd` tool, a smoke run).
- `self.run_xunit(files, expect_passed)` runs `dotnet test` on a net10.0 xUnit project with no
  Godot package, for engine-free code; a `using Godot` in `files` fails its build.
- `input_actions("jump", ...)` declares the actions the code reads.
- Prove each new test can fail: break the example on purpose, see the test fail, restore it.

Run locally (the tests skip without `GODOT_MONO_BIN`):

```bash
GODOT_MONO_BIN=/path/to/Godot_v4.8-stable_mono_linux.x86_64 python3 -m unittest discover -s tests -p "test_csharp_*.py" -v
```

`dotnet` (a .NET 10 SDK) must come first on `PATH`. When that SDK is unpacked in a user folder,
Godot also needs `DOTNET_ROOT` pointing at it to load the runtime; the harness sets it from the
`dotnet` on `PATH` when it is unset. CI runs these modules in the `godot-dotnet` job.
