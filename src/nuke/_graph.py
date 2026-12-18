from __future__ import annotations

import operator
import re
from contextvars import ContextVar
from pathlib import PurePath
from typing import TYPE_CHECKING, Any, Literal, overload

if TYPE_CHECKING:
    from ._viewer import Viewer
    from .nodes import _BlurNode, _DAGNode, _OtherClass, _ReadNode, _WriteNode

from . import _knobs as knobs
from . import _runtime as profile
from . import callbacks
from ._ranges import FrameRange


EXPRESSIONS, INPUTS, HIDDEN_INPUTS, LINKINPUTS, LINKNODE_INPUTS = 1, 2, 4, 8, 16
_ALL_CONNECTIONS = EXPRESSIONS | INPUTS | HIDDEN_INPUTS | LINKINPUTS | LINKNODE_INPUTS
_UNPLACED = 1 << 30
_ALL_METADATA = object()


class Node:
    _control_panel: Any = None

    def __init__(self, node_class: str, name: str):
        self._class = node_class
        self._context_frame = 0 if node_class == "Root" else frame()
        self._attached = True
        self._callbacks_enabled = False
        self._parent: Group | None = None
        self._inputs: dict[int, Node] = {}
        self._user_knobs: set[str] = set()
        self._knobs: dict[str, knobs.Knob] = {}
        self._init_knobs(node_class, name)

        if node_class == "Root":
            events = ["onScriptLoad", "onScriptSave", "onScriptClose"]
        elif node_class in ("Preferences", "PanelNode"):
            events = []
        else:
            events = ["onCreate", "onDestroy", "knobChanged", "updateUI", "autolabel"]
            if node_class == "Write":
                events += ["beforeRender", "afterRender", "beforeFrameRender", "afterFrameRender", "renderProgress"]
            if node_class == "Viewer":
                events += ["beforeReplay", "afterReplay", "beforeRecording", "afterRecording"]
        if node_class not in ("Root", "Preferences", "PanelNode"):
            for key, initial in (("xpos", _UNPLACED), ("ypos", 0)):
                coord = knobs._FrameKnob(key, "INVISIBLE")
                coord._class_id = 3
                if key == "xpos":
                    coord.setRange(0, _UNPLACED)
                coord.setValue(initial)
                coord._remember_default()
                self._attach_knob(coord)
        for event in events:
            self._attach_knob(knobs.PythonKnob(event, ""))
        self._callbacks_enabled = True

    def _notify_changed(self, knob: knobs.Knob) -> None:
        if self._callbacks_enabled:
            callbacks._emit("knobChanged", self, knob)
            if self._attached:
                callbacks._schedule_update(self)

    def _input_changed(self) -> None:
        knob = knobs.Knob("inputChange")
        knob._owner = self
        self._notify_changed(knob)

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
            if "class_id" in spec:
                knob._class_id = spec["class_id"]
            if "range" in spec:
                knob.setRange(*spec["range"])
            knob.setValue(name if key == "name" and self._class != "Root" else spec["default"])
            if "default_script" in spec:
                knob.fromScript(spec["default_script"])
            if key != "name" and not (self._class == "Root" and key in ("format", "proxy_type", "proxy_format")):
                knob._remember_default()
            self._attach_knob(knob)

    def _require_attached(self) -> None:
        if not self._attached:
            raise ValueError("A PythonObject is not attached to a node")

    def Class(self) -> str:
        self._require_attached()
        return self._class

    def name(self) -> str:
        return self["name"].value()

    def fullName(self) -> str:
        if self._parent is not None and self._parent is not _root:
            return self._parent.fullName() + "." + self.name()
        return self.name()

    def parent(self) -> Group | None:
        return self._parent

    def _image_input(self) -> Node | None:
        if self.Class() == "Switch":
            slot = int(self["which"].value())
            return self.input(max(0, min(slot, self.inputs() - 1)))
        if self.Class() == "Input" and self._parent:
            return self._parent.input(int(self["number"].value()))
        if isinstance(self, Group):
            return self.output()
        return self.input(0)

    def format(self) -> knobs.Format:
        self._require_attached()
        cls = self.Class()
        if cls == "Constant" or (cls == "Reformat" and self["type"].value() == "to format"):
            return self["format"].value()
        source = self._image_input()
        f = source.format() if source else root().format()
        if cls == "Crop" and self["reformat"].value():
            x, y, r, t = self["box"].value()
            return knobs.Format(max(1, int(r-x)), max(1, int(t-y)), f.pixelAspect())
        if cls != "Reformat":
            return f
        if self["type"].value() == "scale":
            scale = self["scale"].value()
            return knobs.Format(max(1, round(f.width()*scale)), max(1, round(f.height()*scale)), f.pixelAspect())
        width, height = int(self["box_width"].value()), int(self["box_height"].value())
        resize = self["resize"].value()
        if not self["box_fixed"].value() and resize != "distort":
            sx, sy = width / f.width(), height / f.height()
            scale = {"width": sx, "height": sy, "fit": min(sx, sy), "fill": max(sx, sy), "none": 1}[resize]
            width, height = round(f.width()*scale), round(f.height()*scale)
        return knobs.Format(max(1, width), max(1, height), f.pixelAspect())

    def metadata(self, key=_ALL_METADATA, time: float | None = None, view: str | int | None = None):
        from ._metadata import read_metadata
        self._require_attached()
        if key is not _ALL_METADATA and not isinstance(key, str):
            raise TypeError("metadata key must be a string")
        if self.Class() == "Read":
            names = views()
            if isinstance(view, int):
                view = names[view] if 0 <= view < len(names) else None
            data = read_metadata(self, frame() if time is None else int(time),
                                 view or (names[0] if names else "main"))
        else:
            source = self._image_input() if self.Class() != "Root" else None
            if source is not None:
                return source.metadata(key, time, view)
            if self.Class() in ("NoOp", "Dot", "Group", "Switch", "Viewer", "Input"):
                return None
            data = {}
        return data if key is _ALL_METADATA else data.get(key)

    def width(self) -> int:
        return self.format().width()

    def height(self) -> int:
        return self.format().height()

    def _screen_size(self) -> tuple[int, int]:
        cls = self.Class()
        if not profile.gui:
            return 0, 0
        if cls == "Dot":
            size = round(12 * _preferences["dot_node_scale"].value())
            return size, size
        # Default Nuke 17.1 DAG at 1:1. Label rows are 13 px, rounded
        # down to an even total height. Groups have an extra border.
        height = {"Read": 67, "Constant": 67, "Blur": 33, "Copy": 33, "Group": 30}.get(cls, 20)
        label = self.knob("label")
        if label and label.value() and cls != "Root":
            height += 13 * (1 + label.value().count("\n"))
        return 80, height - height % 2

    def screenWidth(self) -> int:
        return self._screen_size()[0]

    def screenHeight(self) -> int:
        return self._screen_size()[1]

    def showControlPanel(self, forceFloat: object = False) -> None:
        self._require_attached()
        if profile.gui:
            from ._gui import show_control_panel
            # There is no docking area in the offline GUI.
            show_control_panel(self)

    def pixelAspect(self) -> float:
        return self.format().pixelAspect()

    def _frame_bounds(self) -> tuple[int, int]:
        cls = self.Class()
        if cls == "Root":
            return self.firstFrame(), self.lastFrame()
        if cls in ("Read", "Constant"):
            first, last = int(self["first"].value()), int(self["last"].value())
            if cls == "Read":
                from ._filename import _frame_offset
                text, mode = self["frame"].value(), self["frame_mode"].value()
                if text and mode != "expression":
                    offset = _frame_offset(text, mode, first, False)
                    return first - offset, last - offset
            return first, last
        if cls == "Viewer":
            return 1, 1
        source = self._image_input()
        if source is not None:
            return source._frame_bounds()
        if cls in ("Switch", "NoOp", "Group", "Dot", "Input"):
            return 1, 1
        return root().firstFrame(), root().lastFrame()

    def firstFrame(self) -> int:
        return self._frame_bounds()[0]

    def lastFrame(self) -> int:
        return self._frame_bounds()[1]

    def frameRange(self) -> FrameRange:
        first, last = self._frame_bounds()
        return FrameRange(first, last, 1 if last >= first else -1)

    def channels(self) -> list[str]:
        cls = self.Class()
        if cls in ("Read", "Constant"):
            return knobs.layer_channels(self["channels"].value() if cls == "Constant" else "rgba")
        source = self._image_input()
        channels = source.channels() if source else []
        if cls == "Shuffle2":
            channels.extend(link[2] for link in self["mappings"].value())
        elif cls == "Merge2":
            for slot, node in self._inputs.items():
                if slot not in (0, 2):
                    channels.extend(node.channels())
        elif cls == "Copy":
            for i in range(4):
                if self[f"from{i}"].value() != "none":
                    channels.extend(knobs.layer_channels(self[f"to{i}"].value()))
        return list(dict.fromkeys(channels))

    def setName(self, name: str, uncollide: bool = True) -> None:
        if uncollide and self._parent and any(n is not self and n.name() == name for n in self._parent._children):
            name = _next_name(re.sub(r"\d+$", "", name), self._parent)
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
        self._attach_knob(knob)
        self._user_knobs.add(knob.name())
        if self._control_panel is not None:
            self._control_panel.populate()

    def _rename_knob(self, knob: knobs.Knob, name: str) -> None:
        self._require_attached()
        old = knob.name()
        if name in self._knobs:
            raise ValueError(f"Knob {name!r} is already attached")
        self._knobs = {name if key == old else key: value for key, value in self._knobs.items()}
        if old in self._user_knobs:
            self._user_knobs.remove(old)
            self._user_knobs.add(name)

    def removeKnob(self, knob: knobs.Knob) -> None:
        self._require_attached()
        if knob is not None and not isinstance(knob, knobs.Knob):
            raise TypeError("expecting a Nuke knob type")
        if knob is None or knob.name() not in self._user_knobs or self.knob(knob.name()) is not knob:
            raise ValueError("not found.")
        self._user_knobs.remove(knob.name())
        del self._knobs[knob.name()]
        knob._owner = None
        knob._previous_owner = self
        if self._control_panel is not None:
            self._control_panel.populate()

    def _attach_knob(self, knob: knobs.Knob) -> None:
        self._require_attached()
        if knob._owner is not None or knob.name() in self._knobs:
            raise ValueError(f"Knob {knob.name()!r} is already attached")
        self._knobs[knob.name()] = knob
        knob._owner = self
        knob._previous_owner = None
        if isinstance(knob, knobs.File_Knob) and self.Class() != "Root":
            knob._context_frame = frame()

    def _knob_changed(self, knob: knobs.Knob) -> None:
        if self.Class() == "Shuffle2" and knob.name() in ("in1", "in2", "out1", "out2"):
            mapping = self["mappings"]
            if isinstance(mapping, knobs.ShuffleLinks):
                mapping._refresh()
        if knob.name() == "selected":
            selection = (self._parent or thisGroup())._selection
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

    def selectOnly(self) -> None:
        self._require_attached()
        if self._parent is None:
            raise ValueError("Node is not in a DAG")
        for selected in self._parent._selection.copy():
            if selected is not self:
                selected.setSelected(False)
        self.setSelected(True)

    def _position_knob(self, key: str) -> knobs.Knob:
        if self is root():
            raise ValueError("The root node's position is undefined.")
        return self[key]

    def _place_if_needed(self) -> None:
        if self._position_knob("xpos").value() == _UNPLACED:
            siblings = self._parent.nodes() if self._parent else []
            positions = [n["xpos"].value() for n in siblings if n["xpos"].value() != _UNPLACED]
            self.setXYpos(int(max(positions, default=-110)) + 110, 0)

    def xpos(self) -> int:
        self._place_if_needed()
        return int(self["xpos"].value())

    def ypos(self) -> int:
        self._place_if_needed()
        return int(self["ypos"].value())

    def setXpos(self, x: int) -> None:
        self._position_knob("xpos").setValue(operator.index(x))

    def setYpos(self, y: int) -> None:
        self._position_knob("ypos").setValue(operator.index(y))

    def setXYpos(self, x: int, y: int) -> None:
        x, y = operator.index(x), operator.index(y)
        self.setXpos(x)
        self.setYpos(y)

    def dependencies(self, what: int = _ALL_CONNECTIONS) -> list[Node]:
        self._require_attached()
        if not operator.index(what) & INPUTS:
            return []
        return list(dict.fromkeys(self._inputs[i] for i in sorted(self._inputs)))

    def dependent(self, what: int = _ALL_CONNECTIONS, forceEvaluate: bool = True) -> list[Node]:
        self._require_attached()
        if not operator.index(what) & INPUTS:
            return []
        return [node for node in reversed(allNodes(group=root(), recurseGroups=True))
                if self in node._inputs.values()]

    def input(self, i: int) -> Node | None:
        self._require_attached()
        if i < 0:
            raise ValueError("expecting a non-negative integer value")
        return self._inputs.get(i)

    def inputs(self) -> int:
        self._require_attached()
        return max(self._inputs, default=-1) + 1

    def minInputs(self) -> int:
        if self.Class() in profile.graph_nodes:
            return profile.graph_nodes[self.Class()]["inputs"][0]
        return {"Root": 0, "Read": 0, "Blur": 2, "Write": 1}[self.Class()]

    def maxInputs(self) -> int:
        if self.Class() in profile.graph_nodes:
            return profile.graph_nodes[self.Class()]["inputs"][1]
        return self.minInputs()

    def canSetInput(self, i: int, node: Node | None) -> bool:
        self._require_attached()
        if self is root():
            raise AttributeError("invalid")
        if not 0 <= operator.index(i) < 10000:
            return False
        if node is None:
            return True
        if not isinstance(node, Node):
            raise TypeError("expecting a Nuke node type")
        node._require_attached()
        if node is root():
            return False
        pending = [node]
        seen = set()
        while pending:
            upstream = pending.pop()
            if upstream is self:
                return False
            if upstream not in seen:
                seen.add(upstream)
                pending.extend(upstream._inputs.values())
        return True

    def setInput(self, i: int, node: Node | None) -> bool:
        if i < 0:
            raise RuntimeError("Input index must be positive")
        if not self.canSetInput(i, node):
            return False
        if node is None:
            if self._inputs.pop(i, None) is not None:
                self._input_changed()
            return True
        if self._inputs.get(i) is not node:
            self._inputs[i] = node
            self._input_changed()
        return True

    def connectInput(self, i: int, node: Node | None) -> bool:
        self._require_attached()
        if self is root():
            raise AttributeError("invalid")
        capacity = self.maxInputs()
        if not capacity:
            return False
        cls = self.Class()
        limit = min(capacity, max(self.minInputs(), self.inputs()) + 1)
        requested = operator.index(i)
        fallback = 1 if cls in ("Copy", "Merge2") else 0
        slot = requested if 0 <= requested < limit else fallback
        if self.input(slot) is not None:
            candidates = range(limit)
            if cls in ("Copy", "Merge2"):
                candidates = [1, 0, *range(3, limit)] + ([2] if cls == "Copy" else [])
            slot = next((idx for idx in candidates if self.input(idx) is None), slot)
        return self.setInput(slot, node)


