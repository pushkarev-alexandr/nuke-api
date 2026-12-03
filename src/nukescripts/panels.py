"""Knob-based panels with an in-memory model and optional PySide6 dialog."""
from __future__ import annotations

import re

import nuke
from nuke._gui import _widgets
from nuke._panel import _picker
from nuke._tcl import split_list


class _PanelNode(nuke.PanelNode):
    def __init__(self, refresh):
        self._refresh_editor = refresh
        super().__init__()

    def _knob_changed(self, knob):
        self._refresh_editor(knob)


def PythonPanelKnobChanged(widget):
    widget.knobChangedCallback(nuke.thisKnob())


class PythonPanel:
    def __init__(self, title="", id="", scrollable=True):
        self._title = title
        self._id = id
        self._scrollable = scrollable
        self._dialog = None
        self._editors = {}
        self._node = _PanelNode(self._refresh)
        self._defaults = {"name": "", "knobChanged": ""}
        self._min_size = (0, 0)
        self._max_size = (16777215, 16777215)
        self._enabled = True
        self._tooltip = ""
        self._valid = True
        self._isModalDialog = False
        self._result = None
        self.okButton = self.cancelButton = None

    def addKnob(self, knob):
        self._node.addKnob(knob)
        self._defaults[knob.name()] = knob.toScript()
        knob.setFlag(nuke.NO_UNDO | nuke.NO_ANIMATION)
        if self._dialog is not None:
            self._add_editor(knob)

    def removeKnob(self, knob: nuke.Knob):
        if knob.node() is not self._node or knob.name() in ("name", "knobChanged"):
            raise ValueError("knob is not a user knob of this panel")
        editor = self._editors.pop(knob.name(), None)
        if editor is not None:
            row = editor[0]
            if knob in (self.okButton, self.cancelButton):
                self._buttons.removeWidget(row)
                row.deleteLater()
            else:
                self._form.removeRow(row)
        self._node.removeKnob(knob)
        del self._defaults[knob.name()]

    def knobs(self):
        return self._node.knobs()

    def writeKnobs(self, flags):
        if flags & nuke.WRITE_USER_KNOB_DEFS:
            raise NotImplementedError("Writing user knob definitions is unavailable")
        entries = []
        values = flags & (nuke.TO_SCRIPT | nuke.TO_VALUE)
        for name, knob in self.knobs().items():
            if isinstance(knob, (nuke.Script_Knob, nuke.Text_Knob)):
                continue
            if not (flags & nuke.WRITE_ALL or name == "knobChanged" or knob.getFlag(nuke.ALWAYS_SAVE)):
                continue
            value = knob.toScript()
            if flags & nuke.WRITE_NON_DEFAULT_ONLY and value == self._defaults[name]:
                continue
            if values:
                if not value or re.search(r'[\s"{}\\]', value):
                    value = '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
                entries.append(f"\n{name} {value}")
            else:
                entries.append(name)
        return ("" if values else " ").join(entries)

    def readKnobs(self, s):
        words = split_list(s)
        if len(words) % 2:
            raise ValueError("expected knob name and value")
        for key, value in zip(words[::2], words[1::2]):
            knob = self._node.knob(key)
            if knob is not None:
                knob.fromScript(value)
        return True

    def addCallback(self):
        nuke.addKnobChanged(PythonPanelKnobChanged, args=self, nodeClass="PanelNode", node=self._node)

    def removeCallback(self):
        nuke.removeKnobChanged(PythonPanelKnobChanged, args=self, nodeClass="PanelNode", node=self._node)

    def knobChanged(self, knob):
        pass

    def knobChangedCallback(self, knob):
        self.knobChanged(knob)
        if knob is self.okButton:
            self.ok()
        elif knob is self.cancelButton:
            self.cancel()

    def _add_editor(self, knob: nuke.Knob):
        w = _widgets()
        label = w.QLabel(self._dialog)
        if isinstance(knob, nuke.Script_Knob):
            field = control = w.QPushButton()
            control.clicked.connect(lambda: knob.execute())
            update = lambda: control.setText(knob.label() or knob.name())
        elif isinstance(knob, nuke.Text_Knob):
            field = control = w.QLabel()
            update = lambda: control.setText(knob.value())
        elif isinstance(knob, nuke.Boolean_Knob):
            field = control = w.QCheckBox()
            control.toggled.connect(knob.setValue)
            update = lambda: control.setChecked(knob.value())
        elif isinstance(knob, nuke.Enumeration_Knob):
            field = control = w.QComboBox()
            control.addItems([v.split("\t")[0] for v in knob.values()])
            control.currentIndexChanged.connect(knob.setValue)
            update = lambda: control.setCurrentIndex(int(knob.getValue()))
        elif isinstance(knob, nuke.Multiline_Eval_String_Knob):
            field = control = w.QPlainTextEdit()
            control.textChanged.connect(lambda: knob.setValue(control.toPlainText()))
            def update():
                if control.toPlainText() != knob.value():
                    control.setPlainText(knob.value())
        elif isinstance(knob, nuke.String_Knob):
            control = w.QLineEdit()
            field = _picker("file", control) if isinstance(knob, nuke.File_Knob) else control
            control.textChanged.connect(knob.setValue)
            update = lambda: control.setText(knob.toScript())
        else:
            field = control = w.QLineEdit()
            def commit():
                try:
                    knob.fromScript(control.text())
                except (TypeError, ValueError):
                    self._refresh(knob)
            control.editingFinished.connect(commit)
            update = lambda: control.setText(knob.toScript())
        control.setObjectName(knob.name())
        if knob in (self.okButton, self.cancelButton):
            self._buttons.addWidget(field)
        else:
            self._form.addRow(label, field)
        self._editors[knob.name()] = field, control, label, update
        self._refresh(knob)

    def _refresh(self, knob):
        editor = self._editors.get(knob.name())
        if editor is None:
            return
        field, control, label, update = editor
        blocked = control.blockSignals(True)
        try:
            update()
        finally:
            control.blockSignals(blocked)
        field.setEnabled(knob.enabled() and not knob.getFlag(nuke.READ_ONLY))
        field.setVisible(knob.visible())
        field.setToolTip(knob.tooltip())
        label.setText("" if isinstance(knob, nuke.Script_Knob) else knob.label())
        label.setVisible(knob.visible() and knob not in (self.okButton, self.cancelButton))

    def create(self):
        if self._dialog is not None:
            return
        w = _widgets()
        dialog = self._dialog = w.QDialog()
        dialog.setWindowTitle(self._title)
        dialog.setObjectName(self._id)
        dialog.setMinimumSize(*self._min_size)
        dialog.setMaximumSize(*self._max_size)
        dialog.setEnabled(self._enabled)
        dialog.setToolTip(self._tooltip)
        layout = w.QVBoxLayout(dialog)
        content = w.QWidget()
        self._form = w.QFormLayout(content)
        if self._scrollable:
            scroll = w.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(content)
            layout.addWidget(scroll)
        else:
            layout.addWidget(content)
        self._buttons = w.QHBoxLayout()
        self._buttons.addStretch()
        layout.addLayout(self._buttons)
        for name, knob in self.knobs().items():
            if name not in ("name", "knobChanged"):
                self._add_editor(knob)
        dialog.finished.connect(self._finished)

    def _finished(self, code):
        if self._isModalDialog and self._result is None:
            self._result = bool(code)
        self.removeCallback()

    def show(self):
        self.create()
        self.addCallback()
        assert self._dialog is not None
        self._dialog.show()
        self._show_panel_event()

    def _show_panel_event(self):
        knob = nuke.Knob("showPanel")
        knob._owner = self._node
        self._node._notify_changed(knob)

    def hide(self):
        if self._dialog is not None:
            self._dialog.hide()

    def close(self):
        if self._dialog is not None:
            self._dialog.close()

    def destroy(self):
        self.removeCallback()
        if self._dialog is not None:
            self._dialog.close()
            self._dialog.deleteLater()
            self._dialog = None
            self._editors.clear()
        self._valid = False

    def showModal(self, defaultKnobText=""):
        self.create()
        self.addCallback()
        editor = self._editors.get(defaultKnobText)
        if editor is not None and isinstance(editor[1], _widgets().QPushButton):
            editor[1].setDefault(True)
        try:
            self._show_panel_event()
            if self._result is None or not self._isModalDialog:
                assert self._dialog is not None
                self._dialog.exec()
        finally:
            self.removeCallback()

    def showModalDialog(self, defaultKnobText=""):
        if self.okButton is None:
            self.okButton = nuke.Script_Knob("OK")
            self.cancelButton = nuke.Script_Knob("Cancel")
            self.addKnob(self.okButton)
            self.addKnob(self.cancelButton)
        self._result = None
        self._isModalDialog = True
        try:
            self.showModal(defaultKnobText or self.okButton.name())
            return self._result
        finally:
            self._isModalDialog = False

    def finishModalDialog(self, result):
        self._result = result
        if self._dialog is not None:
            self._dialog.done(int(bool(result)))

    def ok(self):
        self.finishModalDialog(True)

    def cancel(self):
        self.finishModalDialog(False)

    def accept(self):
        if self._isModalDialog:
            self.ok()

    def reject(self):
        if self._isModalDialog:
            self.cancel()

    def addToPane(self, pane=None):
        self.create()
        if pane is not None:
            pane.add(self)
        self.addCallback()
        return self

    def isValid(self):
        return self._valid

    def setVisible(self, visible):
        if visible:
            self.show()
        else:
            self.hide()

    def setMinimumSize(self, width, height):
        self._min_size = width, height
        if self._dialog is not None:
            self._dialog.setMinimumSize(width, height)

    def setMaximumSize(self, width, height):
        self._max_size = width, height
        if self._dialog is not None:
            self._dialog.setMaximumSize(width, height)

    def width(self):
        return self._dialog.width() if self._dialog is not None else max(self._min_size[0], min(640, self._max_size[0]))

    def height(self):
        return self._dialog.height() if self._dialog is not None else max(self._min_size[1], min(480, self._max_size[1]))

    def setEnabled(self, enabled):
        self._enabled = bool(enabled)
        if self._dialog is not None:
            self._dialog.setEnabled(self._enabled)

    def isEnabled(self):
        return self._enabled

    def setTooltip(self, text):
        self._tooltip = text
        if self._dialog is not None:
            self._dialog.setToolTip(text)

    def tooltip(self):
        return self._tooltip
