"""In-memory Viewer nodes and the state of their GUI panels."""
from __future__ import annotations

import operator
from typing import cast
from collections.abc import Callable

from . import _runtime
from ._graph import Node, _make_node, frame, root, thisGroup, views
from ._ranges import FrameRange


class Viewer(Node):
    def _init_knobs(self, node_class: str, name: str) -> None:
        specs = _runtime.knobs[node_class].copy()
        if _runtime.major == 15:
            specs.pop("layer_display_style")
        specs["viewerProcess"] = dict(specs["viewerProcess"], values=ViewerProcess.registeredNames())
        self._add_knobs(specs, name)
        self["frame"].setValue(frame())

    def minInputs(self) -> int:
        return 1

    def maxInputs(self) -> int:
        return 10000

    def setInput(self, i: int, node: Node | None) -> bool:
        if i >= self.maxInputs():
            return False
        return super().setInput(i, node)

    def connectInput(self, i: int, node: Node | None) -> bool:
        while self.input(i) is not None:
            i += 1
        return self.setInput(i, node)

    def _image_input(self) -> Node | None:
        return self.input(int(self["input_number"].value()))

    def playbackRange(self) -> FrameRange:
        if self not in _windows:
            return FrameRange("1")
        if self["frame_range_lock"].value() and self["frame_range"].value():
            return FrameRange(self["frame_range"].value())
        return FrameRange(root().firstFrame(), root().lastFrame(), 1)

    def visibleRange(self) -> FrameRange:
        return self.playbackRange() if self in _windows else FrameRange("0")

    if _runtime.major >= 17:
        def getZoomLevel(self) -> float | None:
            window = _windows.get(self)
            return window._zoom if window else None

        def setZoomLevel(self, zoomLevel: float, center: bool = True) -> None:
            if self in _windows:
                _windows[self]._zoom = float(zoomLevel)

    def frameCached(self, f: int) -> bool | None:
        return False if self in _windows else None

    def isPlayingOrRecording(self) -> bool | None:
        window = _windows.get(self)
        return window._playing if window else None

    def roiEnabled(self) -> bool | None:
        return False if self in _windows else None

    def roi(self) -> dict[str, int] | None:
        window = _windows.get(self)
        if window is None:
            return None
        width, height = self.width(), self.height()
        x, y, r, t = self["roi"].value()
        return dict(x=round(width * (1+x)/2), y=round((height+width*y)/2),
                    r=round(width * (1+r)/2), t=round((height+width*t)/2))

    def setRoi(self, box: dict[str, int]) -> None:
        if self in _windows:
            width, height = self.width(), self.height()
            self["roi"].setValue([(2 * box["x"] - width) / width, (2 * box["y"] - height) / width,
                                  (2 * box["r"] - width) / width, (2 * box["t"] - height) / width])


class ViewerWindow:
    _node: Viewer
    _secondary: int | None
    _zoom: float

    def __init__(self):
        raise TypeError("cannot create 'ViewerWindow' instances")

    @classmethod
    def _open(cls, node: Viewer) -> ViewerWindow:
        if node in _windows:
            window = _windows.pop(node)
        else:
            window = object.__new__(cls)
            window._node = node
            window._secondary = None
            window._overlay = True
            window._playing = False
            window._zoom = 100.0
            if not node["frame_range_lock"].value():
                node["frame_range"].setValue(f"{root().firstFrame()}-{root().lastFrame()}")
            node["frame"].setValue(frame())
        _windows[node] = window
        return window

    def node(self) -> Viewer:
        self._node._require_attached()
        return self._node

    def activeInput(self, secondary: bool = False) -> int | None:
        node = self.node()
        index = self._secondary if secondary else int(node["input_number"].value())
        return index if index is not None and node.input(index) is not None else None

    def activateInput(self, input: int, secondary: bool = False) -> None:
        node = self.node()
        index = operator.index(input)
        if node.input(index) is None:
            raise ValueError("Input is not connected.")
        if secondary:
            self._secondary = index
        else:
            node["input_number"].setValue(index)

    def view(self) -> str:
        names = views()
        index = int(self.node()["view"].value())
        return names[index] if 0 <= index < len(names) else "main"

    def setView(self, s: str) -> bool:
        names = views()
        if s not in names:
            raise RuntimeError(f"View '{s}' is not in the root view list.")
        self.node()["view"].setValue(names.index(s))
        return True

    def nextView(self) -> bool:
        names = views()
        if names:
            return self.setView(names[(names.index(self.view()) + 1) % len(names)])
        return False

    def previousView(self) -> bool:
        names = views()
        if names:
            return self.setView(names[(names.index(self.view()) - 1) % len(names)])
        return False

    def showOverlay(self, show: bool) -> bool:
        changed = self._overlay != bool(show)
        self._overlay = bool(show)
        return changed

    def isOverlayShown(self) -> bool:
        return self._overlay

    def frameControl(self, i: int) -> bool:
        if i in (-5, 5):
            return self.play(i > 0)
        if i == 0:
            return self.stop()
        span = self.node().playbackRange()
        if abs(i) == 6:
            frame(span.first() if i < 0 else span.last())
        elif abs(i) <= 3:
            step = 1 if abs(i) == 1 else int(self.node()["frame_increment"].value())
            frame(max(span.first(), min(span.last(), frame() + (step if i > 0 else -step))))
        return True

    def play(self, forward: int) -> bool:
        self._playing = True
        return True

    def stop(self) -> bool:
        self._playing = False
        return True

    def getStatusMessage(self) -> None:
        return None

    def getGeometryNodes(self) -> list[Node]:
        return []

    def getCurrentErrorMessage(self) -> None:
        return None


class ViewerProcess:
    _entries: dict[str, tuple | None] = dict.fromkeys(_runtime.knobs["Viewer"]["viewerProcess"]["values"])

    @classmethod
    def registeredNames(cls) -> list[str]:
        return list(cls._entries)

    @classmethod
    def register(cls, name: str, call: Callable, args: tuple, kwargs: dict | None = None) -> None:
        cls._entries[name] = (call, args, dict(kwargs or {}))

    @classmethod
    def unregister(cls, name: str) -> None:
        cls._entries.pop(name, None)


_windows: dict[Viewer, ViewerWindow] = {}


def activeViewer() -> ViewerWindow | None:
    return next(reversed(_windows.values()), None)


def connectViewer(inputNum: int, node: Node | None) -> None:
    if not _runtime.gui:
        raise RuntimeError("This function has UI side effects; to connect a viewer without the UI open, "
                           "get the Viewer node you want and call its connectInput() method.")
    index = operator.index(inputNum)
    if not 0 <= index < 10000:
        raise ValueError("Viewer input out of range")
    group = thisGroup()
    if node is not None and not isinstance(node, Node):
        raise TypeError("expected a Node or None")
    viewer = next((v for v in reversed(_windows) if v.parent() is group), None)
    if viewer is None:
        viewer = next((v for v in group.nodes() if isinstance(v, Viewer)), None)
    if viewer is None:
        viewer = cast(Viewer, _make_node("Viewer"))
    if node is None or viewer.setInput(index, node):
        window = ViewerWindow._open(viewer)
        if viewer.input(index) is not None:
            window.activateInput(index)


def _default_viewer() -> None:
    if _runtime.gui:
        ViewerWindow._open(cast(Viewer, _make_node("Viewer")))