class PanelNode(Node):
    def __init__(self):
        super().__init__("PanelNode", "PanelNode")

    def _init_knobs(self, node_class: str, name: str) -> None:
        knob = knobs.String_Knob("name")
        knob.setValue(name)
        self._attach_knob(knob)
        self._attach_knob(knobs.PythonKnob("knobChanged"))

    def removeKnob(self, knob: knobs.Knob) -> None:
        super().removeKnob(knob)
        knob._previous_owner = None

    def _notify_changed(self, knob: knobs.Knob) -> None:
        callbacks._emit("knobChanged", self, knob)


class _Write(Node):
    _writer_format = " "
    _quality_controls = ("mov64_bitrate", "mov64_bitrate_tolerance", "mov64_quality_min", "mov64_quality_max")

    def _mov_codec_controls(self) -> None:
        codec = self["mov64_codec"].value()
        for key, active in (("mov_prores_codec_profile", codec == "appr"),
                            ("mov_h264_codec_profile", codec == "h264")):
            self[key].setVisible(active)
            self[key].setEnabled(active)
        interframe = codec in ("h264", "mp4v", "mp1v")
        quality_visible = interframe or codec in ("mjpa", "mjpb", "jpeg")
        for key in ("mov64_quality", *self._quality_controls):
            self[key].setVisible(quality_visible)
        self["mov64_b_frames"].setVisible(interframe)
        self["mov64_gop_size"].setVisible(interframe or codec == "rle ")
        self["dataRange"].setEnabled(codec in ("AVdn", "AVdh"))

    def _mov_color_control(self, key: str) -> None:
        custom = self.knob(key.replace("mov64_", "mov64_custom_", 1))
        if custom is not None:
            active = self[key].value() == "Custom"
            custom.setVisible(active)
            custom.setEnabled(active)

    def _apply_h264_quality(self, quality: str) -> None:
        # Nuke reports only the edited knob to knobChanged. Update the derived
        # values together before dispatching that callback.
        menu = self["mov64_quality"]
        menu._value = menu.values().index(quality)
        for key, value in zip(self._quality_controls, profile.h264_quality_presets.get(quality, ())):
            self[key]._value = float(value)


    def _knob_changed(self, knob: knobs.Knob) -> None:
        super()._knob_changed(knob)
        if knob.name() == "file_type":
            for key in profile.write_formats.get(self._writer_format, {}):
                self._knobs.pop(key)._owner = None
            self._writer_format = knob.value()
            self._add_knobs(profile.write_formats.get(self._writer_format, {}))
            if self._writer_format == "mov":
                self["mov64_fps"]._value = root().fps()
                self["mov64_format"].setVisible(False)
                self._mov_codec_controls()
                for key in ("mov64_color_primaries", "mov64_transfer_function"):
                    self._mov_color_control(key)
            if self._control_panel is not None:
                self._control_panel.populate()
        elif self._writer_format == "mov":
            key = knob.name()
            if key == "mov64_codec":
                self._mov_codec_controls()
                if knob.value() == "h264":
                    self._apply_h264_quality("High")
            elif key in ("mov64_color_primaries", "mov64_transfer_function"):
                self._mov_color_control(key)
            elif self["mov64_codec"].value() == "h264":
                if key == "mov64_quality":
                    self._apply_h264_quality(knob.value())
                elif key in self._quality_controls:
                    self._apply_h264_quality("Custom")



