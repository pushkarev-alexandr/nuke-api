"""Application-owned menus for offline GUI scripts."""
from __future__ import annotations

import __main__
import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Literal, overload

from . import _runtime
from ._plugins import icon_path

if TYPE_CHECKING:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu

Command = str | Callable[[], object]
_DEFAULT = object()


class MenuItem:
    def __init__(self, action: QAction, name: str):
        self._action = action
        self._name = name
        self._icon = ""
        self._command: Command | None = None

    def name(self) -> str:
        return self._name

    def action(self) -> QAction:
        return self._action

    def icon(self) -> str:
        return self._icon

    def setIcon(self, icon: str) -> None:
        from PySide6.QtGui import QIcon
        self._icon = icon
        self._action.setIcon(QIcon(icon_path(icon)))

    def shortcut(self) -> str:
        from PySide6.QtGui import QKeySequence
        return self._action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)

    def setShortcut(self, keySequence: str) -> None:
        from PySide6.QtGui import QKeySequence
        self._action.setShortcut(QKeySequence.fromString(keySequence, QKeySequence.SequenceFormat.PortableText))

    def setVisible(self, visible: bool) -> None:
        self._action.setVisible(visible)

    def setEnabled(self, enabled: bool, recursive: bool = False) -> None:
        self._action.setEnabled(enabled)
        if recursive and isinstance(self, Menu):
            for item in self.items():
                item.setEnabled(enabled, True)

    def script(self) -> str:
        if self._command is None:
            raise RuntimeError("item is not a script command")
        return self._command if isinstance(self._command, str) else ""

    def setScript(self, script: str) -> None:
        if self._command is None:
            raise RuntimeError("item is not a script command")
        self._command = script

    def invoke(self) -> None:
        if callable(self._command):
            self._command()
        elif isinstance(self._command, str):
            import nuke
            import nukescripts
            namespace = __main__.__dict__
            namespace.setdefault("nuke", nuke)
            namespace.setdefault("nukescripts", nukescripts)
            exec(self._command, namespace)
        elif not isinstance(self, Menu) and not self._action.isSeparator():
            # An action supplied by the caller owns its triggered connections.
            self._action.trigger()


class _MenuContainer:
    _widget: QMenu
    _items: list[MenuItem]
    _name: str

    def name(self) -> str:
        return self._name

    def items(self) -> list[MenuItem]:
        return self._items.copy()

    def findItem(self, name: str) -> MenuItem | None:
        first, sep, rest = name.replace("\\", "/").partition("/")
        first = first.replace("&", "")
        for item in self._items:
            if item.name().replace("&", "") == first:
                if not sep:
                    return item
                if isinstance(item, Menu):
                    return item.findItem(rest)
        return None

    menu = findItem

    def _insert(self, item: MenuItem, index: int) -> None:
        if 0 <= index < len(self._items):
            self._widget.insertAction(self._items[index].action(), item.action())
            self._items.insert(index, item)
        else:
            self._widget.addAction(item.action())
            self._items.append(item)

    def _parent(self, path: str) -> tuple[_MenuContainer, str]:
        parent: _MenuContainer = self
        *parts, name = path.replace("\\", "/").split("/")
        for part in parts:
            parent = parent.addMenu(part)
        return parent, name

    def addMenu(self, name: str, icon: str = "", tooltip: str = "",
                index: int = -1, tag: int = 0) -> Menu:
        parent, leaf = self._parent(name)
        existing = parent.findItem(leaf)
        if isinstance(existing, Menu):
            return existing
        if existing is not None:
            raise ValueError(f"{leaf!r} is already a command")
        item = Menu(leaf)
        if icon:
            item.setIcon(icon)
        if tooltip:
            item.action().setToolTip(tooltip)
        parent._insert(item, index)
        return item

    def addAction(self, action: QAction) -> bool:
        from PySide6.QtGui import QAction
        if not isinstance(action, QAction):
            raise TypeError("expected a QAction")
        self._insert(MenuItem(action, action.text()), -1)
        return True

    def updateMenuItems(self) -> None:
        # Qt already propagates changes to attached actions synchronously.
        self._widget.update()

    def addCommand(self, name: str, command: Command | object = _DEFAULT, shortcut: str = "",
                   icon: str | None = None, tooltip: str = "", index: int = -1,
                   readonly: bool = False, shortcutContext: int = 0, tag: int = 0,
                   tagTarget: int = 0, nodeClass: str = "") -> MenuItem:
        if command is _DEFAULT:
            command = f"nuke.createNode({json.dumps(name)})"
        if not isinstance(command, str) and not callable(command):
            raise RuntimeError("menu item command must be a string or a callable")
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QAction
        parent, leaf = self._parent(name)
        item = parent.findItem(leaf)
        if isinstance(item, Menu):
            raise ValueError(f"{leaf!r} is already a menu")
        if item is None:
            item = MenuItem(QAction(leaf, parent._widget), leaf)
            item.action().triggered.connect(item.invoke)
            parent._insert(item, index)
        item._command = command
        item.setShortcut(shortcut)
        contexts = (Qt.ShortcutContext.WindowShortcut, Qt.ShortcutContext.ApplicationShortcut,
                    Qt.ShortcutContext.WidgetWithChildrenShortcut)
        item.action().setShortcutContext(contexts[shortcutContext])
        item.setIcon(name + ".png" if icon is None else icon)
        item.action().setToolTip(tooltip)
        return item

    def addSeparator(self, index: int = -1) -> MenuItem:
        from PySide6.QtGui import QAction
        item = MenuItem(QAction(self._widget), "")
        item.action().setSeparator(True)
        self._insert(item, index)
        return item

    def removeItem(self, name: str) -> bool:
        first, sep, rest = name.replace("\\", "/").partition("/")
        item = self.findItem(first)
        if sep:
            return isinstance(item, Menu) and item.removeItem(rest)
        if item is None:
            return False
        self._widget.removeAction(item.action())
        self._items.remove(item)
        return True

    def clearMenu(self, name: str = "") -> bool:
        for item in self._items:
            self._widget.removeAction(item.action())
        self._items.clear()
        return True


