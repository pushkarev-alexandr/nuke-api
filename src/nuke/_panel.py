"""Simple, modal panels for Nuke scripts."""
from __future__ import annotations

import __main__
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from operator import index
from typing import TYPE_CHECKING

from ._gui import _widgets
from ._tcl import split_list, tcl

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLineEdit, QWidget


@dataclass
class _Field:
    name: str
    kind: str
    text: str
    choice: str | None = None


class Panel:
    def __init__(self, title: str, width: int = 0, /) -> None:
        self._fields: list[_Field] = []
        self._buttons: list[str] = []
        self.setTitle(title)
        self.setWidth(width)

    def title(self) -> str:
        return self._title

    def setTitle(self, val: str, /) -> bool:
        if not isinstance(val, str):
            raise TypeError("panel title must be a string")
        self._title = val
        return True

    def width(self) -> int:
        return self._width

    def setWidth(self, val: int, /) -> bool:
        self._width = index(val)
        return True

    def clear(self) -> None:
        self._fields.clear()
        self._buttons.clear()
        self._title = ""
        self._width = 0

    def _add(self, kind: str, name: str, value: object) -> bool:
        if not isinstance(name, str):
            raise TypeError("field name must be a string")
        self._fields.append(_Field(name, kind, str(value)))
        return True

    def addSingleLineInput(self, name: str, value: object, /) -> bool:
        return self._add("text", name, value)

    def addMultilineTextInput(self, name: str, value: object, /) -> bool:
        return self._add("multiline", name, value)

    def addNotepad(self, name: str, value: object, /) -> bool:
        return self._add("notepad", name, value)

    def addPasswordInput(self, name: str, value: object, /) -> bool:
        return self._add("password", name, value)

    def addFilenameSearch(self, name: str, value: object, /) -> bool:
        return self._add("file", name, value)

    def addClipnameSearch(self, name: str, value: object, /) -> bool:
        return self._add("clip", name, value)

    def addBooleanCheckBox(self, name: str, value: object, /) -> bool:
        return self._add("boolean", name, value)

    def addEnumerationPulldown(self, name: str, value: object, /) -> bool:
        return self._add("enum", name, value)

    def addExpressionInput(self, name: str, value: object, /) -> bool:
        return self._add("expression", name, value)

    def addTextFontPulldown(self, name: str, value: object, /) -> bool:
        return self._add("font", name, value)

    def addRGBColorChip(self, name: str, value: object, /) -> bool:
        return self._add("color", name, value)

    def addScriptCommand(self, name: str, value: object, /) -> bool:
        return self._add("script", name, value)

    def addButton(self, name: str, /) -> bool:
        if not isinstance(name, str):
            raise TypeError("button name must be a string")
        self._buttons.append(name)
        return True

    def _field(self, name: str) -> _Field | None:
        if not isinstance(name, str):
            raise TypeError("field name must be a string")
        return next((field for field in self._fields if field.name == name), None)

    def value(self, name: str, /) -> str | bool | float | int | None:
        field = self._field(name)
        if field is None:
            return None
        if field.kind == "boolean":
            return field.text == "1"
        if field.kind == "enum":
            return field.choice
        if field.kind == "expression":
            try:
                return float(field.text)
            except ValueError:
                raise TypeError("cannot convert to float") from None
        if field.kind == "color":
            try:
                return int(field.text, 0)
            except ValueError:
                raise TypeError("cannot convert to int") from None
        return field.text

    def execute(self, name: str, /) -> str | None:
        field = self._field(name)
        if field is None:
            return None
        if field.kind != "script":
            raise TypeError("cannot execute")
        if field.text.strip():
            import nuke

            namespace = __main__.__dict__
            namespace.setdefault("nuke", nuke)
            try:
                result = eval(field.text, namespace)
                if result is not None:
                    print(result)
            except Exception:
                traceback.print_exc()
        return None

    def show(self) -> int:
        widgets = _widgets()
        parent = widgets.QApplication.activeWindow()
        dialog = widgets.QDialog(parent if parent is not None and parent.isVisible() else None)
        dialog.setWindowTitle(self.title())
        layout = widgets.QVBoxLayout(dialog)
        form = widgets.QFormLayout()
        layout.addLayout(form)

        editors = []
        for field in self._fields:
            widget, read = _editor(field)
            widget.setObjectName(field.name)
            form.addRow(field.name, widget)
            editors.append((field, read))

        buttons = widgets.QHBoxLayout()
        buttons.addStretch()
        layout.addLayout(buttons)
        if self._buttons:
            choices = list(enumerate(self._buttons))
            default_code = len(self._buttons) - 1
        else:
            choices = [(1, "OK"), (0, "Cancel")]
            default_code = 1
        for code, label in choices:
            button = widgets.QPushButton(label)
            button.clicked.connect(lambda checked=False, code=code: dialog.done(code))
            button.setDefault(code == default_code)
            buttons.addWidget(button)

        if self.width() > 0:
            dialog.resize(self.width(), dialog.sizeHint().height())
        try:
            result = dialog.exec()
            if result:
                for field, read in editors:
                    if field.kind == "enum":
                        field.choice = read()
                    else:
                        field.text = read() or ""
            return result
        finally:
            dialog.deleteLater()


def _editor(field: _Field) -> tuple[QWidget, Callable[[], str | None]]:
    widgets = _widgets()
    if field.kind == "boolean":
        checkbox = widgets.QCheckBox()
        checkbox.setChecked(field.text == "1")
        return checkbox, lambda: str(int(checkbox.isChecked()))
    if field.kind == "enum":
        menu = widgets.QComboBox()
        menu.addItems(split_list(field.text))
        if field.choice is not None:
            menu.setCurrentText(field.choice)
        return menu, lambda: menu.currentText() if menu.currentIndex() >= 0 else None
    if field.kind in {"multiline", "notepad"}:
        text = widgets.QPlainTextEdit(field.text)
        if field.kind == "multiline":
            text.setFixedHeight(text.fontMetrics().lineSpacing() * 4)
        return text, text.toPlainText

    line = widgets.QLineEdit(field.text)
    if field.kind == "password":
        line.setEchoMode(widgets.QLineEdit.EchoMode.Password)
    if field.kind == "expression":
        def expression_value() -> str:
            try:
                return tcl("expr", line.text()) or line.text()
            except RuntimeError:
                return line.text()

        return line, expression_value
    if field.kind in {"file", "clip", "color", "font"}:
        return _picker(field.kind, line), line.text
    return line, line.text


def _picker(kind: str, line: QLineEdit) -> QWidget:
    widgets = _widgets()
    from PySide6.QtGui import QColor, QFont

    control = widgets.QWidget()
    row = widgets.QHBoxLayout(control)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(line)
    button = widgets.QPushButton("…")
    button.setAutoDefault(False)
    row.addWidget(button)

    def browse() -> None:
        if kind in {"file", "clip"}:
            path, _ = widgets.QFileDialog.getOpenFileName(control, "Open", line.text())
            if path:
                line.setText(path)
        elif kind == "color":
            try:
                rgba = int(line.text(), 0) & 0xFFFFFFFF
            except ValueError:
                rgba = 0x000000FF
            color = QColor(rgba >> 24, (rgba >> 16) & 255, (rgba >> 8) & 255)
            chosen = widgets.QColorDialog.getColor(color, control)
            if chosen.isValid():
                line.setText(hex(((chosen.rgb() & 0xFFFFFF) << 8) | 255))
        else:
            accepted, font = widgets.QFontDialog.getFont(QFont(line.text()), control)
            if accepted:
                line.setText(font.family())

    button.clicked.connect(browse)
    return control
