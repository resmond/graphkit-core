"""Emblems: letters on the things a note is about, so that its words can refer to them (no Qt;
the ideas journal, 2026-12-31: "Things on the screen get a letter in a circle").

A quick note takes several things with it: the nodes selected in the graph and the parts of the
window that were picked. They were outlined and listed by name. Now each has a letter, **a**, **b**,
**c**, in the order it was attached, drawn on it in a small rounded box, the guide's amber on a dark
ground (a host draws it; its look is ``mwidget.design.EMBLEM``), and the person writes "a hides b".

- **A letter stays as given** while the note is open: taking a thing away does not rename the
  others, and its letter is not handed out again. Attached once more, it has its letter back.
- **The note keeps which letter stood for which thing** (``kept``), so whoever reads it later
  knows what "a" was.
- **No brackets:** in running text a letter stands in a circle too (``sign``), so it is not taken
  for one of the bracket notations.

This is the first step: quick notes only. A guide script's question that asks the person to select
things of one kind is the step after, and uses the same letters. ``graphkit_core.marks`` (numbers,
put by the person or an agent) is another thing and stays as it is.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

NODE = "node:"  # a node among the things, by its id; any other thing is a part of the window
A_TO_Z = "abcdefghijklmnopqrstuvwxyz"
CIRCLED_A = 0x24D0  # "ⓐ": the small letters in circles follow each other


def letter(n: int) -> str:
    """The letter with this number, from 0: a to z, then aa, ab and so on."""
    out, n = "", n + 1
    while n:
        n, rest = divmod(n - 1, len(A_TO_Z))
        out = A_TO_Z[rest] + out
    return out


def number(letter: str) -> int:
    """The number of a letter (``letter``'s other way round)."""
    n = 0
    for c in letter:
        n = n * len(A_TO_Z) + A_TO_Z.index(c) + 1
    return n - 1


def sign(letter: str) -> str:
    """The letter as it stands in running text: in a circle, where there is such a character."""
    if len(letter) == 1 and letter in A_TO_Z:
        return chr(CIRCLED_A + A_TO_Z.index(letter))
    return letter


def things(nodes: Iterable[str], targets: Iterable[str]) -> list[str]:
    """What a note is about, in the order it is listed: the nodes, then the parts picked."""
    return [*(f"{NODE}{n}" for n in nodes), *targets]


class Emblems:
    """Which letter stands for which thing, for one note. ``kept``: as a note that is taken up
    again had them (letter to thing)."""

    def __init__(self, kept: Mapping[str, str] | None = None) -> None:
        self._of = {thing: at for at, thing in (kept or {}).items()}  # every one ever given
        self._next = max((number(at) for at in self._of.values()), default=-1) + 1
        self.now: dict[str, str] = dict(self._of)  # of the things attached now: thing to letter

    def follow(self, attached: Iterable[str]) -> dict[str, str]:
        """The things attached now, each with its letter; a new one gets the next letter that
        was never given."""
        out = {}
        for thing in attached:
            if thing not in self._of:
                self._of[thing] = letter(self._next)
                self._next += 1
            out[thing] = self._of[thing]
        self.now = out
        return out

    def kept(self) -> dict[str, str]:
        """What a note keeps: letter to thing, of those attached now."""
        return {at: thing for thing, at in self.now.items()}


__all__ = ["NODE", "Emblems", "letter", "number", "sign", "things"]
