"""Shared environment fix for tests that start a Godot editor.

The Godot .NET (mono) editor loads its .NET runtime through DOTNET_ROOT or the system install,
never through PATH, and it needs that runtime even to run GDScript. When DOTNET_ROOT is unset,
point it at the SDK of the `dotnet` on PATH (the one that builds the C# examples), so a .NET 10
SDK unpacked in a user folder works the same as in CI. Imported for its side effect.
"""
import os
import shutil
from pathlib import Path


def ensure_dotnet_root():
    if not os.environ.get("DOTNET_ROOT") and shutil.which("dotnet"):
        os.environ["DOTNET_ROOT"] = str(Path(shutil.which("dotnet")).resolve().parent)


ensure_dotnet_root()
