"""Process-wide plug-in search paths and discovery without executing plug-ins."""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from fnmatch import fnmatchcase
from pathlib import Path

from . import _runtime

ALL, NODIR, REGISTERED, NOREADERWRITER = 1, 2, 4, 8
PLUGIN_EXT = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")
_Paths = str | list[str] | tuple[str, ...]


def _initial_paths() -> list[str]:
    branch = f"{_runtime.major}.{_runtime.minor}"
    if sys.platform == "win32":
        common = Path(os.environ.get("CommonProgramFiles", r"C:\Program Files\Common Files")) / "Nuke"
    elif sys.platform == "darwin":
        common = Path("/Library/Application Support/Nuke")
    else:
        common = Path("/usr/local/Nuke")

    paths = [_runtime.user_dir.as_posix()]
    for path in os.environ.get("NUKE_PATH", "").split(os.pathsep):
        if path:
            paths.append(Path(os.path.expanduser(os.path.expandvars(path))).as_posix())
    paths.append((common / branch / "plugins").as_posix())
    paths = list(dict.fromkeys(paths))
    sys.path[:0] = [path for path in paths if path not in sys.path]

    if _runtime.install_dir:
        base = _runtime.install_dir / "plugins"
        paths.extend((base / name).as_posix() for name in ("user", "caravr", "air"))
        if _runtime.gui:
            paths.append((base / "icons").as_posix())
        paths.append(base.as_posix())
        # Foundry ships its own nukescripts package. Keep the offline one first.
        if base.as_posix() not in sys.path:
            sys.path.append(base.as_posix())
    return list(dict.fromkeys(paths))


_paths = _initial_paths()
_found: set[str] = set()


def pluginPath() -> list[str]:
    return _paths.copy()


def register(paths: Iterable[str], *, append: bool, add_to_sys_path: bool = False) -> None:
    previous = set(_paths)
    for path in paths:
        if not path:
            continue
        if append:
            if path not in _paths:
                _paths.append(path)
        else:
            if path in _paths:
                _paths.remove(path)
            _paths.insert(0, path)
    # Nuke updates sys.path only for newly registered directories, in the
    # order they appear in the final plug-in path.
    if add_to_sys_path:
        for path in _paths:
            if path not in previous and path not in sys.path:
                if append:
                    sys.path.append(path)
                else:
                    sys.path.insert(0, path)


def _arguments(args: _Paths) -> Sequence[str]:
    paths = args if isinstance(args, (list, tuple)) else [args]
    if not all(isinstance(path, str) for path in paths):
        raise TypeError("Plug-in paths must be strings")
    return paths


def pluginAddPath(args: _Paths, addToSysPath: bool = True) -> None:
    paths = (path.rstrip("/\\") for path in _arguments(args))
    register(paths, append=False, add_to_sys_path=addToSysPath)


def pluginAppendPath(args: _Paths, addToSysPath: bool = True) -> None:
    register(_arguments(args), append=True, add_to_sys_path=addToSysPath)


def icon_path(name: str) -> str:
    if name and not os.path.isabs(name) and not name.startswith(":"):
        for directory in _paths:
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate):
                return candidate
    return name


def pluginExists(name: str, /) -> bool:
    """Remember successful lookups for plugins() without loading any code."""
    if not isinstance(name, str):
        raise TypeError("Plug-in name must be a string")
    return _find_plugin(name) is not None


def gizmo_path(name: str) -> Path | None:
    # Accept a class name or filename, never a path supplied by a script.
    if not name or any(ch in name for ch in "/\\:\0") or name in _runtime.knobs:
        return None
    return _find_plugin(name if name.endswith(".gizmo") else name + ".gizmo")


def _find_plugin(name: str) -> Path | None:
    directory, leaf = os.path.split(name)
    if not leaf:
        return None
    suffixes = ("",) if "." in leaf else ("." + PLUGIN_EXT, ".py", ".tcl", ".gizmo")
    for root in ([directory] if directory else _paths):
        for suffix in suffixes:
            path = root.rstrip("/") + "/" + leaf + suffix
            if not os.path.isfile(path):
                continue
            # Nuke matches the filename case even on Windows.
            if os.name == "nt":
                try:
                    if leaf + suffix not in os.listdir(root):
                        continue
                except OSError:
                    continue
            _found.add(path)
            return Path(path)
    return None


def _available() -> Iterator[str]:
    for directory in _paths:
        try:
            for name in os.listdir(directory):
                if not name.startswith("."):
                    yield directory + "/" + name
        except OSError:
            continue


def matching_files(switches: int, patterns: tuple[str, ...]) -> Iterator[str]:
    files = _available() if switches & ALL else _found
    for path in files:
        name = path.rsplit("/", 1)[-1]
        if switches & NOREADERWRITER and re.search(r"(Reader|Writer)(Deep)?\.", name):
            continue
        if not patterns or any(fnmatchcase(name, pattern) for pattern in patterns):
            yield path


def plugins(switches: int = 0, /, *pattern: str) -> list[str]:
    """List resolved files, or all directory entries with ALL."""
    matches = matching_files(switches, pattern)
    names = {path.rsplit("/", 1)[-1] for path in matches} if switches & NODIR else set(matches)
    if switches & REGISTERED:
        names.update(name for name in _runtime.knobs if name != "Root")
    return sorted(names)