class Group(Node):
    def run(self, function):
        with self:
            return function()

    def begin(self) -> None:
        self._require_attached()
        _contexts.set((*_contexts.get(), self))

    def end(self) -> None:
        stack = _contexts.get()
        if stack and stack[-1] is self:
            _contexts.set(stack[:-1])

    def __enter__(self) -> Group:
        self.begin()
        return self

    def __exit__(self, *exc) -> None:
        self.end()

    def node(self, name: str) -> Node | None:
        head, _, tail = name.partition(".")
        self._require_attached()
        found = next((n for n in reversed(self._children) if n.name() == head), None)
        if tail:
            return found.node(tail) if isinstance(found, Group) else None
        return found

    def output(self) -> Node | None:
        return next((n for n in self._children if n.Class() == "Output"), None)

    def minInputs(self) -> int:
        return max((int(n["number"].value()) + 1 for n in self._children if n.Class() == "Input"), default=0)

    def maxInputs(self) -> int:
        return self.minInputs()

    def nodes(self) -> list[Node]:
        self._require_attached()
        return self._children.copy()

    def selectedNodes(self) -> list[Node]:
        return [node for node in self._children if node.isSelected()]

    def __init__(self, node_class: str, name: str):
        self._children: list[Node] = []
        self._selection: list[Node] = []
        self._script_stack: list[Node | None] = []
        super().__init__(node_class, name)


