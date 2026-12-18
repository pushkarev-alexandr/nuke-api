"""Constructors that leave existing selection and connections alone."""
from typing import Any, cast

from ._graph import Node, _make_node
from ._graph import Group as _Group
from ._plugins import gizmo_path as _gizmo_path


def __getattr__(name: str):
    if name.startswith("__") or _gizmo_path(name) is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    def factory(**knobs: Any) -> Node:
        return _make_node(name, **knobs)

    return factory


def Read(**knobs: Any) -> Node:
    return _make_node("Read", **knobs)


def Blur(**knobs: Any) -> Node:
    return _make_node("Blur", **knobs)


def Write(**knobs: Any) -> Node:
    return _make_node("Write", **knobs)


def Reformat(**knobs: Any) -> Node:
    return _make_node("Reformat", **knobs)


def Merge2(**knobs: Any) -> Node:
    return _make_node("Merge2", **knobs)


def Switch(**knobs: Any) -> Node:
    return _make_node("Switch", **knobs)


def Dot(**knobs: Any) -> Node:
    return _make_node("Dot", **knobs)


def NoOp(**knobs: Any) -> Node:
    return _make_node("NoOp", **knobs)


def Constant(**knobs: Any) -> Node:
    return _make_node("Constant", **knobs)


def Transform(**knobs: Any) -> Node:
    return _make_node("Transform", **knobs)


def Crop(**knobs: Any) -> Node:
    return _make_node("Crop", **knobs)


def Grade(**knobs: Any) -> Node:
    return _make_node("Grade", **knobs)


def Shuffle2(**knobs: Any) -> Node:
    return _make_node("Shuffle2", **knobs)


def Copy(**knobs: Any) -> Node:
    return _make_node("Copy", **knobs)


def Premult(**knobs: Any) -> Node:
    return _make_node("Premult", **knobs)


def Unpremult(**knobs: Any) -> Node:
    return _make_node("Unpremult", **knobs)


def Group(**knobs: Any) -> _Group:
    return cast(_Group, _make_node("Group", **knobs))


def Input(**knobs: Any) -> Node:
    return _make_node("Input", **knobs)


def Output(**knobs: Any) -> Node:
    return _make_node("Output", **knobs)


def Viewer(**knobs: Any) -> Node:
    return _make_node("Viewer", **knobs)
