"""Knob-based panels with an in-memory model and optional PySide6 dialog."""
from __future__ import annotations

import re

import nuke
from nuke._gui import _widgets
from nuke._panel import _picker
from nuke._tcl import split_list


def _editor(knob, refresh):
    w = _widgets()
    if isinstance(knob, nuke.Script_Knob):
        field = control = w.QPushButton()
        control.clicked.connect(lambda: knob.execute())
        update = lambda: control.setText(knob.label() or knob.name())
    elif isinstance(knob, nuke.Text_Knob):
        field = control = w.QLabel()
        update = lambda: control.setText(knob.value())
    elif isinstance(knob, (nuke.Int_Knob, nuke.Double_Knob)):
        from PySide6.QtCore import Qt
        field = w.QWidget()
        row = w.QHBoxLayout(field)
        row.setContentsMargins(0, 0, 0, 0)
        control = w.QLineEdit()
        slider = w.QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 1000)
        row.addWidget(control)
        row.addWidget(slider)
        def commit_number():
            try:
                number = int if isinstance(knob, nuke.Int_Knob) else float
                knob.setValue(number(control.text()))
            except ValueError:
                refresh()
        control.editingFinished.connect(commit_number)
        def slide(position):
            value = knob.minimum() + (knob.maximum() - knob.minimum()) * position / 1000
            knob.setValue(round(value) if isinstance(knob, nuke.Int_Knob) else value)
        slider.valueChanged.connect(slide)
        def update():
            import math
            value = knob.value()
            control.setText(format(value, ".10g"))
            span = knob.maximum() - knob.minimum()
            fraction = (value - knob.minimum()) / span if span else 0
            slider.setEnabled(bool(span) and math.isfinite(fraction))
            blocked = slider.blockSignals(True)
            try:
                slider.setValue(round(1000 * max(0, min(1, fraction))))
            finally:
                slider.blockSignals(blocked)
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
                refresh()
        control.editingFinished.connect(commit)
        update = lambda: control.setText(knob.toScript())
    control.setObjectName(knob.name())
    return field, control, update


def _make_widget(knob):
    def refresh():
        blocked = control.blockSignals(True)
        try:
            update()
        finally:
            control.blockSignals(blocked)
        field.setEnabled(knob.enabled() and not knob.getFlag(nuke.READ_ONLY))
        field.setToolTip(knob.tooltip())
        control.setObjectName(knob.name())

    field, control, update = _editor(knob, refresh)
    refresh()
    knob._widget_updates.append(refresh)
    field.destroyed.connect(lambda: knob._widget_updates.remove(refresh))
    return field


class _PanelNode(nuke.PanelNode):
    def __init__(self, refresh, rename):
        self._rename_editor = rename
        self._refresh_editor = refresh
        super().__init__()

    def _rename_knob(self, knob, name):
        super()._rename_knob(knob, name)
        self._rename_editor(knob.name(), name)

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
        self._node = _PanelNode(self._refresh, self._rename_editor)
        self._defaults = {"name": "", "knobChanged": ""}
        self._min_size = (0, 0)
        self._max_size = (16777215, 16777215)
        self._enabled = True
        self._tooltip = ""
        self._valid = True
        self._isModalDialog = False
        self._result = None
        self.okButton = self.cancelButton = None

    def _rename_editor(self, old, name):
        self._defaults[name] = self._defaults.pop(old)
        if old in self._editors:
            self._editors[name] = self._editors.pop(old)
            self._editors[name][1].setObjectName(name)
        if old in getattr(self, "_sections", {}):
            self._sections[name] = self._sections.pop(old)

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
                row.parentWidget().layout().removeRow(row)
        self._node.removeKnob(knob)
        del self._defaults[knob.name()]
        if isinstance(knob, nuke.Tab_Knob) and self._dialog is not None:
            self._rebuild_content()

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
        if isinstance(knob, nuke.Tab_Knob):
            self._add_section(knob)
            return
        label = w.QLabel(self._dialog)
        field, control, update = _editor(knob, lambda: self._refresh(knob))
        if knob in (self.okButton, self.cancelButton):
            self._buttons.addWidget(field)
        else:
            self._form.addRow(label, field)
        self._editors[knob.name()] = field, control, label, update
        self._refresh(knob)

    def _reset_forms(self):
        self._form = self._base_form
        self._groups = []
        self._tabs = None
        self._sections = {}

    def _add_section(self, knob):
        w = _widgets()
        mode = knob._tab_mode
        if mode == nuke.TABENDGROUP:
            if self._groups:
                self._form = self._groups.pop()
            return
        page = w.QWidget()
        form = w.QFormLayout(page)
        if mode in (nuke.TABBEGINGROUP, nuke.TABBEGINCLOSEDGROUP):
            button = w.QToolButton()
            button.setCheckable(True)
            button.toggled.connect(knob.setValue)
            self._form.addRow(button)
            self._form.addRow(page)
            self._groups.append(self._form)
            self._sections[knob.name()] = page, button
        else:
            self._groups.clear()
            if self._tabs is None:
                self._tabs = w.QTabWidget()
                self._base_form.addRow(self._tabs)
            self._tabs.addTab(page, knob.label() or knob.name())
            self._sections[knob.name()] = page, self._tabs
        self._form = form
        self._refresh(knob)

    def _rebuild_content(self):
        while self._base_form.rowCount():
            self._base_form.removeRow(0)
        self._reset_forms()
        for name, knob in self.knobs().items():
            if name in ("name", "knobChanged") or knob in (self.okButton, self.cancelButton):
                continue
            self._editors.pop(name, None)
            self._add_editor(knob)

    def _refresh(self, knob):
        if isinstance(knob, nuke.Tab_Knob):
            section = getattr(self, "_sections", {}).get(knob.name())
            if section is None:
                return
            page, header = section
            title = knob.label() or knob.name()
            if isinstance(header, _widgets().QTabWidget):
                index = header.indexOf(page)
                header.setTabText(index, title)
                header.setTabVisible(index, knob.visible())
                header.setTabEnabled(index, knob.enabled())
                header.setTabToolTip(index, knob.tooltip())
            else:
                header.setText(title)
                header.setChecked(knob.value())
                header.setVisible(knob.visible())
                header.setEnabled(knob.enabled())
                header.setToolTip(knob.tooltip())
                page.setEnabled(knob.enabled())
                page.setVisible(knob.visible() and knob.value())
            return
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
        self._base_form = w.QFormLayout(content)
        self._reset_forms()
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
            self._sections.clear()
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
