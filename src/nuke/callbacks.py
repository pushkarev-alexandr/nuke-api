"""Nuke callback registration and dispatch for the offline runtime."""
from __future__ import annotations

import __main__
import traceback
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._graph import Node
    from ._knobs import Knob

_registry: defaultdict[tuple[str, str], list[tuple[Callable, tuple, dict, Node | None]]] = defaultdict(list)
_context: ContextVar[tuple[Node, Knob | None] | None] = ContextVar("nuke_callback_context", default=None)
_render_frame: ContextVar[int | None] = ContextVar("nuke_render_frame", default=None)
_changing = ContextVar("nuke_knob_changed", default=False)


def thisNode() -> Node:
    from ._graph import root
    context = _context.get()
    return root() if context is None else context[0]


def thisKnob() -> Knob | None:
    context = _context.get()
    return None if context is None else context[1]


def thisClass() -> str:
    return thisNode().Class()


@contextmanager
def _at(node, knob=None):
    token = _context.set((node, knob))
    try:
        from ._graph import root
        with node.parent() or root():
            yield
    finally:
        _context.reset(token)


def _registration(event, default="*"):
    def change(remove, call, args, kwargs, nodeClass, node=None):
        if not callable(call):
            raise ValueError("call must be a callable")
        if kwargs is not None and not isinstance(kwargs, dict):
            raise ValueError("kwargs must be a dictionary")
        entry = (call, args if isinstance(args, tuple) else (args,), kwargs or {}, node)
        entries = _registry[event, nodeClass]
        if entry in entries:
            entries.remove(entry)
        if not remove:
            entries.append(entry)

    def add(call, args=(), kwargs=None, nodeClass=default):
        change(False, call, args, kwargs, nodeClass)

    def remove(call, args=(), kwargs=None, nodeClass=default):
        change(True, call, args, kwargs, nodeClass)

    if event == "knobChanged":
        def add_for_node(call, args=(), kwargs=None, nodeClass=default, node=None):
            change(False, call, args, kwargs, nodeClass, node)

        def remove_for_node(call, args=(), kwargs=None, nodeClass=default, node=None):
            change(True, call, args, kwargs, nodeClass, node)
        return add_for_node, remove_for_node
    return add, remove


def _handlers(event, reverse=False):
    for group in (thisClass(), "*"):
        entries = tuple(_registry.get((event, group), ()))
        for call, args, kwargs, node in reversed(entries) if reverse else entries:
            if node is None or node is thisNode():
                yield call, args, kwargs


def _dispatch(event):
    if "Background" in event:
        def dispatch_background(context):
            for call, args, kwargs in _handlers(event):
                call(context, *args, **kwargs)
        return dispatch_background

    def dispatch():
        for call, args, kwargs in _handlers(event, reverse=event == "autolabel"):
            result = call(*args, **kwargs)
            if event == "autolabel" and result is not None:
                return result
    return dispatch


def _emit(event, node, knob=None, *, propagate=False):
    if event == "knobChanged" and _changing.get():
        return
    token = _changing.set(_changing.get() or event == "knobChanged")
    try:
        with _at(node, knob):
            script = node.knob(event)
            if script is not None and script.value():
                import nuke
                namespace = __main__.__dict__
                namespace.setdefault("nuke", nuke)
                if event == "autolabel":
                    label = eval(script.value(), namespace)
                    if label is not None:
                        return label
                else:
                    exec(script.value(), namespace)
            return globals()[event]()
    except Exception:
        if propagate:
            raise
        traceback.print_exc()
    finally:
        _changing.reset(token)


_pending_updates = set()


def _schedule_update(node):
    from . import _runtime
    if not _runtime.gui or _runtime.major < 16 or node in _pending_updates:
        return
    for event in ("updateUI", "autolabel"):
        knob = node.knob(event)
        if ((knob is not None and knob.value()) or _registry.get((event, "*"))
                or _registry.get((event, node.Class()))):
            break
    else:
        return
    from PySide6.QtCore import QTimer
    _pending_updates.add(node)

    def update():
        try:
            if node._attached:
                _emit("updateUI", node)
            if node._attached:
                _emit("autolabel", node)
        finally:
            _pending_updates.discard(node)
    QTimer.singleShot(0, update)


def filenameFilter(filename):
    for call, args, kwargs in _handlers("filenameFilter", reverse=True):
        result = call(filename, *args, **kwargs)
        if result is not None:
            filename = result
    return filename


