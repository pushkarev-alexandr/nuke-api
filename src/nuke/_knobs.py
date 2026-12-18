from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from ctypes import c_float
import logging
import math
import operator
import re
from pathlib import PurePath
from typing import TYPE_CHECKING, Any

from ._animation import AnimationCurve
from ._runtime import legacy_array_api, legacy_tile_colors, major

if TYPE_CHECKING:
    from ._graph import Node


TABKNOB = 0
TABBEGINGROUP = 1
TABBEGINCLOSEDGROUP = 2
TABENDGROUP = -1

DISABLED = 128
NO_ANIMATION = 256
INVISIBLE = 1024
STARTLINE = 4096
ENDLINE = 8192
NO_UNDO = 524288
ALWAYS_SAVE = 1048576
READ_ONLY = 268435456


_UNSET = object()


class Knob:
    _class_id = 0
    _components = ""

    def __init__(self, name: str, label: str | None = None):
        self._name = name
        self._label = name if label is None else label
        self._value: Any = None
        self._owner: Node | None = None
        self._previous_owner: Node | None = None
        self._default_state: Any = _UNSET
        self._flags = 0
        self._tooltip = ""
        self._widget_updates = []

    def _appearance_changed(self) -> None:
        for update in self._widget_updates:
            update()
        refresh = getattr(self._owner, "_refresh_editor", None)
        if refresh is not None:
            refresh(self)

    def setFlag(self, flag: int) -> None:
        self._flags |= flag
        self._appearance_changed()

    def clearFlag(self, flag: int) -> None:
        self._flags &= ~flag
        self._appearance_changed()

    def getFlag(self, flag: int) -> bool:
        return bool(self._flags & flag)

    def setEnabled(self, enabled: bool) -> None:
        (self.clearFlag if enabled else self.setFlag)(DISABLED)

    def enabled(self) -> bool:
        return not self.getFlag(DISABLED)

    def setVisible(self, visible: bool) -> None:
        (self.clearFlag if visible else self.setFlag)(INVISIBLE)

    def visible(self) -> bool:
        return not self.getFlag(INVISIBLE)

    def setTooltip(self, text: str) -> None:
        self._tooltip = text
        self._appearance_changed()

    def tooltip(self) -> str:
        return self._tooltip

    def setLabel(self, text: str) -> None:
        self._label = text
        self._appearance_changed()

    def name(self) -> str:
        return self._name

    def setName(self, s: str) -> None:
        if not isinstance(s, str):
            raise TypeError("expected a string")
        if s == self._name:
            return
        if self._owner is not None:
            self._owner._rename_knob(self, s)
        self._name = s
        self._appearance_changed()

    def fullyQualifiedName(self, channel: int = -1) -> str:
        owner = self._owner
        path = "parent" if owner is None else ("knob" if owner.Class() == "Root" else owner.fullName())
        name = f"{path}.{self.name()}"
        if 0 <= channel < len(self._components) and isinstance(self, Array_Knob) and not self.singleValue():
            return name + "." + self._components[channel]
        return name

    def ClassID(self) -> int:
        return self._class_id

    def getAuthorModes(self) -> list:
        return []

    def getAuthorMode(self) -> int:
        raise RuntimeError("authoring not supported")

    def setAuthorMode(self, authorMode: int) -> None:
        raise RuntimeError("authoring not supported")

    def makeWidget(self):
        from nukescripts.panels import _make_widget
        return _make_widget(self)

    def debug(self, message: str) -> None:
        logging.getLogger("nuke").debug("%s: %s", self.fullyQualifiedName(), message)

    def warning(self, message: str) -> None:
        logging.getLogger("nuke").warning("%s: %s", self.fullyQualifiedName(), message)

    def error(self, message: str) -> None:
        logging.getLogger("nuke").error("%s: %s", self.fullyQualifiedName(), message)

    def critical(self, message: str) -> None:
        logging.getLogger("nuke").critical("%s: %s", self.fullyQualifiedName(), message)

    if major >= 16:
        def toScriptPrefix(self) -> str:
            return ""

    if major >= 17:
        def resetToDefault(self) -> None:
            self._reset_default()

    def _reset_default(self) -> None:
        if self._default_state is not _UNSET:
            self._assign(self._default_state)

    # Non-numeric knobs expose the animation API but cannot create curves.
    def setAnimated(self, index=-1, view=None) -> bool:
        return False

    def isAnimated(self, index=-1, view=None) -> bool:
        return False

    def clearAnimated(self, index=-1, view=None) -> bool:
        return False

    def hasExpression(self, index=-1, view=None) -> bool:
        return False

    def setExpression(self, expression, channel=-1, view=None) -> bool:
        return False

    def getValueAt(self, time, index=0, view=None) -> Any:
        try:
            return float(self.getValue())
        except (ValueError, TypeError):
            return 0.0

    def setValueAt(self, value, time, index=0, view=None) -> bool:
        if isinstance(value, str):
            raise TypeError("expected a number")
        return False

    def getKeyList(self) -> list[int]:
        return []

    def getNumKeys(self, index=0) -> int:
        return 0

    def getKeyIndex(self, time, index=0) -> int:
        return 0

    def getKeyTime(self, key, index=0) -> float:
        return 0.0

    def isKey(self, index=-1, view=None) -> bool:
        from ._graph import frame
        return self.isKeyAt(frame(), index, view)

    def isKeyAt(self, time, index=-1, view=None) -> bool:
        return False

    def removeKey(self, index=-1, view=None) -> bool:
        from ._graph import frame
        return self.removeKeyAt(frame(), index, view)

    def removeKeyAt(self, time, index=-1, view=None) -> bool:
        return False

    def getDerivative(self, time, index=0) -> float:
        return self.getNthDerivative(1, time, index)

    def getNthDerivative(self, n, time, index=0) -> float:
        return 0.0

    def getIntegral(self, t1, t2, index=0) -> float:
        return 0.0

    def label(self) -> str:
        return self._label

    def Class(self) -> str:
        return type(self).__name__

    def node(self) -> Node | None:
        return self._owner or self._previous_owner

    def value(self) -> Any:
        return self._value

    def getValue(self) -> Any:
        return self.value()

    def _state(self):
        return self._value

    def _remember_default(self) -> None:
        self._default_state = self._state()

    def notDefault(self) -> bool:
        return self._default_state is not _UNSET and self._state() != self._default_state

    def _assign(self, value: Any) -> bool:
        if self._owner is not None and not self._owner._attached:
            raise ValueError("A PythonObject is not attached to a node")
        if self._value == value:
            return False
        if self._default_state is _UNSET:
            self._remember_default()
        self._value = value
        self._changed()
        return True

    def _changed(self) -> None:
        for update in self._widget_updates:
            update()
        if self._owner is not None:
            self._owner._knob_changed(self)
            self._owner._notify_changed(self)

    def setValue(self, value: Any) -> Any:
        return self._assign(value)

    def toScript(self) -> str:
        return str(self.value())

    def fromScript(self, text: str) -> Any:
        return self.setValue(text)


