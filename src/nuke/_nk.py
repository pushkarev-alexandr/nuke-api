"""Non-executing NK syntax shared by scripts and preferences."""
from __future__ import annotations

from collections.abc import Iterator

from . import _knobs as knobs


def _records(text: str, *, script: bool = False) -> Iterator[list[str]]:
    """Tokenize newline-delimited NK records, retaining nested braced words."""
    record: list[str] = []
    word: list[str] = []
    depth = 0
    quoted = started = False
    chars = iter(text + "\n")
    for ch in chars:
        if script and ch == "#" and not started and not record:
            for char in chars:
                if char == "\n":
                    break
        elif ch == "\\":
            following = next(chars, "")
            if following == "\n":
                word.append(" ")
            elif depth or following not in '\\"{}[]$ ':
                word.extend((ch, following))
            else:
                word.append(following)
            started = True
        elif depth:
            if ch == "{":
                depth += 1
            if ch == "}":
                depth -= 1
            if depth:
                word.append(ch)
        elif ch == '"' and (quoted or not started):
            quoted = not quoted
            started = True
        elif not quoted and not started and ch == "{":
            depth = 1
            started = True
        elif not quoted and (ch.isspace() or (script and ch == ";")):
            if started:
                record.append("".join(word))
                word.clear()
                started = False
            if ch in "\n;" and record:
                yield record
                record = []
        else:
            word.append(ch)
            started = True
    if script and (depth or quoted):
        raise RuntimeError("missing close-brace" if depth else "missing close-quote")


def _user_knob(declaration: str) -> knobs.Knob | None:
    fields = next(_records(declaration), [])
    if len(fields) < 2:
        return None
    kind, name, *options = fields

    def option(key: str, default: str) -> str:
        if key in options and options.index(key) + 1 < len(options):
            return options[options.index(key) + 1]
        return default

    label = option("l", name)
    if kind == "4":
        return knobs.Enumeration_Knob(name, label, next(_records(option("M", "")), []))
    types = {"1": knobs.String_Knob, "2": knobs.File_Knob, "3": knobs.Int_Knob,
             "6": knobs.Boolean_Knob, "7": knobs.Double_Knob}
    cls = types.get(kind)
    return cls(name, label) if cls else None
