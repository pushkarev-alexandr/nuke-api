"""Read a process-local preference snapshot without evaluating NK or Qt data."""
from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from . import _knobs as knobs
from . import _runtime as profile


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _records(text: str) -> Iterator[list[str]]:
    """Tokenize newline-delimited NK records, retaining nested braced words."""
    record: list[str] = []
    word: list[str] = []
    depth = 0
    quoted = started = False
    chars = iter(text + "\n")
    for ch in chars:
        if ch == "\\":
            following = next(chars, "")
            if following == "\n":
                word.append(" ")
            elif depth or following not in '\\"{}[]$ ':
                word.extend((ch, following))
            else:
                word.append(following)
            started = True
        elif depth:
            if ch == "{":
                depth += 1
            if ch == "}":
                depth -= 1
            if depth:
                word.append(ch)
        elif ch == '"' and (quoted or not started):
            quoted = not quoted
            started = True
        elif not quoted and not started and ch == "{":
            depth = 1
            started = True
        elif not quoted and ch.isspace():
            if started:
                record.append("".join(word))
                word.clear()
                started = False
            if ch == "\n" and record:
                yield record
                record = []
        else:
            word.append(ch)
            started = True


def _ini_values(text: str) -> Iterator[tuple[str, str]]:
    section = "General"
    for row in text.splitlines():
        row = row.strip()
        if row.startswith("[") and row.endswith("]"):
            section = unquote(row[1:-1])
        elif "=" in row and not row.startswith(("#", ";")):
            key, value = row.split("=", 1)
            key = unquote(key.strip().replace("\\", "/"))
            value = value.strip()
            if value.startswith("@") and not value.startswith("@@"):
                continue  # Serialized Qt objects (geometry, QByteArray, etc.)
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1].replace(r'\"', '"')
            if value.startswith("@@"):
                value = value[1:]
            name = key if section == "General" else f"{section}/{key}"
            yield name, value


def _scalar(name: str, text: str) -> knobs.Knob:
    if text.lower() in ("true", "false"):
        return knobs.Boolean_Knob(name)
    if re.fullmatch(r"[+-]?(0|[1-9]\d*)", text):
        return knobs.Int_Knob(name)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?", text):
        return knobs.Double_Knob(name)
    return knobs.String_Knob(name)


class _StoredKnob(knobs.Knob):
    """Keep the native class name for controls represented only by their value."""
    def __init__(self, name: str, label: str, native_class: str):
        super().__init__(name, label)
        self._native_class = native_class

    def Class(self) -> str:
        return self._native_class


class _ListPreference(_StoredKnob):
    """Nuke exposes the list via toScript() and its numeric value via value()."""
    def fromScript(self, text: str) -> None:
        self._text = text

    def toScript(self) -> str:
        return self._text


class _HotkeyMenu(knobs.Enumeration_Knob):
    # This menu uses numeric item IDs in a different order than its menu rows.
    def Class(self) -> str:
        return "Enumeration_Knob"

    def getValue(self) -> float:
        return float(self.value())

    def setValue(self, value: str | int) -> bool:
        return super().setValue(str(value))


def _apply(knob: knobs.Knob, text: str) -> None:
    try:
        if isinstance(knob, knobs.Enumeration_Knob) and text.isdecimal():
            knob.setValue(int(text))
        else:
            knob.fromScript(text)
    except (ValueError, OverflowError):
        pass  # Keep the previous value for a malformed numeric setting.


def _user_knob(declaration: str) -> knobs.Knob | None:
    fields = next(_records(declaration), [])
    if len(fields) < 2:
        return None
    kind, name, *options = fields

    def option(key: str, default: str) -> str:
        if key in options and options.index(key) + 1 < len(options):
            return options[options.index(key) + 1]
        return default

    label = option("l", name)
    if kind == "4":
        return knobs.Enumeration_Knob(name, label, next(_records(option("M", "")), []))
    types = {"1": knobs.String_Knob, "2": knobs.File_Knob, "3": knobs.Int_Knob,
             "6": knobs.Boolean_Knob, "7": knobs.Double_Knob}
    cls = types.get(kind)
    return cls(name, label) if cls else None


def load() -> list[knobs.Knob]:
    branch = f"{profile.major}.{profile.minor}"
    schema = profile._data("preferences.json")
    fields: dict[str, knobs.Knob] = {}
    specs = schema["common"] | schema[branch]
    specs.update(UIFont=["Font_Knob", "font", "Verdana"], UIFontSize=["Array_Knob", "", 11.0])
    for name, (kind, label, default, *menu) in specs.items():
        if name == "Viewer3DHotkeys":
            knob = _HotkeyMenu(name, label, menu[0])
        elif kind in ("Enumeration_Knob", "EditableEnumeration_Knob"):
            knob = getattr(knobs, kind)(name, label, menu[0])
        elif kind in ("PathRemapKnob", "List_Knob"):
            knob = _ListPreference(name, label, kind)
            knob.fromScript("main #ffffff" if name == "views" else "")
        else:
            cls = getattr(knobs, kind, None)
            knob = cls(name, label) if cls else _StoredKnob(name, label, kind)
        knob.setValue(schema["uiDefaults"].get(name, default))
        fields[name] = knob

    directory = Path(os.environ["NUKE_USER_DIR"]) if os.environ.get("NUKE_USER_DIR") else Path.home() / ".nuke"
    for name, value in _ini_values(_read(directory / "uistate.ini")):
        if name not in fields:
            fields[name] = _scalar(name, value)
        _apply(fields[name], value)

    for record in _records(_read(directory / f"preferences{branch}.nk")):
        if len(record) != 2 or record[0] != "Preferences":
            continue
        for line in _records(record[1]):
            if len(line) < 2:
                continue
            key, *words = line
            if key == "addUserKnob":
                custom = _user_knob(words[0])
                if custom is not None:
                    fields.setdefault(custom.name(), custom)
            elif key in fields:
                _apply(fields[key], " ".join(words))
    return list(fields.values())
