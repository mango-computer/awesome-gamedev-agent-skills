# xUnit and CI details for Godot C# tests (Godot 4.8 .NET)

Depth companion to `godot-csharp-headless-testing`.

Contents: Linking files instead of a project reference; NuGet sources without internet;
GitHub Actions job; Keeping tests out of exports; Other test frameworks.

## Linking files instead of a project reference

A `ProjectReference` to the game `.csproj` builds the whole game assembly for the tests,
which is simple and was verified with Godot 4.8. When the rules live in one folder, linking
the files compiles only those and keeps the engine-facing code out of the test build:

```xml
<ItemGroup>
  <PackageReference Include="GodotSharp" Version="4.8.0" />   <!-- only if the rules use Vector2 etc. -->
  <Compile Include="../../src/Rules/**/*.cs" />
</ItemGroup>
```

Match the `GodotSharp` version to the `Godot.NET.Sdk` version in the game `.csproj`. The
package gives the math structs; anything that calls the engine still crashes the test host.

## NuGet sources without internet

The .NET editor ships its own packages in `<editor folder>/GodotSharp/Tools/nupkgs`
(`Godot.NET.Sdk`, `GodotSharp`, `GodotSharpEditor`, `Godot.SourceGenerators`). A
`NuGet.Config` next to the game `.csproj` can point at it for builds on a machine with no
internet access:

```xml
<configuration>
  <packageSources>
    <clear />
    <add key="godot-editor" value="/opt/godot/GodotSharp/Tools/nupkgs" />
  </packageSources>
</configuration>
```

NuGet merges `NuGet.Config` files from parent folders, so a `<clear />` here also hides
nuget.org from `tests/Unit/`. Give the xUnit project its own `NuGet.Config` that adds
nuget.org (or your mirror) back, since xunit is not in the editor feed.

## GitHub Actions job

Not run on a hosted runner; the commands inside it were run locally. Pin the editor version
to the one in `Godot.NET.Sdk/x.y.z`.

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    env:
      GODOT_VERSION: 4.8-stable
      DOTNET_CLI_TELEMETRY_OPTOUT: 1
      DOTNET_NOLOGO: 1
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-dotnet@v4
        with:
          dotnet-version: 10.0.x
      - name: Download the Godot .NET editor
        run: |
          curl -fsSL -o godot.zip "https://github.com/godotengine/godot/releases/download/${GODOT_VERSION}/Godot_v${GODOT_VERSION}_mono_linux_x86_64.zip"
          unzip -q godot.zip -d "$RUNNER_TEMP"
          echo "GODOT=$RUNNER_TEMP/Godot_v${GODOT_VERSION}_mono_linux_x86_64/Godot_v${GODOT_VERSION}_mono_linux.x86_64" >> "$GITHUB_ENV"
      - name: Build and test
        shell: bash
        run: |
          set -euo pipefail
          dotnet build --disable-build-servers
          dotnet test tests/Unit/Unit.csproj --disable-build-servers
          "$GODOT" --headless --path . --import 2>&1 | tee import.log
          "$GODOT" --headless --path . --script res://tests/GodotTestRunner.cs 2>&1 | tee test.log
          if grep -E '^[[:space:]]*(SCRIPT ERROR:|ERROR:)' import.log test.log; then exit 1; fi
          grep -Eq '^Results: [1-9][0-9]* passed, 0 failed' test.log
```

The job timeout matters even with the bundled runner: it bounds a test that blocks the main
thread (an endless loop), which no in-engine timeout can interrupt.

## Keeping tests out of exports

Godot exports C# with the `ExportDebug` or `ExportRelease` build configuration. In the game
`.csproj`:

```xml
<ItemGroup>
  <Compile Remove="tests/Unit/**" />
  <Compile Remove="tests/**" Condition="'$(Configuration)' == 'ExportRelease'" />
</ItemGroup>
```

`dotnet build -c ExportRelease` then produces an assembly without the runner or the tests.
Also add `tests/*` to the preset's exclude filter (`exclude_filter` in `export_presets.cfg`, or
Resources > Filters to exclude files in the Export dialog) so the `.cs` files are not packed.

## Other test frameworks

GdUnit4Net and similar packages run Godot tests through `dotnet test` with their own adapter.
They were not checked for this skill. If a project already uses one, follow its setup and
keep the build-before-run and log-scan rules from the main skill.
