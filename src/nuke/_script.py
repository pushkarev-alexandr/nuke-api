"""Read declarative Nuke script records without executing the input as Tcl."""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from . import _graph as graph
from . import _runtime, callbacks
from ._graph import Group, Node
from ._knobs import Enumeration_Knob, PythonKnob
from ._nk import _records, _user_knob
from ._tcl import split_list


def _configure(node: Node, words: tuple[str, ...], *, gizmo: bool = False) -> tuple[int, bool]:
    count = 0 if node.Class() in ("Read", "Constant", "Input", "Root") else 1
    has_mask = False
    for i in range(0, len(words), 2):
        key = words[i]
        if i + 1 == len(words):
            raise RuntimeError(f"{node.name()}.{key}: missing value")
        value = words[i + 1]
        if key == "inputs":
            if not re.fullmatch(r"\d+(?:\+\d+)?", value):
                raise RuntimeError(f"Invalid input count: {value}")
            count = sum(map(int, value.split("+")))
            has_mask = "+" in value
            if count > 10000:
                raise RuntimeError("Too many inputs")
        elif gizmo and key == "selected":
            # Selection belongs to the creation API, not the saved template.
            continue
        elif key == "name":
            node.setName(value)
        elif key == "addUserKnob":
            custom = _user_knob(value, gizmo=gizmo)
            if custom is not None and node.knob(custom.name()) is None:
                node.addKnob(custom)
        else:
            knob = node.knob(key)
            # Never install executable callbacks from a file, even for later
            # events such as knobChanged, onDestroy or a render.
            if knob is None or isinstance(knob, PythonKnob):
                continue
            try:
                if isinstance(knob, Enumeration_Knob) and value.isdecimal():
                    knob.setValue(int(value))
                else:
                    knob.fromScript(value)
            except (ValueError, TypeError, OverflowError) as exc:
                raise RuntimeError(f"{node.name()}.{key}: {exc}") from exc
    return count, has_mask


def _stack_value(text: str, stack: list[Node | None], variables: dict[str, Node | None]) -> Node | None:
    if text == "0":
        return None
    match = re.fullmatch(r"\[stack\s+(\d+)\]", text)
    if match:
        index = int(match[1])
        return stack[-1 - index] if index < len(stack) else None
    if text.startswith("$"):
        key = text[1:]
        if key not in variables:
            raise RuntimeError(f'can\'t read "{key}": no such variable')
        return variables[key]
    raise RuntimeError(f"Unsupported stack reference: {text}")


def _read(records: Iterator[list[str]], stack: list[Node | None], variables: dict[str, Node | None],
          *, paste: bool = False, nested: bool = False) -> None:
    for command, *args in records:
        if command in ("version", "define_window_layout_xml", "add_layer", "add_format"):
            continue
        if command == "set" and len(args) >= 2:
            variables[args[0]] = _stack_value(" ".join(args[1:]), stack, variables)
            continue
        if command == "push":
            stack.append(_stack_value(" ".join(args), stack, variables))
            continue
        if command == "end_group":
            if not nested:
                raise RuntimeError("Unexpected end_group")
            return
        if command not in _runtime.knobs:
            raise RuntimeError(f"{command}: Unknown command")
        words = split_list(args[0]) if len(args) == 1 else tuple(args)
        if command == "Root":
            if not paste and not nested:
                _configure(graph.root(), words)
            continue

        node = graph._new_node(command)
        node._callbacks_enabled = False
        try:
            count, has_mask = _configure(node, words)
            if isinstance(node, Group):
                with node:
                    _read(records, node._script_stack, variables, nested=True)
            callbacks._emit("onCreate", node)
            if not node._attached:
                continue
            for index in range(min(count, len(stack))):
                # Merge2 reserves input 2 for a mask unless NK specifies +1.
                skip_mask = command == "Merge2" and index >= 2 and not has_mask
                slot = index + 1 if skip_mask else index
                node.setInput(slot, stack.pop())
            stack.append(node)
            if paste or not args:
                node.setSelected(True)
        finally:
            node._callbacks_enabled = True
        callbacks._schedule_update(node)
    if nested:
        raise RuntimeError("Missing end_group")


def scriptReadText(text: str, /) -> None:
    """Append NK text to the current group, preserving its selection."""
    if not isinstance(text, str):
        raise TypeError(f"scriptReadText() argument 1 must be str, not {type(text).__name__}")
    if not text:
        raise RuntimeError('couldn\'t read file "": no such file or directory')
    _read(_records(text, script=True), graph.thisGroup()._script_stack, {})


def _place_paste(nodes: list[Node], source: Node) -> None:
    """Translate a connected fragment as a unit below its selected source."""
    first = next((node for node in nodes if node.input(0) is source), None)
    if first is None:
        return
    x = source.xpos() + (source.screenWidth() - first.screenWidth()) // 2
    y = source.ypos() + source.screenHeight() + 6
    dx, dy = x - first.xpos(), y - first.ypos()
    for node in nodes:
        upstream = node.input(0)
        if node["xpos"].value() == graph._UNPLACED and upstream is not None:
            node.setXYpos(upstream.xpos(), upstream.ypos() + upstream.screenHeight() + 6)
        else:
            node.setXYpos(node.xpos() + dx, node.ypos() + dy)


def nodePaste(path: str, /) -> Node | None:
    """Paste an NK file at the selection and return the top of its node stack."""
    if not isinstance(path, str):
        raise TypeError(f"nodePaste() argument 1 must be str, not {type(path).__name__}")
    parent = graph.thisGroup()
    selected = graph.selectedNodes()
    connections = [(node, i) for node in parent.nodes() for i, source in node._inputs.items()
                   if selected and source is selected[0]]
    for node in selected:
        node.setSelected(False)
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        reason = "no such file or directory" if isinstance(exc, FileNotFoundError) else exc.strerror
        raise RuntimeError(f'couldn\'t read file "{path}": {reason}') from exc

    stack: list[Node | None] = list(reversed(selected))
    if selected:
        selected[0]._place_if_needed()
    start = len(parent._children)
    _read(_records(text, script=True), stack, {}, paste=True)
    if selected:
        _place_paste(parent._children[start:], selected[0])
    result = stack[-1] if stack else None
    if result is not None:
        parent._script_stack.append(result)
        for node, slot in connections:
            node.setInput(slot, result)
    return result
