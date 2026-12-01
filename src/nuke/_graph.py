from __future__ import annotations

import re
from pathlib import PurePath
from typing import TYPE_CHECKING, Any, Literal, overload

if TYPE_CHECKING:
    from .nodes import _BlurNode, _ReadNode, _WriteNode

from . import _knobs as knobs
from . import _runtime as profile


class Node:
    def __init__(self, node_class: str, name: str):
        self._class = node_class
        self._attached = True
        self._inputs: dict[int, Node] = {}
        self._knobs: dict[str, knobs.Knob] = {}
        self._init_knobs(node_class, name)

    def _init_knobs(self, node_class: str, name: str) -> None:
        self._add_knobs(profile.knobs[node_class], name)

    def _add_knobs(self, specs: dict, name: str = "") -> None:
        for key, spec in specs.items():
            knob_type = getattr(knobs, spec["type"])
            if knob_type is knobs.Enumeration_Knob:
                if key == "colorspace":
                    values = root()._colorspaces()
                elif key == "OCIO_config":
                    values = profile.colors["configs"]
                else:
                    values = spec["values"]
                knob = knob_type(key, spec["label"], values)
            else:
                knob = knob_type(key, spec["label"])
            knob.setValue(name if key == "name" and self._class != "Root" else spec["default"])
            if "default_script" in spec:
                knob.fromScript(spec["default_script"])
            self.addKnob(knob)

    def _require_attached(self) -> None:
        if not self._attached:
            raise ValueError("A PythonObject is not attached to a node")

    def Class(self) -> str:
        self._require_attached()
        return self._class

    def name(self) -> str:
        return self["name"].value()

    def fullName(self) -> str:
        return self.name()

    def setName(self, name: str, uncollide: bool = True) -> None:
        if uncollide and any(n is not self and n.name() == name for n in root()._children):
            name = _next_name(re.sub(r"\d+$", "", name))
        self["name"].setValue(name)

    def __getitem__(self, key: str) -> knobs.Knob:
        self._require_attached()
        try:
            return self._knobs[key]
        except KeyError:
            raise NameError(f"knob {key} does not exist") from None

    def knob(self, name: str) -> knobs.Knob | None:
        self._require_attached()
        return self._knobs.get(name)

    def knobs(self) -> dict[str, knobs.Knob]:
        self._require_attached()
        return self._knobs.copy()

    def addKnob(self, knob: knobs.Knob) -> None:
        self._require_attached()
        if knob.node() is not None or knob.name() in self._knobs:
            raise ValueError(f"Knob {knob.name()!r} is already attached")
        self._knobs[knob.name()] = knob
        knob._owner = self
        if isinstance(knob, knobs.File_Knob) and self.Class() != "Root":
            knob._context_frame = frame()

    def _knob_changed(self, knob: knobs.Knob) -> None:
        if knob.name() == "selected":
            selection = root()._selection
            if knob.value():
                selection.insert(0, self)
            elif self in selection:
                selection.remove(self)
        elif knob.name() == "file" and self.Class() == "Read":
            extension = PurePath(knob.value()).suffix.lower().lstrip(".")
            extension = {"jpg": "jpeg", "tif": "tiff"}.get(extension, extension)
            file_type = self["file_type"]
            if isinstance(file_type, knobs.Enumeration_Knob) and extension in file_type.values():
                file_type.setValue(extension)

    def setSelected(self, selected: bool) -> None:
        self["selected"].setValue(selected)

    def isSelected(self) -> bool:
        return bool(self["selected"].value())

    def input(self, i: int) -> Node | None:
        self._require_attached()
        if i < 0:
            raise ValueError("expecting a non-negative integer value")
        return self._inputs.get(i)

    def inputs(self) -> int:
        self._require_attached()
        return max(self._inputs, default=-1) + 1

    def minInputs(self) -> int:
        return {"Root": 0, "Read": 0, "Blur": 2, "Write": 1}[self.Class()]

    def maxInputs(self) -> int:
        return self.minInputs()

    def setInput(self, i: int, node: Node | None) -> bool:
        self._require_attached()
        if i < 0:
            raise RuntimeError("Input index must be positive")
        if node is None:
            self._inputs.pop(i, None)
            return True
        if not isinstance(node, Node):
            raise TypeError("expected a Node or None")
        node._require_attached()
        pending = [node]
        seen = set()
        while pending:
            upstream = pending.pop()
            if upstream is self:
                return False
            if upstream not in seen:
                seen.add(upstream)
                pending.extend(upstream._inputs.values())
        self._inputs[i] = node
        return True