class Root(Group):
    def __init__(self):
        self._restored = False
        self._frame = 0
        super().__init__("Root", "")

    @overload
    def __getitem__(self, key: Literal["format", "proxy_format"]) -> knobs.Format_Knob: ...

    @overload
    def __getitem__(self, key: Literal["OCIO_config", "colorManagement", "proxy_type", "proxySetting", "render_mode"]) -> knobs.Enumeration_Knob: ...

    @overload
    def __getitem__(self, key: Literal["project_directory"]) -> knobs.File_Knob: ...

    @overload
    def __getitem__(self, key: Literal["proxy", "lock_range", "is_live"]) -> knobs.Boolean_Knob: ...

    @overload
    def __getitem__(self, key: Literal["proxy_scale"]) -> knobs._ProxyScaleKnob: ...

    @overload
    def __getitem__(self, key: Literal["proxy_to_format", "frame_increment", "playback_fps"]) -> knobs.Obsolete_Knob: ...

    @overload
    def __getitem__(self, key: str) -> knobs.Knob: ...

    def __getitem__(self, key: str) -> knobs.Knob:
        return super().__getitem__(key)

    @overload
    def knob(self, name: Literal["format", "proxy_format"]) -> knobs.Format_Knob: ...

    @overload
    def knob(self, name: Literal["OCIO_config", "colorManagement", "proxy_type", "proxySetting", "render_mode"]) -> knobs.Enumeration_Knob: ...

    @overload
    def knob(self, name: Literal["project_directory"]) -> knobs.File_Knob: ...

    @overload
    def knob(self, name: Literal["proxy", "lock_range", "is_live"]) -> knobs.Boolean_Knob: ...

    @overload
    def knob(self, name: Literal["proxy_scale"]) -> knobs._ProxyScaleKnob: ...

    @overload
    def knob(self, name: Literal["proxy_to_format", "frame_increment", "playback_fps"]) -> knobs.Obsolete_Knob: ...

    @overload
    def knob(self, name: str) -> knobs.Knob | None: ...

    def knob(self, name: str) -> knobs.Knob | None:
        return super().knob(name)

    def format(self) -> knobs.Format:
        return self["format"].value()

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
            if profile.gui:
                from ._viewer import _windows
                for viewer in _windows:
                    viewer["frame"].setValue(self._frame)
        elif profile.gui and knob.name() in ("first_frame", "last_frame"):
            from ._viewer import _windows
            for viewer in _windows:
                if not viewer["frame_range_lock"].value():
                    viewer["frame_range"].setValue(f"{self.firstFrame()}-{self.lastFrame()}")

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
_contexts: ContextVar[tuple[Group, ...]] = ContextVar("nuke_groups", default=())


