"""Constructors that leave existing selection and connections alone."""
from typing import Any

from ._graph import Node, _make_node


def Read(**knobs: Any) -> Node:
    return _make_node("Read", **knobs)


def Blur(**knobs: Any) -> Node:
    return _make_node("Blur", **knobs)


def Write(**knobs: Any) -> Node:
    return _make_node("Write", **knobs)
