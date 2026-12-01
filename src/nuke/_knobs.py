from __future__ import annotations

import operator
from ctypes import c_float
import re
from pathlib import PurePath
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ._graph import Node


class Knob:
    def __init__(self, name: str, label: str | None = None):
        self._name = name
        self._label = name if label is None else label
        self._value: Any = None
        self._owner: Node | None = None

    def name(self) -> str:
        return self._name

    def label(self) -> str:
        return self._label

    def Class(self) -> str:
        return type(self).__name__

    def node(self) -> Node | None:
        return self._owner

    def value(self) -> Any:
        return self._value

    def getValue(self) -> Any:
        return self.value()

    def _assign(self, value: Any) -> bool:
        if self._owner is not None and not self._owner._attached:
            raise ValueError("A PythonObject is not attached to a node")
        if self._value == value:
            return False
        self._value = value
        if self._owner is not None:
            self._owner._knob_changed(self)
        return True

    def setValue(self, value: Any) -> Any:
        return self._assign(value)

    def toScript(self) -> str:
        return str(self.value())

    def fromScript(self, text: str) -> Any:
        return self.setValue(text)


class List_Knob(Knob):
    """A list control exposes its rows through the script representation."""
    _text = ""

    def toScript(self) -> str:
        return self._text

    def fromScript(self, text: str) -> bool:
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
    pass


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
        return self.setValue(self.value(0) if single else [self.value(0), self.value(1)])

    def value(self, index: int | None = None) -> Any:
        if index not in (None, 0, 1):
            raise IndexError(index)
        if self.singleValue():
            return self._value
        return self._value.copy() if index is None else self._value[index]

    def getValue(self, index: int | None = None) -> Any:
        return self.value(index)

    def setValue(self, value: Any, index: int | None = None) -> bool:
        if isinstance(value, Sequence):
            if len(value) != 2:
                raise ValueError("expected two components")
            return self._assign([float(x) for x in value])
        if index is None or (index == 0 and self.singleValue()):
            return self._assign(float(value))
        if index not in (0, 1):
            raise IndexError(index)
        pair = [self.value(0), self.value(1)]
        pair[index] = float(value)
        return self._assign(pair)

    def toScript(self) -> str:
        if self.singleValue():
            return super().toScript()
        return " ".join(format(x, ".10g") for x in self._value)

    def fromScript(self, text: str) -> bool:
        parts = text.split()
        return self.setValue(float(parts[0]) if len(parts) == 1 else parts)


class WH_Knob(Vec2_Knob):
    pass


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
