"""Resolve one installed reference profile for the lifetime of the interpreter."""
import json
import os
import re
import tempfile
import warnings
from importlib.resources import files
from pathlib import Path

from ._installations import installed_builds


def _data(name: str) -> dict:
    return json.loads(files("nuke").joinpath("data", name).read_text(encoding="utf-8"))


_profiles = _data("profiles.json")
_installed = installed_builds({v.split("v")[0] for v in _profiles})
# The shipped releases are ordered from newest to oldest.
if "NUKE_API_VERSION" in os.environ:
    _requested = os.environ["NUKE_API_VERSION"].strip()
else:
    _requested = next(iter(_installed or _profiles))
_full_build = re.fullmatch(r"([0-9]+\.[0-9]+)v[1-9][0-9]*", _requested)
_branch = _full_build[1] if _full_build else _requested
_reference = next((v for v in _profiles if _branch in
                   (v.split("v")[0], v.split(".")[0])), None)
if _reference is None:
    raise ValueError(f"Unsupported NUKE_API_VERSION {_requested!r}. Available: {', '.join(_profiles)}")
version = _requested if _full_build else _reference
install_dir = _installed.get(version)
user_dir = Path(os.environ.get("NUKE_USER_DIR") or Path.home() / ".nuke")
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
edition = os.environ.get("NUKE_API_EDITION", "nuke").strip().lower()
if edition not in {"nuke", "nukex"}:
    raise ValueError("NUKE_API_EDITION must be Nuke or NukeX")

if gui and major >= 16:
    from ._gui import application
    application()

_schema = _profiles[_reference]
vfx_reference_platform: int | None = _schema.get("vfx_reference_platform")
# Dates and internal build numbers must match the exact patch, even for aliases.
_build = _data("builds.json").get(version, {})
version_date: str = _build.get("date", "")
version_phase_number: int = _build.get("phase_number", 0)
live_file_frame: bool = _schema["live_file_frame"]
legacy_array_api: bool = _schema["legacy_array_api"]
knobs = _data("knobs.json")
_common_knobs = knobs.pop("common")
legacy_tile_colors = tuple(int(color, 16) for color in _data("tile-colors.json")["legacy"])
graph_nodes = _data("graph-nodes.json")
formats = _data("formats.json")
for _class, _spec in graph_nodes.items():
    knobs[_class] = {key: knobs["Blur"][key] for key in ("name", "selected", "disable", "label")}
    knobs[_class].update(_spec["knobs"])
    if major >= 17 and "filter17" in _spec:
        knobs[_class]["filter"] = _spec["filter17"]
for _class, _spec in knobs.items():
    if _class != "Root":
        _spec.update(_common_knobs)
for _node_class, _overrides in _schema["overrides"].items():
    knobs[_node_class].update(_overrides)
colors = _data(_schema["colors"])
_writers = _data("write-formats.json")
h264_quality_presets = _writers["h264_quality_presets"]
write_formats = _writers["formats"]
for _format, _overrides in _writers["overrides"].get(str(major), {}).items():
    write_formats[_format].update(_overrides)

if os.name == "nt" and "HOME" not in os.environ:
    os.environ["HOME"] = str(Path.home())

_temp_dir = os.environ.get("NUKE_TEMP_DIR")
if _temp_dir:
    os.environ["NUKE_TEMP_DIR"] = Path(_temp_dir).as_posix()
elif os.name == "nt":
    os.environ["NUKE_TEMP_DIR"] = (Path(tempfile.gettempdir()) / "nuke").as_posix()
else:
    os.environ["NUKE_TEMP_DIR"] = "/var/tmp/nuke"
