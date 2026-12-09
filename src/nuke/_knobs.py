from __future__ import annotations

import math
import operator
from ._animation import AnimationCurve
from ctypes import c_float
import re
from pathlib import PurePath
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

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
    def __init__(self, name: str, label: str | None = None):
        self._name = name
        self._label = name if label is None else label
        self._value: Any = None
        self._owner: Node | None = None
        self._previous_owner: Node | None = None
        self._default_state = _UNSET
        self._flags = 0
        self._tooltip = ""

    def _appearance_changed(self) -> None:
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
        if self._owner is not None:
            self._owner._knob_changed(self)
            self._owner._notify_changed(self)
        return True

    def setValue(self, value: Any) -> Any:
        return self._assign(value)

    def toScript(self) -> str:
        return str(self.value())

    def fromScript(self, text: str) -> Any:
        return self.setValue(text)


class Tab_Knob(Knob):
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
    _text = ""

    def _state(self):
        return self._text

    def toScript(self) -> str:
        return self._text

    def fromScript(self, text: str) -> bool:
        if self._default_state is _UNSET:
            self._remember_default()
        self._text = text
        return True


class String_Knob(Knob):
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
    def __init__(self, name: str, label: str = "", value: str = ""):
        super().__init__(name, label)
        self.setValue(value)


class Script_Knob(String_Knob):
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
    pass


def _printf_token(match: re.Match[str]) -> str:
    width = len(match[0])
    return "%d" if width == 1 else f"%0{width}d"


class File_Knob(EvalString_Knob):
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


class Array_Knob(Knob):
    def __init__(self, name: str, label: str | None = None):
        super().__init__(name, label)
        self._value = 0.0

    def arraySize(self) -> int:
        return 1

    def setValue(self, value: Any) -> Any:
        return self._assign(float(value))

    def getValue(self) -> Any:
        return float(self._value)

    def toScript(self) -> str:
        return format(self._value, ".10g")

    def fromScript(self, text: str) -> Any:
        return self.setValue(float(text))


class _FrameKnob(Array_Knob):
    def Class(self) -> str:
        return "Array_Knob"

    def setValue(self, value: float) -> bool:
        # Nuke converts through single precision to a signed 32-bit frame.
        number = c_float(value).value
        frame = int(number) if -(2**31) <= number < 2**31 else -(2**31)
        return self._assign(float(frame))


class Double_Knob(Array_Knob):
    def __init__(self, name: str, label: str | None = None):
        super().__init__(name, label)
        self._range = (0.0, 1.0)
        self._curve: AnimationCurve | None = None

    def setRange(self, low, high):
        self._range = float(low), float(high)
        self._appearance_changed()

    def minimum(self):
        return self._range[0]

    def maximum(self):
        return self._range[1]

    min = minimum
    max = maximum
    width = height = dimensions = Array_Knob.arraySize

    def singleValue(self):
        return False

    def defaultValue(self):
        return 0.0 if self._default_state is _UNSET else self._default_state

    def setDefaultValue(self, values):
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            raise TypeError("expecting a sequence")
        if values:
            self._default_state = float(values[0])
            self._assign(self._default_state)

    def value(self, index=0, view=None, time=None):
        if self._curve is None:
            return self._value
        from ._graph import frame
        return self._curve.evaluate(frame() if time is None else time)

    getValue = value

    def valueAt(self, time, index=0, view=None):
        return self.value(index, view, time)

    getValueAt = valueAt

    def setValue(self, value, index=0, time=None, view=None):
        if index not in (0, -1):
            return False
        if self._curve is None:
            return self._assign(float(value))
        from ._graph import frame
        return self.setValueAt(value, frame() if time is None else time, index, view)

    def _changed(self):
        if self._owner is not None:
            self._owner._knob_changed(self)
            self._owner._notify_changed(self)

    def setValueAt(self, value, time, index=0, view=None):
        if index not in (0, -1):
            return False
        if self._curve is None:
            return self.setValue(value, index)
        time, value = float(time), float(value)
        if self._curve._points.get(time) == value:
            return False
        self._curve._points[time] = value
        self._changed()
        return True

    def setAnimated(self, index=-1, view=None):
        if self._curve is not None or index not in (-1, 0):
            return False
        self._curve = AnimationCurve(self)
        self._changed()
        return True

    def isAnimated(self, index=-1, view=None):
        return self._curve is not None

    def clearAnimated(self, index=-1, view=None):
        if self._curve is None or index not in (-1, 0):
            return False
        self._value = self.value()
        self._curve = None
        self._changed()
        return True

    def animation(self, channel, view=None):
        return self._curve if channel == 0 else None

    def animations(self, view=None):
        return [self._curve] if self._curve is not None else []

    def isKeyAt(self, time, index=-1, view=None):
        return self._curve is not None and float(time) in self._curve._points

    def getKeyList(self):
        if self._curve is None:
            return []
        return sorted({int(math.copysign(math.floor(abs(t) + 0.5), t)) for t in self._curve._points})

    def removeKeyAt(self, time, index=-1, view=None):
        if self._curve is None:
            return False
        if self._curve._points.pop(float(time), None) is not None:
            self._changed()
        return True

    def setExpression(self, expression, channel=-1, view=None):
        if channel not in (-1, 0):
            return False
        if not isinstance(expression, str):
            raise TypeError("expected an expression string")
        if self._curve is None:
            self._curve = AnimationCurve(self)
        self._curve._expression = expression or "curve"
        self._changed()
        return True

    def hasExpression(self, index=-1, view=None):
        return self._curve is not None and self._curve.expression() != "curve"

    def notDefault(self):
        return self._curve is not None or self._value != self.defaultValue()

    def toScript(self):
        return super().toScript() if self._curve is None else self._curve.toScript()

    def fromScript(self, text):
        if text.startswith("{") and text.endswith("}"):
            curve = AnimationCurve(self)
            curve._load(text)
            self._curve = curve
            self._changed()
            return True
        value = float(text)
        if self._curve is None:
            return self.setValue(value)
        self._curve = None
        self._value = value
        self._changed()
        return True


