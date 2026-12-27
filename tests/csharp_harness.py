"""Shared harness for the C# versions of the Godot examples (Godot 4.8 .NET, .NET 10).

A test builds a throwaway Godot .NET project from published C# files plus `[GodotTest]`
classes, runs godot-csharp-headless-testing's GodotTestRunner.cs headless and checks the
`Results:` line. Set GODOT_MONO_BIN to the Godot 4.8 .NET editor and put a .NET 10 SDK on
PATH (or DOTNET_ROOT); without them every DotnetExampleCase test is skipped.

Usage from a tests/test_csharp_<group>.py module:

    from tests.csharp_harness import DotnetExampleCase, csharp_snippet

    class AudioExamples(DotnetExampleCase):
        def test_variants(self):
            self.run_csharp({"Variants.cs": csharp_snippet(SKILL_CS, "### 5.")},
                            tests="...C# [GodotTest] class...", expect_passed=1)

Import only these names: importing another test module would make unittest run its tests
twice.
"""
import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from xml.sax.saxutils import quoteattr
import tests.godot_env  # noqa: F401  (sets DOTNET_ROOT for the .NET editor)

ROOT = Path(__file__).resolve().parents[1]
EDITOR = os.environ.get("GODOT_MONO_BIN")
RUNNER = ROOT / "skills/godot/godot-csharp-headless-testing/assets/GodotTestRunner.cs"
# Packages come from the editor's own feed, so one cache can serve every test run.
NUGET_CACHE = Path(tempfile.gettempdir()) / "godot-examples-nuget"
ERROR_LINE = re.compile(r"(?im)^\s*(?:SCRIPT ERROR:|ERROR:|Unhandled exception)")


def csharp_snippet(path, heading, index=0, language="csharp"):
    """The index-th ```csharp block after `heading` in a repo file (0 = the first one)."""
    section = (ROOT / path).read_text(encoding="utf-8").split(heading, 1)
    if len(section) < 2:
        raise AssertionError(f"Missing heading {heading!r} in {path}")
    blocks = re.findall(r"```" + language + r"\n(.*?)```", section[1], re.S)
    if len(blocks) <= index:
        raise AssertionError(f"Missing {language} example {index} after {heading!r} in {path}")
    return blocks[index]


def input_actions(*names):
    """A project.godot [input] section declaring empty actions, for code that reads them."""
    return "[input]\n" + "".join(f'{name}={{"deadzone": 0.2, "events": []}}\n' for name in names)