class Link_Knob(Knob):
    """Local value for a link whose target is inside an opaque gizmo."""
    _class_id = 41


class Tab_Knob(Knob):
    _class_id = 20

    def __init__(self, name: str, label: str = "", flag: int = TABKNOB):
        super().__init__(name, label)
        self._tab_mode = operator.index(flag)
        self._value = self._tab_mode != TABBEGINCLOSEDGROUP

    def value(self) -> bool:
        return self._value

    def getValue(self) -> float:
        return 0.0

    def setValue(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise TypeError("expected a bool")
        self._assign(value)

    def notDefault(self) -> bool:
        return self._tab_mode in (TABBEGINGROUP, TABBEGINCLOSEDGROUP) and (
            self.value() != (self._tab_mode == TABBEGINGROUP)
        )

    def toScript(self) -> str:
        return "1" if self.value() else "0"

    def fromScript(self, text: str) -> bool:
        self.setValue(bool(int(text)))
        return True


class Obsolete_Knob(Knob):
    def getValue(self) -> float:
        return 0.0

    def setValue(self, value: Any) -> None:
        pass

    def toScript(self) -> str:
        return ""

    def fromScript(self, text: str) -> bool:
        if self._owner is not None:
            if self.name() == "proxy_to_format" and text in ("0", "1", "format", "scale"):
                self._owner["proxy_type"].setValue(int(text) if text.isdigit() else text)
            elif self.name() == "playback_fps":
                self._owner["fps"].fromScript(text)
        return True


class List_Knob(Knob):
    """A list control exposes its rows through the script representation."""
    _class_id = 51

    _text = ""

    def _state(self):
        return self._text

    def _reset_default(self):
        if self._default_state is not _UNSET:
            self.fromScript(self._default_state)

    def toScript(self) -> str:
        return self._text

    def fromScript(self, text: str) -> bool:
        if self._default_state is _UNSET:
            self._remember_default()
        self._text = text
        return True


class String_Knob(Knob):
    _class_id = 1

    def __init__(self, name: str, label: str | None = None):
        super().__init__(name, label)
        self._value = ""

    def value(self) -> str:
        return self._value

    def setValue(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError("expected a string")
        self._assign(value)

    def fromScript(self, text: str) -> bool | None:
        return self._assign(text)


class Text_Knob(String_Knob):
    _class_id = 26

    def __init__(self, name: str, label: str = "", value: str = ""):
        super().__init__(name, label)
        self.setValue(value)


class Script_Knob(String_Knob):
    _class_id = 32

    def __init__(self, name: str, label: str = "", command: str = ""):
        super().__init__(name, label)
        self.setValue(command)

    def setCommand(self, command: str) -> None:
        self.setValue(command)

    def execute(self):
        from . import callbacks
        owner = self.node()
        with callbacks._at(owner or callbacks.thisNode(), self):
            result = self._run() if self.value() else None
        if owner is not None:
            owner._notify_changed(self)
        return result

    def _run(self):
        from ._tcl import tcl
        return tcl(self.value())


class PyScript_Knob(Script_Knob):
    _class_id = 22

    def _run(self):
        import __main__
        import nuke
        namespace = __main__.__dict__
        namespace.setdefault("nuke", nuke)
        exec(self.value(), namespace)


class PythonKnob(String_Knob):
    pass


class EvalString_Knob(String_Knob):
    def evaluate(self) -> str:
        from ._tcl import tcl
        text = self.toScript()
        if any(c in text for c in ("[", "$", "\\")):
            return tcl("subst", text) or ""
        return text

    def getEvaluatedValue(self) -> str:
        return self.evaluate()


class Multiline_Eval_String_Knob(EvalString_Knob):
    _class_id = 43



def _printf_token(match: re.Match[str]) -> str:
    width = len(match[0])
    return "%d" if width == 1 else f"%0{width}d"


class File_Knob(EvalString_Knob):
    _class_id = 2

    _context_frame = 0

    def value(self) -> str:
        return re.sub(r"#+", _printf_token, self._value, count=1)

    def getValue(self) -> str:
        return self.value()

    def toScript(self) -> str:
        return self._value

    def fromScript(self, text: str) -> None:
        self.setValue(text)

    def evaluate(self) -> str:
        from . import _runtime
        from ._graph import frame
        return self._evaluate_at(frame() if _runtime.live_file_frame else self._context_frame)

    def _evaluate_at(self, current_frame: int) -> str:
        text = re.sub(r"#+", _printf_token, super().evaluate())
        return re.sub(r"%0?\d*d", lambda m: m[0] % current_frame, text)

    def fromUserText(self, text: str) -> None:
        suffix = re.search(r"\s+(-?\d+)(?:-(-?\d+))?$", text)
        self.setValue(text[:suffix.start()] if suffix else text)
        if self._owner and self._owner.Class() == "Write" and self.name() in ("file", "proxy"):
            extension = PurePath(self.toScript()).suffix.lower().lstrip(".")
            aliases = {"jpg": "jpeg", "tif": "tiff", "mp4": "mov", "m4v": "mov",
                       "avi": "mov", "ffmpeg": "mov", "tga": "targa", "rgb": "sgi"}
            writer = aliases.get(extension, extension)
            menu = self._owner["file_type"]
            if isinstance(menu, Enumeration_Knob):
                menu.setValue(writer if any(v.split("\t")[0] == writer for v in menu.values()) else " ")
        if suffix and suffix[2] and self._owner and self._owner.Class() == "Read":
            for key in ("first", "origfirst"):
                self._owner[key].setValue(int(suffix[1]))
            for key in ("last", "origlast"):
                self._owner[key].setValue(int(suffix[2]))


class _ArrayState:
    """One view's stored values and curves, indexed by component."""
    def __init__(self, value):
        self._value = value
        self._curves: dict[int, AnimationCurve] = {}


class Array_Knob(Knob):
    _class_id = 8
    _initial_range = (0.0, 1.0)
    _can_link = False
    _empty_animation = False

    def __init__(self, name: str, label: str | None = None):
        super().__init__(name, label)
        self._value = 0.0 if self.arraySize() == 1 or self._can_link else [0.0] * self.arraySize()
        self._range = self._initial_range
        self._curves: dict[int, AnimationCurve] = {}
        self._views: dict[str, _ArrayState] = {}
        self._remember_default()

    def arraySize(self) -> int:
        return 1

    def width(self) -> int:
        return self.arraySize()

    def height(self) -> int:
        return 1

    def dimensions(self) -> int:
        return 1

    def resize(self, w: int, h: int) -> bool:
        # All supported numeric types have a fixed number of channels.
        operator.index(w)
        operator.index(h)
        return False

    def setRange(self, low: float, high: float) -> None:
        self._range = float(low), float(high)
        self._appearance_changed()

    def minimum(self) -> float:
        return self._range[0]

    def maximum(self) -> float:
        return self._range[1]

    min = minimum
    max = maximum

    def frame(self) -> float:
        from ._graph import frame
        if self._owner is None:
            return 0.0
        if not legacy_array_api or self._owner.Class() == "Root":
            return float(frame())
        return float(self._owner._context_frame)

    def _view(self, view):
        return self._views.get(view, self)

    def splitView(self, view: str) -> None:
        from ._graph import views
        if view not in views()[1:] or view in self._views:
            return
        state = _ArrayState(self._value)
        state._curves = {i: curve._copy(self, i, view) for i, curve in self._curves.items()}
        self._views[view] = state
        self._changed()

    def unsplitView(self, view: str) -> None:
        if self._views.pop(view, None) is not None:
            self._changed()

    def _channels(self, index, view=None):
        count = self.arraySize() if isinstance(self._view(view)._value, list) else 1
        if index is None or index == -1:
            return range(count)
        return (index,) if 0 <= index < count else ()

    def singleValue(self, view=None) -> bool:
        return self.arraySize() > 1 and not isinstance(self._view(view)._value, list)

    def setSingleValue(self, single: bool, view=None) -> bool:
        if bool(single) == self.singleValue(view):
            return False
        state = self._view(view)
        values = self._values(view)
        if single and self._can_link:
            state._value = values[0]
            state._curves = {i: c for i, c in state._curves.items() if i == 0}
        elif self.arraySize() > 1:
            state._value = [values[0]] * self.arraySize()
            curve = state._curves.get(0)
            state._curves = {i: curve._copy(self, i, view) for i in range(self.arraySize())} if curve else {}
        self._changed()
        return True

    def _values(self, view=None) -> list[float]:
        raw = self._view(view)._value
        return list(map(float, raw)) if isinstance(raw, list) else [float(raw)] * self.arraySize()

    def array(self) -> list[float]:
        return self._values()

    vect = array

    def defaultValue(self) -> float:
        default = self._default_state
        return float(default[0] if isinstance(default, list) else default)

    def setDefaultValue(self, values: Sequence[float]) -> None:
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            raise TypeError("expecting a sequence")
        if not values:
            return
        if self.arraySize() == 1 or (len(values) == 1 and self._can_link):
            default = float(values[0])
        else:
            if len(values) != self.arraySize():
                raise ValueError(f"expected {self.arraySize()} components")
            default = list(map(float, values))
        self._default_state = default
        if self.arraySize() == 1:
            self.setRange(min(self.min(), self.defaultValue()), max(self.max(), self.defaultValue()))
        if not self._curves and not self._views:
            self._reset_default()

    def _reset_default(self):
        changed = self.notDefault()
        self._empty_animation = False
        self._curves.clear()
        self._views.clear()
        self._value = self._default_state
        if changed:
            self._changed()

    def notDefault(self) -> bool:
        return self._empty_animation or bool(self._curves or self._views) or super().notDefault()

    def getValue(self, index=None, view=None, time=None) -> Any:
        state = self._view(view)
        values = self._values(view)

        def sample(i):
            curve = state._curves.get(i)
            return values[i] if curve is None else curve.evaluate(self.frame() if time is None else time)

        if not isinstance(state._value, list):
            return sample(0)
        if index is None or index == -1:
            return [sample(i) for i in range(len(values))]
        return sample(index if index in range(self.arraySize()) else 0)

    value = getValue

    def valueAt(self, time, index=None, view=None) -> Any:
        return Array_Knob.getValue(self, index, view, time)

    getValueAt = valueAt

    def setValue(self, value, index=None, time=None, view=None) -> bool:
        if self._owner is not None:
            self._owner._require_attached()
        state = self._view(view)
        values = self._values(view)
        linked = self.singleValue(view)
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            if len(value) != self.arraySize():
                raise ValueError(f"expected {self.arraySize()} components")
            values = list(map(float, value))
            linked = False
            channels = range(self.arraySize())
        elif index is None or index == -1:
            values = [float(value)] * self.arraySize()
            linked = self._can_link
            channels = range(1 if linked else self.arraySize())
        elif index in range(self.arraySize()):
            values[index] = float(value)
            linked = linked and index == 0
            channels = (index,)
        else:
            return False

        if linked:
            state._curves = {i: c for i, c in state._curves.items() if i == 0}
        raw = values[0] if linked or self.arraySize() == 1 else values
        changed = state._value != raw and not state._curves
        if state._curves:
            t = self.frame() if time is None else float(time)
            for i in channels:
                curve = state._curves.get(i)
                if curve is None:
                    changed |= values[i] != self._values(view)[i]
                elif curve._points.get(t) != values[i]:
                    curve._points[t] = values[i]
                    changed = True
        state._value = raw
        if changed:
            self._changed()
        return changed

    def setValueAt(self, value, time, index=None, view=None) -> bool:
        return Array_Knob.setValue(self, float(value), index, time, view)

    def setAnimated(self, index=-1, view=None) -> bool:
        curves = self._view(view)._curves
        added = False
        for i in self._channels(index, view):
            if i not in curves:
                curves[i] = AnimationCurve(self, i, view)
                added = True
        if added:
            self._empty_animation = False
            self._changed()
        return added

    def isAnimated(self, index=-1, view=None) -> bool:
        if index == -1 and self._empty_animation and view is None:
            return True
        return any(i in self._view(view)._curves for i in self._channels(index, view))

    def clearAnimated(self, index=-1, view=None) -> bool:
        state = self._view(view)
        channels = [i for i in self._channels(index, view) if i in state._curves]
        if index == -1 and self._empty_animation and view is None:
            self._empty_animation = False
            if not channels:
                self._changed()
                return True
        if not channels:
            return False
        values = self._values(view)
        for i in channels:
            values[i] = state._curves[i].evaluate(self.frame())
        for i in channels:
            del state._curves[i]
        state._value = values if isinstance(state._value, list) else values[0]
        self._changed()
        return True

    def animation(self, channel, view=None) -> AnimationCurve | None:
        return self._view(view)._curves.get(channel)

    def animations(self, view=None) -> list[AnimationCurve]:
        curves = self._view(view)._curves
        return [curves[i] for i in sorted(curves)]

    def deleteAnimation(self, curve: AnimationCurve) -> None:
        if curve.knob() is not self or self.animation(curve.knobIndex(), curve._view) is not curve:
            raise ValueError("not found.")
        self.clearAnimated(curve.knobIndex(), curve._view)

    def copyAnimation(self, channel: int, curve: AnimationCurve, view=None) -> None:
        if channel not in self._channels(-1, view):
            raise ValueError("invalid channel")
        self._view(view)._curves[channel] = curve._copy(self, channel, view)
        self._empty_animation = False
        self._changed()

    def copyAnimations(self, curves: Sequence[AnimationCurve], view=None) -> None:
        for i, curve in zip(self._channels(-1, view), curves):
            self.copyAnimation(i, curve, view)

    def setKeyAt(self, time, index=-1, view=None) -> None:
        state = self._view(view)
        self._empty_animation = False
        for i in self._channels(index, view):
            value = self.valueAt(time, i, view)
            if i not in state._curves:
                state._curves[i] = AnimationCurve(self, i, view)
            state._curves[i]._points[float(time)] = value
        self._changed()

    def isKeyAt(self, time, index=-1, view=None) -> bool:
        curves = self._view(view)._curves
        return any(i in curves and float(time) in curves[i]._points for i in self._channels(index, view))

    def isKey(self, index=-1, view=None) -> bool:
        return self.isKeyAt(self.frame(), index, view)

    def removeKey(self, index=-1, view=None) -> bool:
        return self.removeKeyAt(self.frame(), index, view)

    def getKeyList(self) -> list[int]:
        return sorted({int(math.copysign(math.floor(abs(t) + 0.5), t))
                       for curve in self._curves.values() for t in curve._points})

    def getNumKeys(self, index=0) -> int:
        curve = self.animation(index)
        return curve.size() if curve else 0

    def getKeyIndex(self, time, index=0) -> int:
        curve = self.animation(index)
        return bisect_right(sorted(curve._points), time) - 1 if curve else -1

    def getKeyTime(self, key, index=0) -> float:
        if key < 0:
            raise ValueError("expecting a non-negative integer value")
        curve = self.animation(index)
        if not curve or not curve.size():
            return self.frame()
        return sorted(curve._points)[min(key, curve.size() - 1)]

    def removeKeyAt(self, time, index=-1, view=None) -> bool:
        state = self._view(view)
        values = self._values(view)
        changed = False
        for i in self._channels(index, view):
            curve = state._curves.get(i)
            if curve is None or time not in curve._points:
                continue
            value = curve._points.pop(time)
            if not curve.size() and curve.expression() == "curve":
                del state._curves[i]
                values[i] = value
            changed = True
        if changed:
            state._value = values if isinstance(state._value, list) else values[0]
            self._changed()
        return changed or (legacy_array_api and self.isAnimated(index, view))

    def getNthDerivative(self, n, time, index=0) -> float:
        curve = self.animation(index)
        return curve._derivative(operator.index(n), float(time)) if curve else 0.0

    def getIntegral(self, t1, t2, index=0) -> float:
        # Through 17.0 the binding integrates the last stored component.
        if legacy_array_api:
            return (t2 - t1) * self._values()[index]
        curve = self.animation(index)
        return curve._integral(float(t1), float(t2)) if curve else (t2 - t1) * self.valueAt(t1, index)

    def setExpression(self, expression, channel=-1, view=None) -> bool:
        if not isinstance(expression, str):
            raise TypeError("expected an expression string")
        channels = self._channels(channel, view)
        if not channels:
            return False
        self._empty_animation = False
        curves = self._view(view)._curves
        for i in channels:
            if i not in curves:
                curves[i] = AnimationCurve(self, i, view)
            curves[i]._expression = expression or "curve"
        self._changed()
        return True

    def hasExpression(self, index=-1, view=None) -> bool:
        curves = self._view(view)._curves
        return any(i in curves and curves[i].expression() != "curve" for i in self._channels(index, view))

    def _view_script(self, view=None):
        state = self._view(view)
        values = self._values(view)
        return " ".join(state._curves[i].toScript() if i in state._curves else format(values[i], ".10g")
                        for i in self._channels(-1, view))

    def toScript(self) -> str:
        script = self._view_script()
        if not self._views:
            return script
        parts = ["default", "{" + script + "}"]
        for view in self._views:
            parts.extend([view, "{" + self._view_script(view) + "}"])
        return "(" + " ".join(parts) + ")"

    def _parse_view(self, text, view):
        from ._tcl import split_list
        fields = split_list(text) if "{" in text else text.split()
        if len(fields) == 1 and self.arraySize() > 1 and not self._can_link:
            fields = fields * self.arraySize()
        if len(fields) not in (1, self.arraySize()):
            raise ValueError(f"expected {self.arraySize()} components")
        values, curves = [], {}
        for i, field in enumerate(fields):
            try:
                values.append(float(field))
            except ValueError:
                if "{" not in text:
                    raise
                curve = AnimationCurve(self, i, view)
                curve._load("{" + field + "}")
                curves[i] = curve
                values.append(0.0)
        state = _ArrayState(values[0] if len(values) == 1 else values)
        state._curves = curves
        return state

    def fromScript(self, text: str) -> bool:
        from ._tcl import split_list
        views = {}
        if text.startswith("(") and text.endswith(")"):
            fields = split_list(text[1:-1])
            if not fields or len(fields) % 2 or fields[0] != "default":
                raise ValueError("expected view and value pairs")
            text = fields[1]
            for view, data in zip(fields[2::2], fields[3::2]):
                views[view] = self._parse_view(data, view)
        state = self._parse_view(text, None)
        if not (views or self._views or state._curves or self._curves):
            return self._load_static(state._value)
        # Loading a static script removes channel curves. Foundry keeps the
        # knob-wide animation flag until clearAnimated() is called.
        self._empty_animation = bool(self._curves and not state._curves and not views)
        self._views = views
        self._value, self._curves = state._value, state._curves
        self._changed()
        return True

    def _load_static(self, value):
        return Array_Knob.setValue(self, value)


class _FrameKnob(Array_Knob):
    def _load_static(self, value):
        return self.setValue(value)

    def Class(self) -> str:
        return "Array_Knob"

    def setValue(self, value: float, index=None, time=None, view=None) -> bool:
        # Nuke converts through single precision to a signed 32-bit frame.
        number = c_float(value).value
        frame = int(number) if -(2**31) <= number < 2**31 else -(2**31)
        return super().setValue(frame, index, time, view)


class Double_Knob(Array_Knob):
    _class_id = 7


class Int_Knob(Array_Knob):
    _class_id = 3

    # Foundry narrows setValue to one positional argument on these scalar types.
    def setValue(self, value: int, /) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return super().setValue(operator.index(value))

    def value(self) -> int:
        return int(self.getValue())


class Boolean_Knob(Array_Knob):
    _class_id = 6

    def setValue(self, value: Any, /) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return super().setValue(bool(value))

    def value(self) -> bool:
        return bool(self.getValue())

    def toScript(self) -> str:
        if self._curves or self._views:
            return super().toScript()
        return "true" if self.value() else "false"

    def fromScript(self, text: str) -> bool:
        if text.startswith(("{", "(")):
            return super().fromScript(text)
        token = text.lower()
        if token not in {"true", "yes", "on", "1", "false", "no", "off", "0"}:
            raise ValueError(f"Invalid boolean {text!r}")
        self._curves.clear()
        self._views.clear()
        return self.setValue(token in {"true", "yes", "on", "1"})


class Disable_Knob(Boolean_Knob):
    _class_id = 80


class Vec2_Knob(Array_Knob):
    _can_link = True

    def arraySize(self) -> int:
        return 2


class _ProxyScaleKnob(Vec2_Knob):
    _class_id = 78

    def Class(self) -> str:
        return "Array_Knob"


class WH_Knob(Vec2_Knob):
    _class_id = 14
    _initial_range = (0.0, 100.0)
    _components = "wh"


class XY_Knob(Vec2_Knob):
    _class_id = 12
    _can_link = False
    _components = "xy"

    def x(self) -> float:
        return self.value(0)

    def y(self) -> float:
        return self.value(1)

    def value(self, index: int | None = None) -> Any:
        value = super().getValue(index)
        return tuple(value) if isinstance(value, list) else value


class BBox_Knob(XY_Knob):
    _class_id = 15
    _components = "xyrt"

    def setX(self, value: float) -> None:
        self.setValue(value, 0)

    def setY(self, value: float) -> None:
        self.setValue(value, 1)

    def arraySize(self) -> int:
        return 4

    def r(self) -> float:
        return self.value(2)

    def t(self) -> float:
        return self.value(3)

    def setR(self, value: float) -> None:
        self.setValue(value, 2)

    def setT(self, value: float) -> None:
        self.setValue(value, 3)


class AColor_Knob(Vec2_Knob):
    _class_id = 19
    _components = "rgba"

    def __init__(self, name: str, label: str | None = None):
        super().__init__(name, label)
        self._value = [0.0] * self.arraySize()
        self._remember_default()

    def arraySize(self) -> int:
        return 4


class ShuffleLinks(Knob):
    def _channels(self, key: str) -> list[str]:
        return layer_channels(self._owner[key].value()) if self._owner else layer_channels("rgba")

    def _refresh(self):
        sources = [self._channels("in1"), self._channels("in2")]
        links = []
        for i, key in enumerate(("out1", "out2")):
            for dest in self._channels(key):
                old = next((v for v in self._value if v[2] == dest), None) if i == 0 else None
                if old and (old[0] == -1 or old[1] in sources[old[0]]):
                    links.append(old)
                else:
                    links.append((-1, "black", dest))
        self._assign(links)

    def setValue(self, value):
        links = list(self._value or [])
        for mapping in value:
            if len(mapping) == 2:
                source, dest = mapping
                input_ = 0 if source in self._channels("in1") else 1
            else:
                input_, source, dest = mapping
            if source in ("black", "white"):
                input_ = -1
            elif input_ not in (0, 1) or source not in self._channels(f"in{input_ + 1}"):
                raise RuntimeError(f'Channel "{source}" not found in input channels')
            entry = (input_, source, dest)
            index = next((i for i, link in enumerate(links) if link[2] == dest), None)
            if index is not None:
                links[index] = entry
            elif self._owner:
                raise RuntimeError(f'Channel "{dest}" not found in output channels')
            else:
                links.append(entry)
        return self._assign(links)

    def value(self):
        return self._value.copy()

    def toScript(self) -> str:
        words = [str(len(self._value))]
        outputs = self._channels("out1")
        for i, (src, channel, dest) in enumerate(self._value):
            slot = int(i >= len(outputs))
            src_index = -1 if src == -1 else self._channels(f"in{src + 1}").index(channel)
            words.extend(map(str, (channel, src, src_index, dest, slot, self._channels(f"out{slot + 1}").index(dest))))
        return '"' + ' '.join(words) + '"'

    def fromScript(self, text: str):
        count, *words = text.strip('"').split()
        if len(words) != 6 * int(count):
            raise ValueError("Invalid Shuffle2 mappings")
        return self._assign([(int(words[i+1]), words[i], words[i+3]) for i in range(0, len(words), 6)])


def layer_channels(layer: str) -> list[str]:
    rgba = ["rgba.red", "rgba.green", "rgba.blue", "rgba.alpha"]
    if layer in ("rgba", "all"):
        return rgba
    if layer == "rgb":
        return rgba[:3]
    if layer in ("alpha", "red", "green", "blue"):
        return ["rgba." + layer]
    if layer in ("depth", "Z"):
        return ["depth.Z"]
    return [] if layer == "none" else [layer]


class Format:
    def __init__(self, width: int, height: int, pixelAspect: float = 1.0, name: str = ""):
        self._width, self._height = width, height
        self._aspect, self._name = pixelAspect, name

    def width(self) -> int:
        return self._width

    def height(self) -> int:
        return self._height

    def pixelAspect(self) -> float:
        return self._aspect

    def name(self) -> str:
        return self._name


class Format_Knob(Knob):
    _class_id = 17

    def _reset_default(self):
        if self._default_state is not _UNSET:
            self.fromScript(self._default_state or "0")

    def _state(self):
        return self.toScript() if self._value is not None else None

    def value(self) -> Format:
        if self._value is not None:
            return self._value
        if self._owner is not None and self._owner.Class() != "Root":
            from ._graph import root
            return root().format()
        return Format(640, 480)

    def actualValue(self) -> Format:
        return self.value()

    def getValue(self) -> float:
        return 0.0

    def setValue(self, value):
        from ._runtime import formats
        if isinstance(value, str):
            if value not in formats:
                raise TypeError("Unrecognized format")
            width, height, aspect = formats[value]
            value = Format(width, height, aspect, value)
        elif value is not None and not isinstance(value, Format):
            value = Format(*value)
        if value is not None and self._value is not None and vars(value) == vars(self._value):
            return False
        return self._assign(value)

    def toScript(self) -> str:
        f = self.value()
        if self._value is None:
            return "0"
        return f"{f.width()} {f.height()} 0 0 {f.width()} {f.height()} {f.pixelAspect():g} {f.name()}".strip()

    def fromScript(self, text: str):
        if text == "0":
            self._assign(None)
            return True
        fields = text.split()
        if len(fields) >= 7:
            self.setValue(Format(int(fields[0]), int(fields[1]), float(fields[6]), " ".join(fields[7:])))
        else:
            try:
                self.setValue(text)
            except TypeError:
                pass
        return True


class Unsigned_Knob(Array_Knob):
    pass


class ColorChip_Knob(Unsigned_Knob):
    _class_id = 40

    def value(self) -> int:
        return int(self.getValue()) & 0xFFFFFFFF

    def setValue(self, value: int, /) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return super().setValue(operator.index(value) & 0xFFFFFFFF)

    def fromScript(self, text: str) -> bool:
        if text.startswith(("{", "(")):
            return super().fromScript(text)
        value = int(text, 0)
        if self.name() == "tile_color":
            # NK and factory arguments accept legacy palette indices.
            # Direct setValue() always takes a packed unsigned color.
            if value >= 0:
                value &= 0xFFFFFFFF
            if 0 < value < len(legacy_tile_colors) and value != self.getValue():
                value = legacy_tile_colors[value]
        return super().fromScript(str(value))

    def toScript(self) -> str:
        if self._curves or self._views:
            return super().toScript()
        value = self.value()
        return hex(value) if value >= 10 else str(value)


class Enumeration_Knob(Unsigned_Knob):
    _class_id = 4

    def __init__(self, name: str, label: str, values: Sequence[str]):
        super().__init__(name, label)
        self._entries = list(values)
        self._base_count = len(self._entries)
        self._value = 0

    def values(self) -> list[str]:
        return self._entries.copy()

    def value(self) -> str:
        index = int(super().getValue())
        return self._entries[index].split("\t")[0] if 0 <= index < len(self._entries) else ""

    def getValue(self, index=None, view=None, time=None) -> float:
        return super().getValue(index, view, time)

    def _select(self, index: int) -> bool:
        if (index < self._base_count <= self._value
                and self._value == len(self._entries) - 1):
            self._entries.pop()
        return super().setValue(index)

    def setValue(self, value: int | str, /) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        entries = self._entries
        if isinstance(value, int):
            if 0 <= value < len(entries):
                return self._select(value)
            value = str(value)
        if not isinstance(value, str):
            raise TypeError("expected an integer index or an item name")
        for index, entry in enumerate(entries):
            key, *metadata = entry.split("\t")
            aliases = metadata[2].split(",") if len(metadata) >= 3 else ()
            if value == key or value in aliases:
                return self._select(index)
        self._entries.append(value)
        super().setValue(len(self._entries) - 1)
        return False

    def toScript(self) -> str:
        if self._curves or self._views:
            return super().toScript()
        return self.value()

    def fromScript(self, text: str) -> bool:
        if text.startswith(("{", "(")) and text not in self._entries:
            return super().fromScript(text)
        self._curves.clear()
        self._views.clear()
        return self.setValue(text)


class EditableEnumeration_Knob(Enumeration_Knob):
    _class_id = 85


class Channel_Knob(Knob):
    _class_id = 11

    def setValue(self, value: str) -> None:
        if self._owner and self._owner.Class() == "Copy" and self.name().startswith(("from", "to")):
            self._assign(value.removeprefix("rgba."))
            return
        self._assign({"rgba.alpha": "alpha", "depth.Z": "depth"}.get(value, value))

    def getValue(self) -> float:
        return {"none": 0.0, "green": 0.0, "blue": 0.0, "alpha": 4.0,
                "depth": 5.0}.get(self._value, 1.0)

    def toScript(self) -> str:
        if self._value in ("red", "green", "blue"):
            return " ".join(("" if color == self._value else "-") + "rgba." + color
                            for color in ("red", "green", "blue"))
        return self._value


class ChannelMask_Knob(Channel_Knob):
    _class_id = 10
