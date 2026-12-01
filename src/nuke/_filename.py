"""Nuke filename lookup for root-graph file nodes."""
import operator
import os
import posixpath
import re

from ._graph import Node, frame, root
from ._knobs import EvalString_Knob, File_Knob
from ._tcl import _evaluation_frame

REPLACE = 1


def _read_frame(node: Node, current: int) -> int:
    first, last = node["first"].value(), node["last"].value()
    if first <= current <= last:
        return current
    mode = node["before" if current < first else "after"].value()
    if mode == "black":
        return 0
    if last > first:
        span = last - first
        if mode == "loop":
            return first + (current - first) % (span + 1)
        if mode == "bounce":
            return last - abs((current - first) % (2 * span) - span)
    return first if current < first else last


def _project_path(path: str) -> str:
    # A file-format prefix (e.g. exr:) precedes the path, including any drive.
    prefix = ""
    match = re.match(r"[\w+-]{2,}:", path)
    if match:
        prefix, path = match[0], path[match.end():]
    if path.startswith("~"):
        path = os.path.expanduser(path).replace(os.sep, "/")
    if not path.startswith("/") and not re.match(r"^[A-Za-z]:", path):
        project = root()["project_directory"]
        if project.toScript() == "[python {nuke.script_directory()}]":
            base = posixpath.dirname(root()["name"].value())
        else:
            base = EvalString_Knob.evaluate(project)
        if base:
            if path.startswith("../"):
                base = posixpath.dirname(base.rstrip("/"))
                path = path[3:]
            else:
                path = path.removeprefix("./")
            path = posixpath.join(base, path)
    return prefix + path


def filename(node: Node = root(), replace: int = 0) -> str | None:
    """Return the project-relative or absolute file path, optionally at this frame."""
    replace = operator.index(replace)
    if not isinstance(node, Node):
        raise TypeError("expecting a Nuke node type")
    file = node.knob("file")
    if not isinstance(file, File_Knob):
        return None
    proxy = node.knob("proxy")
    if isinstance(proxy, File_Knob) and proxy.toScript():
        if root().proxy() or (node.Class() == "Read" and not file.toScript()):
            file = proxy
    current = _read_frame(node, frame()) if node.Class() == "Read" else frame()
    token = _evaluation_frame.set(current)
    try:
        path = EvalString_Knob.evaluate(file)
        if not path:
            return None
        path = _project_path(path)
    finally:
        _evaluation_frame.reset(token)
    if replace == REPLACE:
        def substitute(match: re.Match[str]) -> str:
            field = match[0]
            if field.startswith("#"):
                return str(current).zfill(len(field))
            if field in ("%v", "%V", "%%"):
                return {"%v": "m", "%V": "main", "%%": "%"}[field]
            return field % current

        path = re.sub(r"#+|%%|%[vV]|%0?\d*d", substitute, path)
    return path
