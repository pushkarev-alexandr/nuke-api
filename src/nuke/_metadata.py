"""Header metadata for local Read sources, evaluated only on request."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from ._filename import REPLACE, _file_frame, _filename_at

if TYPE_CHECKING:
    from ._graph import Node

# Supplying the demuxer explicitly keeps image sequences on the exact file
# resolved by Nuke's frame/view rules (including literal % in a pathname).
_FORMATS = {
    ".mov": ("mov", "mov64"), ".mp4": ("mov", "mov64"), ".m4v": ("mov", "mov64"),
    ".png": ("png_pipe", "png"), ".jpg": ("jpeg_pipe", "jpeg"), ".jpeg": ("jpeg_pipe", "jpeg"),
    ".dpx": ("dpx_pipe", "dpx"), ".exr": ("exr_pipe", "exr"),
}


def _ratio(value: str) -> float | None:
    try:
        ratio = Fraction(value.replace(":", "/"))
    except (ValueError, ZeroDivisionError):
        return None
    return float(ratio) if ratio > 0 else None


@lru_cache(maxsize=128)
def _stream_header(path: Path, demuxer: str, mtime_ns: int, size: int) -> dict:
    # Size and modification time invalidate cached headers when a frame is replaced.
    command = [
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", demuxer,
        "-select_streams", "v:0", "-show_entries",
        "stream=width,height,avg_frame_rate,r_frame_rate,sample_aspect_ratio,codec_tag_string,pix_fmt",
        "-of", "json", "-i", str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=5, check=True)
        return next(iter(json.loads(result.stdout).get("streams", [])), {})
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def read_metadata(node: Node, time: int, view: str) -> dict:
    filename = _filename_at(node, REPLACE, time, view)
    if not filename:
        return {}
    path = Path(filename)
    file_format = _FORMATS.get(path.suffix.lower())
    if file_format is None:
        return {}
    try:
        stat = path.stat()
        if not path.is_file():
            return {}
        demuxer, reader = file_format
        stream = _stream_header(path.absolute(), demuxer, stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError):
        return {}
    if not stream:
        return {}
    data = {
        "input/filename": filename, "input/filesize": stat.st_size, "input/filereader": reader,
        "input/frame": _file_frame(node, time), "input/width": stream["width"], "input/height": stream["height"],
        "input/mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }
    if demuxer == "mov":
        fps = _ratio(stream.get("avg_frame_rate", "")) or _ratio(stream.get("r_frame_rate", ""))
        if fps is not None:
            data["input/frame_rate"] = fps
        for key, value in (("quicktime/codec_id", stream.get("codec_tag_string")),
                           ("stream/pixel_format", stream.get("pix_fmt")),
                           ("input/pixel_aspect", _ratio(stream.get("sample_aspect_ratio", "")))):
            if value is not None:
                data[key] = value
    return data