class Menu(MenuItem, _MenuContainer):
    def __init__(self, name: str):
        from PySide6.QtWidgets import QMenu
        self._widget = QMenu(name)
        super().__init__(self._widget.menuAction(), name)
        self._items = []


class MenuBar(_MenuContainer):
    def __init__(self, *args: object, **kwargs: object):
        raise TypeError("cannot create 'MenuBar' instances")


class ToolBar(_MenuContainer):
    def __init__(self, name: str, /):
        if menu(name) is not None:
            raise RuntimeError("a ToolBar or menu with this name already exists, "
                               "can't create another one (use toolbar() to create or retrieve)")
        root = toolbar(name)
        self._name = name
        self._widget = root._widget
        self._items = root._items


# In hotkeys() display order, independent of which menu was accessed first.
_sections = {
    "Nuke": ("File", "Edit", "Workspace", "Viewer", "Render", "Cache", "Help"),
    "Properties": (), "Animation": ("File", "Edit", "Predefined"),
    "Viewer": (), "Node Graph": (), "Pane": (), "Axis": ("File", "Snap"),
    "Nodes": ("Image", "Draw", "Time", "Channel", "Color", "Filter", "Keyer", "Merge",
              "Transform", "3D", "Deep", "Views", "MetaData", "ToolSets", "Other"),
}
# Standard toolbar entries whose offline action is a simple node creation.
_node_commands = {
    "Image": (("Write", "W"), ("Constant", "")),
    "Channel": (("Copy", "K"),),
    "Color": (("Grade", "G"),),
    "Filter": (("Blur", "B"),),
    "Merge": (("Merge", "M"), ("Switch", ""), ("Premult", ""), ("Unpremult", "")),
    "Transform": (("Transform", "T"), ("Crop", "")),
    "Other": (("Dot", "."), ("Input", ""), ("Output", ""), ("NoOp", "")),
}
_menus: dict[str, Menu] = {}


def menu(name: str) -> Menu | None:
    return toolbar(name, create=False)


@overload
def toolbar(name: str, create: Literal[True] = True) -> Menu: ...


@overload
def toolbar(name: str, create: bool) -> Menu | None: ...


def toolbar(name: str, create: bool = True) -> Menu | None:
    if not _runtime.gui:
        raise RuntimeError("not in GUI mode")
    if not isinstance(name, str):
        raise TypeError("expected a string for the menu name")
    if not isinstance(create, bool):
        raise TypeError(f"toolbar() argument 2 must be bool, not {type(create).__name__}")
    if not create and name not in _sections:
        return _menus.get(name)
    if _runtime.major < 16:
        raise NotImplementedError("Qt menus for the Nuke 15 / PySide2 profile are unavailable")
    if name not in _menus:
        root = Menu(name)
        for section in _sections.get(name, ()):
            submenu = root.addMenu(section)
            if name == "Nodes":
                for label, shortcut in _node_commands.get(section, ()):
                    node_class = "Merge2" if label == "Merge" else label
                    submenu.addCommand(label, f'nuke.createNode("{node_class}")', shortcut)
        _menus[name] = root
    return _menus[name]


def hotkeys() -> str:
    """Format the current built-in menu trees in Nuke's display order."""
    lines: list[str] = []

    def append(item: MenuItem, indent: str) -> None:
        shortcut = item.shortcut()
        label = item.name().replace("&", "")
        lines.append(indent + label + ("\t" + shortcut if shortcut else ""))
        if isinstance(item, Menu) and item._items:
            for child in item._items:
                append(child, indent + "    ")
            lines.append("")

    for name in _sections:
        append(toolbar(name), " ")
    return "\n".join(lines) + "\n"
