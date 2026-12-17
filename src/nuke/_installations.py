"""Discover Nuke builds in the platform's standard installation directory."""
import os
import re
import sys
from pathlib import Path


def _root() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles", r"C:\Program Files"))
    return Path("/Applications" if sys.platform == "darwin" else "/usr/local")


def executable_path(version: str, directory: Path | None) -> Path:
    """Use the standard location for offline profiles without a local executable."""
    branch = version.split("v")[0]
    if sys.platform == "darwin":
        name = f"Nuke{version}"
        directory = directory or _root() / name / (name + ".app") / "Contents" / "MacOS"
        spaced = directory / f"Nuke {branch}"
        return spaced if spaced.is_file() else directory / f"Nuke{branch}"
    directory = directory or _root() / f"Nuke{version}"
    suffix = ".exe" if sys.platform == "win32" else ""
    return directory / (directory.name.partition("v")[0] + suffix)


def installed_builds(branches: set[str]) -> dict[str, Path]:
    """Map compatible versions to their executable directories, newest first."""

    builds = {}
    for directory in _root().glob("Nuke*"):
        match = re.fullmatch(r"Nuke ?(\d+)\.(\d+)v([1-9]\d*)", directory.name)
        if not match:
            continue
        branch = f"{match[1]}.{match[2]}"
        if branch not in branches:
            continue
        version = f"{branch}v{match[3]}"
        if sys.platform == "darwin":
            directory = directory / (directory.name + ".app") / "Contents" / "MacOS"
        binary = executable_path(version, directory)
        if binary.is_file():
            builds[tuple(map(int, match.groups()))] = (version, binary.parent)
    return dict(builds[key] for key in sorted(builds, reverse=True))
