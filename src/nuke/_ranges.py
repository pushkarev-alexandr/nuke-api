"""Nuke's inclusive frame ranges and ordered collections of ranges."""
from __future__ import annotations

import operator
import re
from collections.abc import Iterator
from copy import copy


class FrameRange:
    def __init__(self, *args):
        if not args:
            self._set(0, 0, 1)
        elif len(args) == 1 and isinstance(args[0], str):
            text = args[0]
            match = re.fullmatch(r"([+-]?[0-9]+)(?:-([+-]?[0-9]+)(?:x([+-]?[0-9]+))?)?", text)
            if match:
                first = int(match[1])
                last = int(match[2] or first)
                step = int(match[3]) if match[3] else (1 if last >= first else -1)
                if step and (last - first) * step >= 0:
                    self._set(first, last, step)
                    return
            raise ValueError(f"Frame Range parsing error ({text})")
        elif len(args) == 3:
            self._set(*map(operator.index, args))
        else:
            raise TypeError("expected a range string or three integers")

    def _set(self, first: int, last: int, step: int) -> None:
        if not step or (last - first) * step < 0:
            suffix = "" if step == 1 else f"x{step}"
            raise ValueError(f"Frame Range invalid ({first}-{last}{suffix})")
        self._last = last
        self._frames = range(first, last + (1 if step > 0 else -1), step)

    def __iter__(self) -> Iterator[int]:
        return iter(self._frames)

    def __str__(self) -> str:
        step = self.increment()
        suffix = "" if step == 1 else f"x{step}"
        return f"{self.first()}-{self.last()}{suffix}"

    def first(self) -> int:
        return self._frames.start

    def last(self) -> int:
        return self._last

    def increment(self) -> int:
        return self._frames.step

    def stepFrame(self) -> int:
        return abs(self.increment())

    def frames(self) -> int:
        return len(self._frames)

    def minFrame(self) -> int:
        return min(self.first(), self._frames[-1])

    def maxFrame(self) -> int:
        return max(self.first(), self._frames[-1])

    def setFirst(self, value: int) -> None:
        self._set(operator.index(value), self.last(), self.increment())

    def setLast(self, value: int) -> None:
        self._set(self.first(), operator.index(value), self.increment())

    def setIncrement(self, value: int) -> None:
        self._set(self.first(), self.last(), operator.index(value))

    def getFrame(self, index: int) -> int:
        if index < 0:
            raise IndexError(index)
        return self._frames[index]

    def isInRange(self, frame: int) -> bool:
        return operator.index(frame) in self._frames


def _group_frames(frames: list[int]) -> Iterator[FrameRange]:
    """Group consecutive entries with equal nonzero spacing, preserving order."""
    i = 0
    while i < len(frames):
        first = frames[i]
        step = frames[i + 1] - first if i + 1 < len(frames) else 0
        if step:
            while i + 1 < len(frames) and frames[i + 1] - frames[i] == step:
                i += 1
        yield FrameRange(first, frames[i], step or 1)
        i += 1


def _parse_ranges(text: str) -> list[FrameRange]:
    try:
        return [FrameRange(word) for word in text.split(" ") if word]
    except ValueError:
        raise RuntimeError(f"Frame Ranges parsing error ({text})") from None


class FrameRanges:
    def __init__(self, ranges: str | list = ""):
        self._ranges: list[FrameRange] = []
        self.add(ranges)

    def __str__(self) -> str:
        return " ".join(map(str, self._ranges))

    def __iter__(self) -> Iterator[FrameRange]:
        return map(copy, self._ranges)

    def add(self, ranges: FrameRanges | FrameRange | str | list) -> None:
        if isinstance(ranges, FrameRange):
            self._ranges.append(copy(ranges))
        elif isinstance(ranges, FrameRanges):
            self._ranges.extend(list(ranges))
        elif isinstance(ranges, str):
            self._ranges.extend(_parse_ranges(ranges))
        elif isinstance(ranges, list):
            if not ranges:
                return
            kind = type(ranges[0])
            if kind not in (int, str, FrameRange) or any(type(r) is not kind for r in ranges):
                raise RuntimeError("expected a list of integers, range strings or FrameRange objects")
            if kind is int:
                self._ranges.extend(_group_frames(ranges))
            elif kind is str:
                for text in ranges:
                    try:
                        self._ranges.extend(_parse_ranges(text))
                    except RuntimeError:
                        continue  # Nuke skips invalid entries in a list of strings.
            else:
                self._ranges.extend(map(copy, ranges))
        else:
            raise TypeError("expected frame ranges")

    def size(self) -> int:
        return len(self._ranges)

    def getRange(self, index: int) -> FrameRange:
        if index < 0:
            raise IndexError(index)
        return copy(self._ranges[index])

    def minFrame(self) -> int:
        return min((r.minFrame() for r in self._ranges), default=-1)

    def maxFrame(self) -> int:
        return max((r.maxFrame() for r in self._ranges), default=-1)

    def clear(self) -> None:
        self._ranges.clear()

    def compact(self) -> None:
        frames = sorted({frame for r in self._ranges for frame in r})
        self._ranges = list(_group_frames(frames))

    def toFrameList(self) -> list[int] | None:
        return [frame for r in self._ranges for frame in r] or None
