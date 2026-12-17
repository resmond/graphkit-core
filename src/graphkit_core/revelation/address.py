"""Span addresses (D66): ``span:<id>`` names a span by its stable identity (the graph's id
for that block or statement); ``span:<file>#L5-L11`` and ``span:<file>#L6:42-80`` name lines
and characters (1-based, inclusive), worked out against the source when drawn, since line
numbers drift. ``span:<file>#<id>`` is an id in a named file."""

from __future__ import annotations

import re
from dataclasses import dataclass

PREFIX = "span:"
_LINES = re.compile(r"^L(\d+)(?:-L?(\d+))?$")
_CHARS = re.compile(r"^L(\d+):(\d+)-(\d+)$")


class AddressError(ValueError):
    """Not a span address."""


@dataclass(frozen=True)
class Address:
    id: str | None = None  # a stable identity: body-7, entry, Materials.add
    file: str | None = None
    lines: tuple[int, int] | None = None  # first and last line, 1-based
    chars: tuple[int, int] | None = None  # first and last character on that line, 1-based

    def __str__(self) -> str:
        if self.file is None:
            return f"{PREFIX}{self.id}"
        if self.id is not None:
            return f"{PREFIX}{self.file}#{self.id}"
        a, b = self.lines or (0, 0)
        if self.chars is not None:
            return f"{PREFIX}{self.file}#L{a}:{self.chars[0]}-{self.chars[1]}"
        return f"{PREFIX}{self.file}#L{a}" + (f"-L{b}" if b != a else "")


def parse_address(text: str) -> Address:
    """``text`` as an address; a bare id (no ``span:``) is taken as ``span:<id>``."""
    rest = text[len(PREFIX) :] if text.startswith(PREFIX) else text
    if not rest:
        raise AddressError(f"an empty span address: {text!r}")
    if "#" not in rest:
        return Address(id=rest)
    file, _, frag = rest.partition("#")
    if not frag:
        raise AddressError(f"nothing after # in {text!r}")
    m = _CHARS.match(frag)
    if m:
        line, a, b = (int(x) for x in m.groups())
        if not 1 <= a <= b:
            raise AddressError(f"characters {a}-{b} in {text!r}: from 1, first <= last")
        return Address(file=file or None, lines=(line, line), chars=(a, b))
    m = _LINES.match(frag)
    if m:
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if not 1 <= a <= b:
            raise AddressError(f"lines {a}-{b} in {text!r}: from 1, first <= last")
        return Address(file=file or None, lines=(a, b))
    return Address(id=frag, file=file or None)
