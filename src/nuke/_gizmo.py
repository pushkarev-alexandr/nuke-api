"""Gizmo interfaces loaded on demand, without constructing the internal DAG."""
from __future__ import annotations

from . import _runtime
from ._graph import Group, Node, _next_name
from ._knobs import Obsolete_Knob
from ._nk import _records
from ._plugins import gizmo_path
from ._script import _configure
from ._tcl import split_list


class _ExternalGroup(Group):
    _input_count: int

    def minInputs(self) -> int:
        # Group.maxInputs() delegates to minInputs(). No internal Input nodes exist.
        return self._input_count

    def _image_input(self) -> Node | None:
        return self.input(0)


class Gizmo(_ExternalGroup):
    def _init_knobs(self, node_class: str, name: str) -> None:
        self._add_knobs(_runtime.knobs["Group"], name)
        self._attach_knob(Obsolete_Knob("gizmo_file"))


def load_gizmo(node_class: str, parent: Group) -> Group:
    path = gizmo_path(node_class)
    if path is None:
        raise RuntimeError(f"{node_class}: Unknown command")
    try:
        records = _records(path.read_text(encoding="utf-8-sig"), script=True)
        for command, *args in records:
            if command not in ("Gizmo", "Group"):
                continue
            if len(args) != 1:
                raise RuntimeError(f"Invalid {command} header")
            # Some .gizmo files are saved groups and keep the Group class.
            if command == "Group":
                node = _ExternalGroup("Group", _next_name("Group", parent))
            else:
                node = Gizmo(node_class, _next_name(node_class, parent))
            node._parent = parent
            node._callbacks_enabled = False
            node._input_count, _ = _configure(node, split_list(args[0]), gizmo=True)
            node._callbacks_enabled = True
            return node
        raise RuntimeError("Missing Gizmo or Group header")
    except (OSError, ValueError, RuntimeError) as exc:
        raise RuntimeError(f"{path}: {exc}") from exc
