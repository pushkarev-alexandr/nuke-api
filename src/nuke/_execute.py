"""Dry-run execution of a Write in the in-memory graph."""
import operator
from collections.abc import Iterable, Sequence
from itertools import chain
from typing import overload

from ._filename import REPLACE, _filename_at
from ._graph import Node, root, toNode, views as project_views
from ._ranges import FrameRanges


@overload
def execute(nameOrNode: Node | str, start: int | None = None, end: int | None = None,
            incr: int = 1, views: Sequence[str] | None = None,
            continueOnError: bool = False) -> None: ...


@overload
def execute(nameOrNode: Node | str, ranges: FrameRanges, views: Sequence[str] | None = None,
            continueOnError: bool = False) -> None: ...


def execute(nameOrNode: Node | str, *args, **kwargs) -> None:
    """Evaluate Write destinations for an inclusive frame range without writing media."""
    node = toNode(nameOrNode) if isinstance(nameOrNode, str) else nameOrNode
    if node is None and isinstance(nameOrNode, str):
        raise RuntimeError(f'Nothing is named "{nameOrNode}"')
    if not isinstance(node, Node):
        raise TypeError("First argument must be a node or a node name string.")
    if node.Class() != "Write" or node["disable"].value():
        raise RuntimeError(f"{node.name()} cannot be executed")

    if "ranges" in kwargs or (args and isinstance(args[0], FrameRanges)):
        _execute_ranges(node, *args, **kwargs)
    else:
        _execute_interval(node, *args, **kwargs)


def _execute_ranges(node: Node, ranges: FrameRanges, views: Sequence[str] | None = None,
                    continueOnError: bool = False) -> None:
    if not isinstance(ranges, FrameRanges):
        raise TypeError("expected FrameRanges")
    if not ranges.size():
        raise RuntimeError("Empty frame range")
    _execute_frames(node, chain.from_iterable(ranges), views, continueOnError)


def _execute_interval(node: Node, start: int | None = None, end: int | None = None,
                      incr: int = 1, views: Sequence[str] | None = None,
                      continueOnError: bool = False) -> None:
    first = root().firstFrame() if start is None else operator.index(start)
    last = root().lastFrame() if end is None else operator.index(end)
    step = operator.index(incr)
    if step == 0 or (last - first) * step < 0:
        suffix = "" if step == 1 else f"x{step}"
        raise ValueError(f"Frame range not valid {first}-{last}{suffix}")
    frames = range(first, last + (1 if step > 0 else -1), step)
    _execute_frames(node, frames, views, continueOnError)


def _execute_frames(node: Node, frames: Iterable[int], views: Sequence[str] | None,
                    continueOnError: bool) -> None:
    active_views = project_views()
    if views is not None:
        if isinstance(views, str) or not all(isinstance(view, str) for view in views):
            raise TypeError("expecting a sequence of views")
        active_views = [view for view in active_views if view in views]

    attempted = False
    last_error = None
    for current in frames:
        if node["use_limit"].value() and not node["first"].value() <= current <= node["last"].value():
            continue
        for view in active_views:
            attempted = True
            try:
                path = _filename_at(node, REPLACE, current, view)
                if not path:
                    raise RuntimeError("You must specify a file name to write to.")
                if node.input(0) is None:
                    raise RuntimeError(f"{node.name()}: {path}: Write requires an input connection")
            except RuntimeError as exc:
                if not continueOnError:
                    raise
                last_error = exc
    if last_error is not None:
        raise last_error
    if not attempted:
        raise RuntimeError(f"{node.name()} was disabled for all the frames")