def thisGroup() -> Group:
    stack = _contexts.get()
    return stack[-1] if stack else _root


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
    current = callbacks._render_frame.get()
    return _root._frame if current is None or f is not None else current


class _Preferences(Node):
    def _init_knobs(self, node_class: str, name: str) -> None:
        from ._preferences import load
        for knob in load():
            self._attach_knob(knob)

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


def allNodes(filter: str | None = None, group: Group | None = None, recurseGroups: bool = False) -> list[Node]:
    result = []
    for node in reversed((group or thisGroup())._children):
        if not filter or node.Class() == filter:
            result.append(node)
        if recurseGroups and isinstance(node, Group):
            result.extend(allNodes(filter, node, True))
    return result


def delete(node: Node | None, /) -> None:
    if node is None or node is _root or node is _preferences:
        return
    if not isinstance(node, Node):
        raise TypeError("expecting a Nuke node type")
    node._require_attached()
    if getattr(node, "_deleting", False):
        return
    node._deleting = True
    callbacks._emit("onDestroy", node)
    if node._control_panel is not None:
        node._control_panel.close()
    upstream = node.input(0)
    parent = node._parent
    if parent is None:
        raise ValueError("A PythonObject is not attached to a node")
    if isinstance(node, Group):
        for child in node.nodes():
            delete(child)
        stack = _contexts.get()
        if node in stack:
            _contexts.set(stack[:stack.index(node)])
    from ._viewer import Viewer, _windows
    if isinstance(node, Viewer):
        _windows.pop(node, None)
    downstream = node.dependent()
    parent._children.remove(node)
    parent._script_stack[:] = [item for item in parent._script_stack if item is not node]
    for child in downstream:
        for slot, source in list(child._inputs.items()):
            if source is node:
                child.setInput(slot, upstream)
    node.setSelected(False)
    node._inputs.clear()
    node._attached = False