@unittest.skipUnless(EDITOR, "Set GODOT_MONO_BIN to the Godot 4.8 .NET editor")
class DotnetExampleCase(unittest.TestCase):
    """Base class: build a Godot .NET project and run its [GodotTest] methods."""

    maxDiff = None

    @contextlib.contextmanager
    def dotnet_project(self, files, project_settings="", timeout=180):
        """Write a Godot .NET project with `files`, build it, import it, and yield it.

        A value in `files` is text, or bytes for a binary file such as a PNG.

        The yielded object's `godot(*args)` runs the editor headless in the project and
        returns `(exit_code, log)`; `path` is the project folder.
        """
        editor = Path(EDITOR).resolve()
        feed = editor.parent / "GodotSharp/Tools/nupkgs"
        self.assertTrue((feed / "Godot.NET.Sdk.4.8.0.nupkg").is_file(), f"no Godot 4.8 NuGet feed in {feed}")
        project_files = {
            "Examples.csproj": textwrap.dedent("""\
                <Project Sdk="Godot.NET.Sdk/4.8.0">
                  <PropertyGroup>
                    <TargetFramework>net10.0</TargetFramework>
                    <EnableDynamicLoading>true</EnableDynamicLoading>
                  </PropertyGroup>
                </Project>
            """),
            "NuGet.Config": (f'<configuration><packageSources><clear/><add key="editor" value={quoteattr(str(feed))}/>'
                             "</packageSources></configuration>\n"),
            "project.godot": ('config_version=5\n[application]\nconfig/name="Examples"\n'
                              '[dotnet]\nproject/assembly_name="Examples"\n'
                              '[rendering]\nrenderer/rendering_method="gl_compatibility"\n' + project_settings),
        }
        project_files.update(files)
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1",
                   NUGET_PACKAGES=str(NUGET_CACHE))
        if not env.get("DOTNET_ROOT") and shutil.which("dotnet"):
            # Godot finds its .NET runtime through DOTNET_ROOT, not PATH: use the SDK that builds.
            env["DOTNET_ROOT"] = str(Path(shutil.which("dotnet")).resolve().parent)
        with tempfile.TemporaryDirectory() as directory:
            for name, content in project_files.items():
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(content, bytes):
                    path.write_bytes(content)
                else:
                    path.write_text(content, encoding="utf-8")
            (Path(directory) / "tests").mkdir(exist_ok=True)   # also when no file goes under tests/
            shutil.copyfile(RUNNER, Path(directory) / "tests/GodotTestRunner.cs")

            def run(command, step):
                try:
                    done = subprocess.run(command, cwd=directory, capture_output=True, env=env,
                                          encoding="utf-8", errors="replace", timeout=timeout)
                except subprocess.TimeoutExpired as error:
                    self.fail(f"{step} timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
                return done.returncode, done.stdout + done.stderr

            code, log = run(["dotnet", "build", "Examples.csproj", "--disable-build-servers", "-v", "q",
                             "-nologo"], "dotnet build")
            self.assertEqual(code, 0, "dotnet build failed:\n" + log)
            # Import after building: scenes and resources may reference C# scripts.
            run([str(editor), "--headless", "--path", directory, "--import"], "import")

            class Project:
                path = Path(directory)

                @staticmethod
                def godot(*args):
                    return run([str(editor), "--headless", "--path", directory, *args], "godot " + " ".join(args))

            yield Project

    def assert_clean(self, log, allowed_errors=None):
        """Fail on engine error lines that `allowed_errors` (a regex) does not match."""
        for line in log.splitlines():
            if ERROR_LINE.match(line) and not (allowed_errors and re.search(allowed_errors, line)):
                self.fail(f"unexpected engine error line {line!r}:\n{log}")

    def run_xunit(self, files, expect_passed, timeout=300):
        """Run `dotnet test` on an xUnit project (net10.0) made of `files`, with no Godot package.

        For engine-free code: the project references no GodotSharp, so a `using Godot` in `files`
        fails the build. Packages come from nuget.org or the local NuGet cache. Fails unless every
        test passed and the run counted `expect_passed` tests. Returns the log.
        """
        project_files = {
            "Unit.csproj": textwrap.dedent("""\
                <Project Sdk="Microsoft.NET.Sdk">
                  <PropertyGroup>
                    <TargetFramework>net10.0</TargetFramework>
                    <IsPackable>false</IsPackable>
                    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
                  </PropertyGroup>
                  <ItemGroup>
                    <PackageReference Include="Microsoft.NET.Test.Sdk" Version="17.14.1" />
                    <PackageReference Include="xunit" Version="2.9.3" />
                    <PackageReference Include="xunit.runner.visualstudio" Version="3.1.4" />
                  </ItemGroup>
                </Project>
            """),
            "NuGet.Config": ('<configuration><packageSources><clear/>'
                             '<add key="nuget.org" value="https://api.nuget.org/v3/index.json"/>'
                             '</packageSources></configuration>\n'),
        }
        project_files.update(files)
        env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
        with tempfile.TemporaryDirectory() as directory:
            for name, content in project_files.items():
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            try:
                done = subprocess.run(["dotnet", "test", "Unit.csproj", "--disable-build-servers", "-nologo"],
                                      cwd=directory, capture_output=True, env=env, encoding="utf-8",
                                      errors="replace", timeout=timeout)
            except subprocess.TimeoutExpired as error:
                self.fail(f"dotnet test timed out after {timeout}s: {error.stdout!r} {error.stderr!r}")
        log = done.stdout + done.stderr
        self.assertEqual(done.returncode, 0, "dotnet test failed:\n" + log)
        counts = re.search(r"Failed:\s+(\d+), Passed:\s+(\d+), Skipped:\s+(\d+), Total:\s+(\d+)", log)
        self.assertIsNotNone(counts, log)
        self.assertEqual((0, expect_passed, 0), (int(counts[1]), int(counts[2]), int(counts[3])), log)
        return log

    def run_csharp(self, files, tests=None, expect_passed=None, filter_=None, project_settings="",
                   allowed_errors=None, timeout=180, godot_args=()):
        """Build `files` (+ `tests`, saved as tests/ExampleTests.cs) and run GodotTestRunner.cs.

        `godot_args` go to the editor before the script (such as `("--fixed-fps", "60")`).
        Returns the runner log. Fails on a non-zero exit, on unexpected `ERROR:` lines, and when
        `expect_passed` is given and the `Results:` line reports another count.
        """
        files = dict(files)
        if tests is not None:
            files["tests/ExampleTests.cs"] = textwrap.dedent(tests)
        with self.dotnet_project(files, project_settings, timeout) as project:
            args = [*godot_args, "--script", "res://tests/GodotTestRunner.cs", "--"]
            if filter_:
                args += ["--filter", filter_]
            code, log = project.godot(*args)
        self.assertEqual(code, 0, log)
        self.assert_clean(log, allowed_errors)
        if expect_passed is not None:
            self.assertIn(f"Results: {expect_passed} passed, 0 failed", log, log)
        return log
