"""Resolve one installed reference profile for the lifetime of the interpreter."""
import json
import os
import re
import warnings
from importlib.resources import files

from ._installations import newest_installed


def _data(name: str) -> dict:
    return json.loads(files("nuke").joinpath("data", name).read_text(encoding="utf-8"))


_profiles = _data("profiles.json")
# The shipped releases are ordered from newest to oldest.
if "NUKE_API_VERSION" in os.environ:
    _requested = os.environ["NUKE_API_VERSION"].strip()
else:
    _branches = {v.split("v")[0] for v in _profiles}
    _requested = newest_installed(_branches) or next(iter(_profiles))
_full_build = re.fullmatch(r"([0-9]+\.[0-9]+)v[1-9][0-9]*", _requested)
_branch = _full_build[1] if _full_build else _requested
_reference = next((v for v in _profiles if _branch in
                   (v.split("v")[0], v.split(".")[0])), None)
if _reference is None:
    raise ValueError(f"Unsupported NUKE_API_VERSION {_requested!r}. Available: {', '.join(_profiles)}")
version = _requested if _full_build else _reference
if version in _profiles:
    _reference = version
else:
    warnings.warn(f"Requested Nuke {version}; using the profile tested on Nuke {_reference}.",
                  RuntimeWarning, stacklevel=2)
major, minor, release = map(int, re.split(r"[.v]", version))

_mode = os.environ.get("NUKE_API_MODE", "terminal").strip().lower()
if _mode not in {"gui", "terminal"}:
    raise ValueError("NUKE_API_MODE must be GUI or terminal")
gui = _mode == "gui"

if gui and major >= 16:
    from ._gui import application
    application()

_schema = _profiles[_reference]
live_file_frame: bool = _schema["live_file_frame"]
knobs = _data("knobs.json")
for _node_class, _overrides in _schema["overrides"].items():
    knobs[_node_class].update(_overrides)
colors = _data(_schema["colors"])