def selectedNodes(filter: str | None = None) -> list[Node]:
    return [n for n in thisGroup()._selection if not filter or n.Class() == filter]


def selectedNode() -> Node:
    if not thisGroup()._selection:
        raise ValueError("No node selected")
    return thisGroup()._selection[0]


@overload
def toNode(name: Literal["preferences"]) -> Node: ...


@overload
def toNode(name: str) -> Node | None: ...


def toNode(name: str) -> Node | None:
    if name == "preferences":
        return _preferences
    if name == "root":
        return _root
    if name.startswith("root."):
        return _root.node(name[5:])
    return thisGroup().node(name) or _root.node(name)


def _next_name(base: str, parent: Group) -> str:
    number = 1
    while parent.node(f"{base}{number}") is not None:
        number += 1
    return f"{base}{number}"


def _new_node(node_class: str) -> Node:
    parent = thisGroup()
    from ._viewer import Viewer
    if node_class in profile.knobs:
        node_type = {"Write": _Write, "Group": Group, "Viewer": Viewer}.get(node_class, Node)
        base = {"Merge2": "Merge", "Shuffle2": "Shuffle"}.get(node_class, node_class)
        node = node_type(node_class, _next_name(base, parent))
        node._parent = parent
    else:
        from ._gizmo import load_gizmo
        node = load_gizmo(node_class, parent)
    if node_class == "Input":
        used = {int(n["number"].value()) for n in parent.nodes() if n.Class() == "Input"}
        node["number"].setValue(next(i for i in range(len(used) + 1) if i not in used))
    parent._children.append(node)
    return node


