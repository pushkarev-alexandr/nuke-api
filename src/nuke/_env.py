"""Nuke's process-wide globals, independent of the OS environment."""
from __future__ import annotations

import operator
import os
import platform
import sys
from typing import Literal, SupportsIndex, cast, overload

from . import _runtime as runtime
from ._installations import executable_path
from ._plugins import PLUGIN_EXT

_Value = bool | int | str | None
_binary = executable_path(runtime.version, runtime.install_dir)
EXE_PATH = _binary.as_posix()
NUM_CPUS = THREADS = os.cpu_count() or 1
INTERACTIVE = True
NUKE_VERSION_PHASE = ""


def _initial_values() -> dict[str, _Value]:
    windows = sys.platform == "win32"
    prefix = "" if windows else "lib"
    build = runtime.version.replace("v", ".")
    library = _binary.with_name(f"{prefix}nuke-{build}.{PLUGIN_EXT}")
    machine = platform.machine()
    values: dict[str, _Value] = {
        "64bit": sys.maxsize > 2**32,
        "ARCHITECTURE": "x86_64" if machine.lower() == "amd64" else machine,
        "ExecutablePath": EXE_PATH,
        "ExternalPython": False,
        "LINUX": sys.platform.startswith("linux"),
        "MACOS": sys.platform == "darwin",
        "NukeLibraryPath": library.as_posix(),
        "NukeVersionDate": runtime.version_date,
        "NukeVersionMajor": runtime.major,
        "NukeVersionMinor": runtime.minor,
        "NukeVersionPhase": NUKE_VERSION_PHASE or None,
        "NukeVersionPhaseNumber": runtime.version_phase_number,
        "NukeVersionRelease": runtime.release,
        "NukeVersionString": runtime.version,
        "PluginExtension": PLUGIN_EXT,
        "PluginsVerbose": False,
        "WIN32": windows,
        "assist": False,
        "gui": runtime.gui,
        "hiero": False,
        "hieroNuke": False,
        "hieroStudio": False,
        "indie": False,
        "interactive": INTERACTIVE,
        "nc": False,
        "nukex": runtime.edition == "nukex",
        "numCPUs": NUM_CPUS,
        "ple": False,
        "studio": False,
        "threads": THREADS,
    }
    if runtime.vfx_reference_platform is not None:
        values["VFXReferencePlatform"] = runtime.vfx_reference_platform
    return dict(sorted(values.items()))


_values = _initial_values()


def _key(key: object) -> str:
    name = str(key).partition("\0")[0]
    if name not in _values:
        raise KeyError(f"key not found: {name}")
    return name


def _arguments(method: str, args: tuple, kwargs: dict) -> None:
    """Match the native methods' positional-only argument parsing."""
    name = f"GlobalsEnvironment.{method}()"
    if kwargs:
        if runtime.major == 15 and method in ("get", "has_key"):
            name = f"{method}()"
        raise TypeError(f"{name} takes no keyword arguments")
    if method == "get":
        if not args:
            raise TypeError(f"{name} takes at least 1 argument (0 given)")
        if len(args) > 2:
            raise TypeError(f"{name} takes at most 2 arguments ({len(args)} given)")
    elif method == "has_key":
        if len(args) != 1:
            raise TypeError(f"{name} takes exactly 1 argument ({len(args)} given)")
    elif args:
        raise TypeError(f"{name} takes no arguments ({len(args)} given)")
    for i, value in enumerate(args, 1):
        if not isinstance(value, str):
            actual = "None" if value is None else type(value).__name__
            raise TypeError(f"{name} argument {i} must be str, not {actual}")
        if "\0" in value:
            raise ValueError("embedded null character")


class GlobalsEnvironment:
    """Dictionary-style object holding global Nuke state."""

    __module__ = "builtins"
    __slots__ = ()
    __iter__ = None

    def __new__(cls, *args, **kwargs):
        raise RuntimeError("already initialised.")

    def __init_subclass__(cls, **kwargs):
        raise TypeError("type 'GlobalsEnvironment' is not an acceptable base type")

    def __repr__(self) -> str:
        return repr(_values)

    def __len__(self) -> int:
        return len(_values)

    @overload
    def __getitem__(self, key: Literal["64bit", "ExternalPython", "LINUX", "MACOS", "PluginsVerbose",
                                     "WIN32", "assist", "gui", "hiero", "hieroNuke", "hieroStudio",
                                     "indie", "interactive", "nc", "nukex", "ple", "studio"]) -> bool: ...
    @overload
    def __getitem__(self, key: Literal["NukeVersionMajor", "NukeVersionMinor", "NukeVersionRelease",
                                     "NukeVersionPhaseNumber", "VFXReferencePlatform", "numCPUs",
                                     "threads"]) -> int: ...
    @overload
    def __getitem__(self, key: Literal["ARCHITECTURE", "ExecutablePath", "NukeLibraryPath",
                                     "NukeVersionDate", "NukeVersionString", "PluginExtension"]) -> str: ...
    @overload
    def __getitem__(self, key: Literal["NukeVersionPhase"]) -> str | None: ...
    @overload
    def __getitem__(self, key: object) -> _Value: ...
    def __getitem__(self, key: object) -> _Value:
        return _values[_key(key)]

    def __setitem__(self, key: object, value: object) -> None:
        name = _key(key)
        if name == "PluginsVerbose":
            _values[name] = bool(value)
        elif name == "threads":
            # Foundry stores PyLong_AsLong's error result even on failed writes.
            try:
                count = operator.index(cast(SupportsIndex, value))
                limit = 2**31 if sys.platform == "win32" else sys.maxsize + 1
                if not -limit <= count < limit:
                    raise OverflowError("Python int too large to convert to C long")
            except (TypeError, OverflowError):
                _values[name] = -1
                raise
            _values[name] = count
        elif isinstance(_values[name], (str, type(None))) and value is not None and not isinstance(value, str):
            raise TypeError(f"expected a string object, {type(value).__name__} found")
        else:
            raise ValueError("read only variable")

    def __delitem__(self, key: object) -> None:
        _key(key)
        raise ValueError("read only variable")

    # Foundry exposes a method named __contains__ without a sequence slot.
    # Direct calls work, but the Python 'in' operator raises TypeError.
    def __getattribute__(self, name: str):
        if name == "__contains__":
            return self.has_key
        return object.__getattribute__(self, name)

    def __contains__(self, key: object) -> bool:
        raise TypeError("argument of type 'GlobalsEnvironment' is not iterable")

    def has_key(self, *args: str, **kwargs) -> bool:
        _arguments("has_key", args, kwargs)
        return args[0] in _values

    def get(self, *args: str, **kwargs) -> _Value:
        _arguments("get", args, kwargs)
        return _values.get(args[0], args[1] if len(args) == 2 else None)

    def keys(self, *args, **kwargs) -> list[str]:
        _arguments("keys", args, kwargs)
        return list(_values)

    def values(self, *args, **kwargs) -> list[_Value]:
        _arguments("values", args, kwargs)
        return list(_values.values())

    def items(self, *args, **kwargs) -> list[tuple[str, _Value]]:
        _arguments("items", args, kwargs)
        return list(_values.items())


env = object.__new__(GlobalsEnvironment)
