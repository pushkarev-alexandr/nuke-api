"""A headless Tcl interpreter with commands bound to the Python DAG."""
from __future__ import annotations

import os
from contextvars import ContextVar
from functools import lru_cache
from typing import TYPE_CHECKING

from . import _graph as graph
from . import _plugins
from ._env import env
from ._knobs import Array_Knob, EvalString_Knob, File_Knob, Knob

if TYPE_CHECKING:
    from tkinter import Tk


def _handle(node: graph.Node | None) -> str:
    return f"node{id(node):x}" if node is not None else "0"


def _node(name: str) -> graph.Node:
    found = graph.toNode(name)
    if found is not None:
        return found
    if name.startswith("node"):
        for node in [graph.root(), graph.toNode("preferences"), *graph.allNodes(group=graph.root(), recurseGroups=True)]:
            if _handle(node) == name:
                return node
    raise ValueError(f'Nothing is named "{name}"')


def _knob(path: str) -> Knob:
    node_name, _, key = path.rpartition(".")
    if node_name:
        found = _node(node_name).knob(key)
        if found is not None:
            return found
    raise ValueError(f'Nothing is named "{path}"')


def _value(path: str, default: str | None = None) -> str:
    try:
        knob = _knob(path)
    except ValueError:
        if default is not None:
            return default
        raise
    if isinstance(knob, Array_Knob) and knob.isAnimated():
        time = _evaluation_frame.get()
        value = knob.valueAt(graph.frame() if time is None else time)
        if isinstance(value, list):
            return " ".join(format(component, ".10g") for component in value)
        return format(value, ".10g")
    if isinstance(knob, File_Knob):
        return knob._evaluate_at(graph.frame())
    return knob.evaluate() if isinstance(knob, EvalString_Knob) else knob.toScript()


def _read_write(path: str, text: str | None = None) -> str:
    knob = _knob(path)
    if text is None:
        return knob.toScript()
    knob.fromScript(text)
    return ""


def _exists(path: str) -> str:
    try:
        _node(path)
    except ValueError:
        try:
            _knob(path)
        except ValueError:
            return "0"
    return "1"


def _input(name: str, index: str, source: str | None = None) -> str:
    node = _node(name)
    if source is None:
        return _handle(node.input(int(index)))
    node.setInput(int(index), None if source == "0" else _node(source))
    return ""


def _nodes(group: str | None = None) -> str:
    parent = graph.thisGroup() if group is None else _node(group)
    if not isinstance(parent, graph.Group):
        raise ValueError(f"{group} is not a group")
    return " ".join(map(_handle, graph.allNodes(group=parent)))


def _selected_nodes() -> str:
    selected = graph.selectedNodes()
    if not selected:
        raise ValueError("No nodes selected")
    return " ".join(map(_handle, selected))


_evaluation_frame: ContextVar[int | None] = ContextVar("evaluation_frame", default=None)


def _frame(value: str | None = None) -> str:
    if value is None:
        current = _evaluation_frame.get()
        return str(graph.frame() if current is None else current)
    graph.frame(int(value))
    return ""


def _getenv(name: str, default: str | None = None) -> str:
    value = os.environ.get(name)
    if value is not None:
        return value
    if default is not None:
        return default
    raise ValueError(f"${name}: undefined environment variable")


def _init_globals(interp: Tk) -> None:
    from tkinter import TclError

    for key in ("gui", "interactive", "WIN32", "MACOS", "numCPUs"):
        value = env[key]
        interp.setvar(key, str(int(value)) if isinstance(value, bool) else str(value))
    interp.setvar("plugin_ext", env["PluginExtension"])

    # Only threads is linked live. The other globals are startup snapshots.
    def link_threads() -> None:
        interp.setvar("::threads", str(env["threads"]))
        interp.tk.call("trace", "add", "variable", "::threads", "read write unset", "_nuke_threads")

    def sync_threads(name: str, index: str, operation: str) -> None:
        if operation == "unset":
            link_threads()
            return
        try:
            count = interp.tk.getint(interp.getvar("::threads"))
            if not -(2**31) <= count < 2**31:
                raise ValueError
        except (ValueError, TclError):
            interp.setvar("::threads", str(env["threads"]))
            interp.tk.call("error", "variable must have integer value")
            return
        if operation == "write":
            env["threads"] = count
        elif count != env["threads"]:
            interp.setvar("::threads", str(env["threads"]))

    interp.tk.createcommand("_nuke_threads", sync_threads)
    link_threads()


@lru_cache(maxsize=1)
def _interpreter() -> Tk:
    try:
        from tkinter import Tcl
    except ImportError as exc:
        raise RuntimeError("Tcl support requires Python with tkinter (Tcl/Tk)") from exc
    interp = Tcl()
    interp.tk.wantobjects(False)
    _init_globals(interp)

    def path_list(paths: list[str]) -> str:
        return "\n".join(interp.tk.call("list", path) for path in paths)

    def plugins(*args: str) -> str:
        flags = 0
        options = {"-a": _plugins.ALL, "-all": _plugins.ALL,
                   "-n": _plugins.NODIR, "-nodir": _plugins.NODIR,
                   "-an": _plugins.ALL | _plugins.NODIR, "-na": _plugins.ALL | _plugins.NODIR}
        while args and args[0].startswith("-"):
            option, args = args[0], args[1:]
            if option == "--":
                break
            if option not in options:
                raise ValueError("usage: plugins ?-all? ?-nodir? ?--? ?pattern...?")
            flags |= options[option]
        files = sorted(_plugins.matching_files(flags, args))
        if flags & _plugins.NODIR:
            return interp.tk.call("list", *(path.rsplit("/", 1)[-1] for path in files))
        return path_list(files)

    commands = {
        "knob": _read_write, "value": _value, "exists": _exists, "input": _input,
        "class": lambda name: _node(name).Class(), "node": lambda name: _handle(_node(name)),
        "full_name": lambda name: _node(name).fullName(), "nodes": _nodes,
        "selected_node": lambda: _handle(graph.selectedNode()),
        "selected_nodes": _selected_nodes, "frame": _frame, "getenv": _getenv,
        "plugin_path": lambda: path_list(_plugins.pluginPath()),
        "plugin_addpath": lambda *paths: _plugins.register(reversed(paths), append=False),
        "plugin_appendpath": lambda *paths: _plugins.register(paths, append=True),
        "plugin_exists": lambda name: str(int(_plugins.pluginExists(name))),
        "plugins": plugins,
    }

    def wrap(command):
        def invoke(*args: str):
            try:
                result = command(*args)
                return "" if result is None else result
            except (ValueError, TypeError, RuntimeError, IndexError, NameError) as exc:
                # A bare Python exception crossing _tkinter loses its message.
                return interp.tk.call("error", str(exc))
        return invoke

    for name, command in commands.items():
        interp.tk.createcommand(name, wrap(command))
    return interp


def split_list(text: str) -> tuple[str, ...]:
    interp = _interpreter()
    from tkinter import TclError
    try:
        return interp.tk.splitlist(text)
    except TclError as exc:
        raise RuntimeError(str(exc)) from None


def tcl(s: str, *args: str) -> str | None:
    interp = _interpreter()
    from tkinter import TclError
    try:
        result = interp.tk.call(s, *args) if args else interp.tk.eval(s)
    except TclError as exc:
        raise RuntimeError(str(exc)) from None
    return result or None
