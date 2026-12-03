"""Nuke filename lookup for root-graph file nodes."""
import ast
import math
import operator
import os
import posixpath
import re

from . import callbacks
from ._graph import Node, frame, root
from ._knobs import EvalString_Knob, File_Knob
from ._tcl import _evaluation_frame

REPLACE = 1


_ARITHMETIC = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: math.pow,
}


def _frame_expression(expression: str, variables: dict[str, int]) -> float:
    def number(term: ast.AST) -> float:
        if isinstance(term, ast.Constant) and type(term.value) in (float, int):
            return float(term.value)
        if isinstance(term, ast.Name) and term.id in variables:
            return variables[term.id]
        if isinstance(term, ast.UnaryOp) and isinstance(term.op, (ast.UAdd, ast.USub)):
            value = number(term.operand)
            return -value if isinstance(term.op, ast.USub) else value
        if isinstance(term, ast.BinOp) and type(term.op) in _ARITHMETIC:
            return _ARITHMETIC[type(term.op)](number(term.left), number(term.right))
        raise NotImplementedError(f"Unsupported frame expression: {expression!r}")

    return number(ast.parse(expression, mode="eval").body)


def _frame_offset(text: str, mode: str, first: int, is_write: bool) -> int:
    match = re.match(r"\s*([+-]?[0-9]+)", text)
    amount = int(match[1]) if match else 0
    if mode == "start at":
        return amount - 1 if is_write else first - amount
    return amount


def _file_frame(node: Node, current: int) -> int:
    first, last = node["first"].value(), node["last"].value()
    text = node["frame"].value()
    if text:
        mode = node["frame_mode"].value()
        if mode == "expression":
            value = _frame_expression(text.strip(), {"frame": current, "first": first, "last": last})
            current = int(value) if node.Class() == "Write" else math.floor(value)
        else:
            current += _frame_offset(text, mode, first, node.Class() == "Write")
    if node.Class() == "Write":
        return current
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
    return _filename_at(node, replace, frame(), "main")


def _use_read_proxy() -> bool:
    project = root()
    setting = project["proxySetting"].value()
    if setting in ("always", "never"):
        return setting == "always"
    if project["proxy_type"].value() == "format":
        return True
    full_width = project.format().width()
    proxy_width = project["proxy_format"].value().width()
    ratio = proxy_width / max(1, full_width)
    scale = project["proxy_scale"].value(1)
    if setting == "if nearest":
        threshold = math.sqrt(ratio)
        return scale >= threshold if ratio > 1 else scale <= threshold
    return scale > 1 if ratio > 1 else scale <= ratio


def _filename_at(node: Node, replace: int, current: int, view: str) -> str | None:
    file = node.knob("file")
    if not isinstance(file, File_Knob):
        return None
    proxy = node.knob("proxy")
    if isinstance(proxy, File_Knob) and proxy.toScript():
        if node.Class() == "Read":
            use_proxy = not file.toScript() or (root().proxy() and _use_read_proxy())
        else:
            use_proxy = root().proxy()
        if use_proxy:
            file = proxy
    if node.Class() in ("Read", "Write"):
        current = _file_frame(node, current)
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
                return {"%v": view[:1], "%V": view, "%%": "%"}[field]
            return field % current

        path = re.sub(r"#+|%%|%[vV]|%0?\d*d", substitute, path)
    return callbacks.filenameFilter(path)