class Int_Knob(Array_Knob):
    def setValue(self, value: int) -> bool:
        return self._assign(operator.index(value))

    def value(self) -> int:
        return int(self._value)

    def fromScript(self, text: str) -> bool:
        return self.setValue(int(text))


class Boolean_Knob(Array_Knob):
    def setValue(self, value: Any) -> bool:
        return self._assign(bool(value))

    def value(self) -> bool:
        return bool(self._value)

    def toScript(self) -> str:
        return "true" if self.value() else "false"

    def fromScript(self, text: str) -> bool:
        token = text.lower()
        if token not in {"true", "yes", "on", "1", "false", "no", "off", "0"}:
            raise ValueError(f"Invalid boolean {text!r}")
        return self.setValue(token in {"true", "yes", "on", "1"})


class Disable_Knob(Boolean_Knob):
    pass


class Vec2_Knob(Array_Knob):
    def arraySize(self) -> int:
        return 2

    def singleValue(self) -> bool:
        return not isinstance(self._value, list)

    def setSingleValue(self, single: bool) -> bool:
        return self.setValue(self.value(0) if single else [self.value(i) for i in range(self.arraySize())])

    def value(self, index: int | None = None) -> Any:
        if index is not None and index not in range(self.arraySize()):
            raise IndexError(index)
        if self.singleValue():
            return self._value
        return self._value.copy() if index is None else self._value[index]

    def getValue(self, index: int | None = None) -> Any:
        return self.value(index)

    def setValue(self, value: Any, index: int | None = None) -> bool:
        if isinstance(value, Sequence):
            if len(value) != self.arraySize():
                raise ValueError(f"expected {self.arraySize()} components")
            return self._assign([float(x) for x in value])
        if index is None or (index == 0 and self.singleValue()):
            return self._assign(float(value))
        if index not in range(self.arraySize()):
            raise IndexError(index)
        pair = [self.value(i) for i in range(self.arraySize())]
        pair[index] = float(value)
        return self._assign(pair)

    def toScript(self) -> str:
        if self.singleValue():
            return super().toScript()
        return " ".join(format(x, ".10g") for x in self._value)

    def fromScript(self, text: str) -> bool:
        parts = text.split()
        return self.setValue(float(parts[0]) if len(parts) == 1 else parts)


class _ProxyScaleKnob(Vec2_Knob):
    def Class(self) -> str:
        return "Array_Knob"


class WH_Knob(Vec2_Knob):
    pass


class XY_Knob(Vec2_Knob):
    def x(self) -> float:
        return self.value(0)

    def y(self) -> float:
        return self.value(1)

    def value(self, index: int | None = None) -> Any:
        value = super().value(index)
        return tuple(value) if isinstance(value, list) else value


class BBox_Knob(XY_Knob):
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
    def value(self) -> int:
        return int(self._value)

    def setValue(self, value: int) -> bool:
        return self._assign(operator.index(value))

    def fromScript(self, text: str) -> bool:
        return self.setValue(int(text, 0))

    def toScript(self) -> str:
        return hex(self.value()) if self.value() else "0"


class Enumeration_Knob(Unsigned_Knob):
    def __init__(self, name: str, label: str, values: Sequence[str]):
        super().__init__(name, label)
        self._entries = list(values)
        self._base_count = len(self._entries)
        self._value = 0

    def values(self) -> list[str]:
        return self._entries.copy()

    def value(self) -> str:
        return self._entries[self._value].split("\t")[0] if self._entries else ""

    def getValue(self) -> float:
        return float(self._value)

    def _select(self, index: int) -> bool:
        if (index < self._base_count <= self._value
                and self._value == len(self._entries) - 1):
            self._entries.pop()
        return self._assign(index)

    def setValue(self, value: int | str) -> bool:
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
        self._assign(len(self._entries) - 1)
        return False

    def toScript(self) -> str:
        return self.value()

    def fromScript(self, text: str) -> bool:
        return self.setValue(text)


class EditableEnumeration_Knob(Enumeration_Knob):
    pass


class Channel_Knob(Knob):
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
    pass
