"""Discover Nuke builds in the platform's standard installation directory."""
import os
import re
import sys
from pathlib import Path


def installed_builds(branches: set[str]) -> dict[str, Path]:
    """Map compatible versions to their executable directories, newest first."""
    if sys.platform == "win32":
        root = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", r"C:\Program Files"))
    elif sys.platform == "darwin":
        root = Path("/Applications")
    else:
        root = Path("/usr/local")

    builds = {}
    for directory in root.glob("Nuke*"):
        match = re.fullmatch(r"Nuke ?(\d+)\.(\d+)v([1-9]\d*)", directory.name)
        if not match:
            continue
        branch = f"{match[1]}.{match[2]}"
        if branch not in branches:
            continue
        version = f"{branch}v{match[3]}"
        executable = directory.name.removesuffix(f"v{match[3]}")
        if sys.platform == "win32":
            binary = directory / (executable + ".exe")
        elif sys.platform == "darwin":
            binaries = directory / (directory.name + ".app") / "Contents" / "MacOS"
            binary = binaries / executable
            if not binary.is_file():
                binary = binaries / f"Nuke{branch}"
        else:
            binary = directory / executable
        if binary.is_file():
            builds[tuple(map(int, match.groups()))] = (version, binary.parent)
    return dict(builds[key] for key in sorted(builds, reverse=True))
