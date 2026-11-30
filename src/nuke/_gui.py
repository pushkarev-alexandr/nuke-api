"""Qt ownership stays with the caller when an application already exists."""
from __future__ import annotations

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

_app: QApplication | None = None


def application() -> QApplication:
    global _app
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        raise ImportError("GUI mode requires the nuke-api[gui] extra (PySide6)") from exc
    current = QApplication.instance()
    if current is None:
        _app = QApplication([])
    elif isinstance(current, QApplication):
        _app = current
    else:
        raise RuntimeError("GUI mode requires QApplication, but a QCoreApplication already exists")
    return _app


def _widgets():
    from ._runtime import gui, major
    if not gui:
        raise RuntimeError("This dialog requires NUKE_API_MODE=GUI")
    if major < 16:
        raise NotImplementedError("Qt dialogs for the Nuke 15 / PySide2 profile are unavailable")
    from PySide6 import QtWidgets
    return QtWidgets


def message(prompt: str) -> None:
    from ._runtime import gui
    if gui:
        _widgets().QMessageBox.information(None, "Nuke", prompt)
    else:
        print(prompt)


def ask(prompt: str) -> bool:
    box = _widgets().QMessageBox
    return box.question(None, "Nuke", prompt) == box.StandardButton.Yes


def getInput(prompt: str, default: str = "") -> str | None:
    text, accepted = _widgets().QInputDialog.getText(None, "Nuke", prompt, text=default)
    return text if accepted else None