def validateFilename(filename):
    valid = True
    for call, _, _ in _handlers("validateFilename"):
        if call(filename) == False:
            valid = False
    return valid


def defaultColorspaceMapper(colorspace, dataTypeHint):
    for call, args, kwargs in _handlers("defaultColorspaceMapper"):
        result = call(colorspace, dataTypeHint, *args, **kwargs)
        if result is not None:
            if not isinstance(result, str):
                raise TypeError("expected string or None")
            colorspace = result
    return colorspace


def _autosave(event):
    add, remove = _registration(event, "Root")

    def add_filter(filter):
        add(filter)

    def remove_filter(filter):
        remove(filter)

    def dispatch(filename):
        for call, _, _, _ in tuple(_registry.get((event, "Root"), ())):
            filename = call(filename)
        return filename
    return add_filter, remove_filter, dispatch

addOnUserCreate, removeOnUserCreate = _registration("onUserCreate", "*")
onUserCreate = _dispatch("onUserCreate")

addOnCreate, removeOnCreate = _registration("onCreate", "*")
onCreate = _dispatch("onCreate")

addOnDestroy, removeOnDestroy = _registration("onDestroy", "*")
onDestroy = _dispatch("onDestroy")

addKnobChanged, removeKnobChanged = _registration("knobChanged", "*")
knobChanged = _dispatch("knobChanged")

addUpdateUI, removeUpdateUI = _registration("updateUI", "*")
updateUI = _dispatch("updateUI")

addAutolabel, removeAutolabel = _registration("autolabel", "*")
autolabel = _dispatch("autolabel")

addOnScriptLoad, removeOnScriptLoad = _registration("onScriptLoad", "Root")
onScriptLoad = _dispatch("onScriptLoad")

addOnScriptSave, removeOnScriptSave = _registration("onScriptSave", "Root")
onScriptSave = _dispatch("onScriptSave")

addOnScriptClose, removeOnScriptClose = _registration("onScriptClose", "Root")
onScriptClose = _dispatch("onScriptClose")

addBeforeRender, removeBeforeRender = _registration("beforeRender", "Write")
beforeRender = _dispatch("beforeRender")

addBeforeFrameRender, removeBeforeFrameRender = _registration("beforeFrameRender", "Write")
beforeFrameRender = _dispatch("beforeFrameRender")

addAfterFrameRender, removeAfterFrameRender = _registration("afterFrameRender", "Write")
afterFrameRender = _dispatch("afterFrameRender")

addAfterRender, removeAfterRender = _registration("afterRender", "Write")
afterRender = _dispatch("afterRender")

addRenderProgress, removeRenderProgress = _registration("renderProgress", "Write")
renderProgress = _dispatch("renderProgress")

addBeforeRecording, removeBeforeRecording = _registration("beforeRecording", "Viewer")
beforeRecording = _dispatch("beforeRecording")

addAfterRecording, removeAfterRecording = _registration("afterRecording", "Viewer")
afterRecording = _dispatch("afterRecording")

addBeforeReplay, removeBeforeReplay = _registration("beforeReplay", "Viewer")
beforeReplay = _dispatch("beforeReplay")

addAfterReplay, removeAfterReplay = _registration("afterReplay", "Viewer")
afterReplay = _dispatch("afterReplay")

addBeforeBackgroundRender, removeBeforeBackgroundRender = _registration("beforeBackgroundRender", "*")
beforeBackgroundRender = _dispatch("beforeBackgroundRender")

addAfterBackgroundRender, removeAfterBackgroundRender = _registration("afterBackgroundRender", "*")
afterBackgroundRender = _dispatch("afterBackgroundRender")

addAfterBackgroundFrameRender, removeAfterBackgroundFrameRender = _registration("afterBackgroundFrameRender", "*")
afterBackgroundFrameRender = _dispatch("afterBackgroundFrameRender")

addFilenameFilter, removeFilenameFilter = _registration("filenameFilter", "*")

addValidateFilename, removeFilenameValidate = _registration("validateFilename", "Write")

addDefaultColorspaceMapper, removeDefaultColorspaceMapper = _registration("defaultColorspaceMapper", "*")

addAutoSaveFilter, removeAutoSaveFilter, autoSaveFilter = _autosave("autoSaveFilter")

addAutoSaveRestoreFilter, removeAutoSaveRestoreFilter, autoSaveRestoreFilter = _autosave("autoSaveRestoreFilter")

addAutoSaveDeleteFilter, removeAutoSaveDeleteFilter, autoSaveDeleteFilter = _autosave("autoSaveDeleteFilter")