def _make_node(node_class: str, inputs=(), *, _user_create=False, **options: Any) -> Node:
    parent = thisGroup()
    node = _new_node(node_class)
    node._callbacks_enabled = not _user_create
    callbacks._emit("onUserCreate" if _user_create else "onCreate", node)
    try:
        for key, value in options.items():
            knob = node.knob(key)
            if knob is None:
                raise LookupError(f"knob {key} cannot be found.")
            if isinstance(knob, knobs.ColorChip_Knob):
                knob.fromScript(str(value))
            elif isinstance(knob, knobs.Vec2_Knob) and isinstance(value, str):
                knob.fromScript(value)
            else:
                knob.setValue(value)
        for index, source in enumerate(inputs):
            node.setInput(index, source)
    except Exception:
        if node.isSelected():
            node.setSelected(False)
        parent._children.remove(node)
        node._attached = False
        raise
    if node._attached:
        parent._script_stack.append(node)
        if not _user_create:
            callbacks._schedule_update(node)
    return node


@overload
def createNode(node: Literal["Viewer"], knobs: str = "", inpanel: bool = True) -> Viewer: ...


@overload
def createNode(node: Literal["Read"], knobs: str = "", inpanel: bool = True) -> _ReadNode: ...


@overload
def createNode(node: Literal["Write"], knobs: str = "", inpanel: bool = True) -> _WriteNode: ...


@overload
def createNode(node: Literal["Blur"], knobs: str = "", inpanel: bool = True) -> _BlurNode: ...


@overload
def createNode(node: Literal["Group"], knobs: str = "", inpanel: bool = True) -> Group: ...


@overload
def createNode(node: _OtherClass, knobs: str = "", inpanel: bool = True) -> _DAGNode: ...


@overload
def createNode(node: str, knobs: str = "", inpanel: bool = True) -> Node: ...


def createNode(node: str, knobs: str = "", inpanel: bool = True) -> Node:
    if node == "Root":
        raise RuntimeError(f"{node}: Unknown command")
    from ._tcl import split_list
    words = split_list(knobs) if knobs else ()
    selected = selectedNodes()
    new = _make_node(node, _user_create=True)
    try:
        if selected and new.maxInputs():
            source = selected[0]
            for child in thisGroup()._children:
                for slot, connected in list(child._inputs.items()):
                    if connected is source and node != "Viewer":
                        child.setInput(slot, new)
            if node == "Switch":
                for slot, upstream in enumerate(reversed(selected)):
                    new.setInput(slot, upstream)
            elif node in ("Merge2", "Copy"):
                ordered = list(reversed(selected))
                if node == "Copy" and len(selected) > 2:
                    ordered = selected[:2]
                for slot, upstream in zip([1, 0, *range(3, len(ordered) + 1)], ordered):
                    new.setInput(slot, upstream)
            else:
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
    finally:
        new._callbacks_enabled = True
    callbacks._emit("onCreate", new)
    if new._attached:
        callbacks._schedule_update(new)
    if node == "Viewer" and profile.gui and inpanel:
        from ._viewer import Viewer, ViewerWindow
        if isinstance(new, Viewer):
            ViewerWindow._open(new)
    return new


def scriptClear() -> None:
    _contexts.set(())
    callbacks._emit("onScriptClose", _root)
    callbacks._emit("onDestroy", _root)
    for node in _root.nodes():
        delete(node)
    _root._script_stack.clear()
    for key in ("onScriptLoad", "onScriptSave", "onScriptClose"):
        _root[key].setValue("")
    _root._frame = int(_root._frame != 0)
    for key, schema in profile.knobs["Root"].items():
        _root[key].setValue(schema["default"])
        if "default_script" in schema:
            _root[key].fromScript(schema["default_script"])
    _root._restored = True
    from ._viewer import _default_viewer
    _default_viewer()
    callbacks._emit("onCreate", _root)