class _Write(Node):
    _writer_format = " "

    def _knob_changed(self, knob: knobs.Knob) -> None:
        super()._knob_changed(knob)
        if knob.name() == "file_type":
            for key in profile.write_formats.get(self._writer_format, {}):
                self._knobs.pop(key)._owner = None
            self._writer_format = knob.value()
            self._add_knobs(profile.write_formats.get(self._writer_format, {}))


class Group(Node):
    def nodes(self) -> list[Node]:
        return self._children.copy()

    def selectedNodes(self) -> list[Node]:
        return [node for node in self._children if node.isSelected()]

    def __init__(self, node_class: str, name: str):
        self._children: list[Node] = []
        super().__init__(node_class, name)


class Root(Group):
    def __init__(self):
        self._selection: list[Node] = []
        self._restored = False
        self._frame = 0
        super().__init__("Root", "")

    @overload
    def __getitem__(self, key: Literal["OCIO_config", "colorManagement"]) -> knobs.Enumeration_Knob: ...

    @overload
    def __getitem__(self, key: Literal["project_directory"]) -> knobs.File_Knob: ...

    @overload
    def __getitem__(self, key: str) -> knobs.Knob: ...

    def __getitem__(self, key: str) -> knobs.Knob:
        return super().__getitem__(key)

    def name(self) -> str:
        return self["name"].value() or "Root"

    def fullName(self) -> str:
        return "root"

    def isSelected(self) -> bool:
        return False

    def inputs(self) -> int:
        raise AttributeError("invalid")

    def firstFrame(self) -> int:
        return int(self["first_frame"].value())

    def lastFrame(self) -> int:
        return int(self["last_frame"].value())

    def fps(self) -> float:
        return self["fps"].value()

    def proxy(self) -> bool:
        return self["proxy"].value()

    def setProxy(self, b: object, /) -> None:
        self["proxy"].setValue(b)

    def setFrame(self, n: float, /) -> None:
        knob = self["frame"]
        knob.setValue(n)
        # At startup the knob displays frame 1 while the current frame is 0.
        self._frame = int(knob.value())

    def _knob_changed(self, knob: knobs.Knob) -> None:
        if knob.name() == "colorManagement" and knob.value() == "Nuke":
            self._restored = True
        elif knob.name() == "frame":
            self._frame = int(knob.value())

    def _colorspaces(self) -> list[str]:
        if self["colorManagement"].value() == "Nuke":
            return profile.colors["nuke_restored" if self._restored else "nuke"]
        menu = self["OCIO_config"]
        config = menu.value()
        if config == "custom" and self["customOCIOConfigPath"].value():
            raise NotImplementedError(f"Colorspaces for OCIO config {config!r} have no bundled profile")
        if menu.getValue() >= len(profile.colors["configs"]) or config == "custom":
            config = "nuke-default"
        return profile.colors["ocio"][config]


_root = Root()


def root() -> Root:
    return _root


def views() -> list[str]:
    from ._tcl import split_list

    names: list[str] = []
    for line in root()["views"].toScript().splitlines():
        line = line.strip()
        # NK accepts both plain rows and multiple braced rows on one line.
        rows = split_list(line) if line.startswith("{") else (line,)
        for row in rows:
            fields = split_list(row)
            if fields:
                name = fields[0]
                names.append(name if name not in names else "")
    return names


def frame(f: int | None = None) -> int:
    if f is not None:
        _root.setFrame(int(f))
    return _root._frame


