"""Smooth scalar animation curves for numeric knobs."""
from __future__ import annotations

from bisect import bisect_right
from contextvars import ContextVar
from dataclasses import dataclass
import math
import re


_evaluating: ContextVar[tuple[AnimationCurve, ...]] = ContextVar("_evaluating", default=())
_token = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[A-Za-z_]\w*(?:\.\w+)*|\s+|[-+*/%<>=!&|?:(),]")


@dataclass
class AnimationKey:
    x: float
    y: float


class AnimationCurve:
    def __init__(self, knob, index=0, view=None):
        self._knob = knob
        self._index = index
        self._view = view
        self._points = {}
        self._expression = "curve"

    def _copy(self, knob, index, view):
        curve = AnimationCurve(knob, index, view)
        curve._points = self._points.copy()
        curve._expression = self._expression
        return curve

    def knob(self):
        return self._knob

    def knobIndex(self):
        return self._index

    def keys(self):
        return [AnimationKey(t, self._points[t]) for t in sorted(self._points)]

    def size(self):
        return len(self._points)

    def setKey(self, time, value):
        self._knob.setValueAt(value, time, self._index, self._view)
        return AnimationKey(float(time), float(value))

    def expression(self):
        return self._expression

    def setExpression(self, expression):
        self._knob.setExpression(expression, self._index, self._view)

    def _sample(self, time, order=0):
        times = sorted(self._points)
        if not times or order > 3:
            return 0.0
        i = bisect_right(times, time)
        if i == len(times) or i == 0:
            return 0.0 if order else self._points[times[max(i - 1, 0)]]
        values = [self._points[t] for t in times]
        spans = [b - a for a, b in zip(times, times[1:])]
        rates = [(b - a) / dt for a, b, dt in zip(values, values[1:], spans)]
        slopes = [rates[0]]
        for j in range(1, len(rates)):
            left, right = rates[j-1:j+1]
            slope = (values[j+1] - values[j-1]) / (times[j+1] - times[j-1])
            limit = 3 * min(abs(left), abs(right))
            slopes.append(max(-limit, min(limit, slope)) if left * right > 0 else 0.0)
        slopes.append(rates[-1])
        if len(times) > 2:
            slopes[0] = (3 * rates[0] - slopes[1]) / 2
            slopes[-1] = (3 * rates[-1] - slopes[-2]) / 2
        span = spans[i-1]
        u = (time - times[i-1]) / span
        # Hermite polynomial on this interval, in normalized time u.
        a = span * (slopes[i-1] + slopes[i] - 2*rates[i-1])
        b = span * (3*rates[i-1] - 2*slopes[i-1] - slopes[i])
        c = span * slopes[i-1]
        if order == 1:
            return (3*a*u*u + 2*b*u + c) / span
        if order == 2:
            return (6*a*u + 2*b) / span**2
        if order == 3:
            return 6*a / span**3
        return ((a*u + b)*u + c)*u + values[i-1]

    def _derivative(self, n, time):
        if n < 0:
            raise ValueError("expected a non-negative order")
        if self._expression == "curve":
            return self._sample(time, n)
        if n == 0:
            return self.evaluate(time)
        if n > 3:
            return 0.0
        # Central differences for expressions that are not plain splines.
        h = 0.001
        samples = [self.evaluate(time + (i - n/2)*h) for i in range(n+1)]
        for _ in range(n):
            samples = [(b-a)/h for a, b in zip(samples, samples[1:])]
        return samples[0]

    def _integral(self, start, end):
        if end < start:
            return -self._integral(end, start)
        # Simpson's rule is exact on each cubic. Subdivide for expressions.
        bounds = [start, *sorted(t for t in self._points if start < t < end), end]
        steps = 1 if self._expression == "curve" else 32
        result = 0.0
        for left, right in zip(bounds, bounds[1:]):
            dt = (right - left) / steps
            for i in range(steps):
                t = left + dt*i
                result += dt/6 * (self.evaluate(t) + 4*self.evaluate(t + dt/2) + self.evaluate(t + dt))
        return result

    def evaluate(self, time):
        time = float(time)
        if self._expression == "curve":
            return self._sample(time)
        from . import _graph, _tcl
        from ._knobs import Array_Knob
        from tkinter import TclError

        active = _evaluating.get()
        if self in active:
            raise ValueError("Circular knob expression")
        token = _evaluating.set((*active, self))
        try:
            parts = _token.findall(self._expression)
            if "".join(parts) != self._expression:
                raise ValueError("Unsupported knob expression")
            for i, word in enumerate(parts):
                if not word.isidentifier() and not re.fullmatch(r"[A-Za-z_]\w*(?:\.\w+)+", word):
                    continue
                if word == "curve":
                    value = self._sample(time)
                elif word == "frame":
                    value = time
                elif word == "pi":
                    value = math.pi
                elif "".join(parts[i+1:]).lstrip().startswith("("):
                    continue  # Tcl expr provides numeric functions.
                else:
                    path, _, name = word.rpartition(".")
                    node = _graph.toNode(path) if path and path != "this" else self.knob().node()
                    other = node.knob(name) if node else None
                    if other is None:
                        raise ValueError(f"Unknown knob in expression: {word}")
                    value = other.valueAt(time, view=self._view) if isinstance(other, Array_Knob) else other.value()
                parts[i] = f"({float(value)!r})"
            return float(_tcl._interpreter().tk.call("expr", "".join(parts)))
        except TclError as exc:
            raise ValueError(str(exc)) from exc
        finally:
            _evaluating.reset(token)

    def toScript(self):
        expr = self._expression
        if re.search(r'\s', expr):
            expr = '"' + expr + '"'
        parts = [expr]
        previous, step = None, 1
        for key in self.keys():
            if previous is None or key.x != previous + step:
                parts.append(f"x{key.x:.10g}")
                if previous is not None:
                    step = key.x - previous
            parts.append(format(key.y, ".10g"))
            previous = key.x
        return "{" + " ".join(parts) + "}"

    def _load(self, text):
        from ._tcl import split_list
        expr, *tokens = split_list(text[1:-1])
        points = {}
        previous, step, explicit = None, 1, None
        for token in tokens:
            if token.startswith("x"):
                explicit = float(token[1:])
                continue
            t = explicit if explicit is not None else (previous or 0) + step
            if previous is not None:
                step = t - previous
            points[t] = float(token)
            previous, explicit = t, None
        self._expression, self._points = expr, points