class _Preferences(Node):
    def _init_knobs(self, node_class: str, name: str) -> None:
        from ._preferences import load
        for knob in load():
            self.addKnob(knob)

    def fullName(self) -> str:
        return "preferences"

    def isSelected(self) -> bool:
        return False

    def setSelected(self, selected: bool) -> None:
        pass

    def _knob_changed(self, knob: knobs.Knob) -> None:
        pass

    def minInputs(self) -> int:
        return 0

    def setInput(self, i: int, node: Node | None) -> bool:
        return False


_preferences = _Preferences("Preferences", "Preferences")


def allNodes(filter: str | None = None) -> list[Node]:
    return [n for n in reversed(_root._children) if not filter or n.Class() == filter]


def delete(node: Node | None, /) -> None:
    if node is None or node is _root or node is _preferences:
        return
    if not isinstance(node, Node):
        raise TypeError("expecting a Nuke node type")
    upstream = node.input(0)
    _root._children.remove(node)
    for child in _root._children:
        for slot, source in list(child._inputs.items()):
            if source is node:
                child.setInput(slot, upstream)
    node.setSelected(False)
    node._inputs.clear()
    node._attached = False


def selectedNodes(filter: str | None = None) -> list[Node]:
    return [n for n in _root._selection if not filter or n.Class() == filter]


def selectedNode() -> Node:
    if not _root._selection:
        raise ValueError("No node selected")
    return _root._selection[0]


@overload
def toNode(name: Literal["preferences"]) -> Node: ...


@overload
def toNode(name: str) -> Node | None: ...


def toNode(name: str) -> Node | None:
    if name == "preferences":
        return _preferences
    if name == "root":
        return _root
    name = name.removeprefix("root.")
    return next((n for n in reversed(_root._children) if n.name() == name), None)


def _next_name(base: str) -> str:
    number = 1
    while toNode(f"{base}{number}") is not None:
        number += 1
    return f"{base}{number}"


def _make_node(node_class: str, inputs=(), **options: Any) -> Node:
    node_type = _Write if node_class == "Write" else Node
    node = node_type(node_class, _next_name(node_class))
    try:
        for key, value in options.items():
            knob = node.knob(key)
            if knob is None:
                raise LookupError(f"knob {key} cannot be found.")
            knob.setValue(value)
        for index, source in enumerate(inputs):
            node.setInput(index, source)
    except Exception:
        if node.isSelected():
            node.setSelected(False)
        raise
    _root._children.append(node)
    return node


@overload
def createNode(node: Literal["Read"], knobs: str = "", inpanel: bool = True) -> _ReadNode: ...


@overload
def createNode(node: Literal["Write"], knobs: str = "", inpanel: bool = True) -> _WriteNode: ...


@overload
def createNode(node: Literal["Blur"], knobs: str = "", inpanel: bool = True) -> _BlurNode: ...


@overload
def createNode(node: str, knobs: str = "", inpanel: bool = True) -> Node: ...


def createNode(node: str, knobs: str = "", inpanel: bool = True) -> Node:
    if node not in ("Read", "Blur", "Write"):
        raise RuntimeError(f"{node}: Unknown command")
    from ._tcl import split_list
    words = split_list(knobs) if knobs else ()
    selected = selectedNodes()
    new = _make_node(node)
    if selected and new.maxInputs():
        source = selected[0]
        for child in _root._children:
            for slot, connected in list(child._inputs.items()):
                if connected is source:
                    child.setInput(slot, new)
        new.setInput(0, source)
    for old in selected:
        old.setSelected(False)
    for i in range(0, len(words), 2):
        key = words[i]
        if i + 1 == len(words):
            new.setSelected(True)
            raise RuntimeError(f"{new.name()}.{key}: missing value")
        knob = new.knob(key)
        if key == "name":
            new.setName(words[i + 1])
        elif knob is not None:
            knob.fromScript(words[i + 1])
    new.setSelected(True)
    return new


def scriptClear() -> None:
    for node in _root._children:
        node.setSelected(False)
        node._attached = False
    _root._children.clear()
    _root._frame = int(_root._frame != 0)
    for key, schema in profile.knobs["Root"].items():
        _root[key].setValue(schema["default"])
        if "default_script" in schema:
            _root[key].fromScript(schema["default_script"])
    _root._restored = True
