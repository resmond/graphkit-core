"""A question that asks the person to select things on the screen (no Qt; the ideas journal,
2026-12-31: "Things on the screen get a letter in a circle", the step after quick notes).

A step of a guide script names the nodes that may be selected and how many of them are asked for::

    select = { of = ["node:shapes", "node:sketch", "node:paths", "node:views"], count = 2 }

- **Those nodes are lit,** and everything else is dimmed as what a step does not mean. A click on
  one of them selects it; a click on a selected one takes it back; a click on anything else in
  the graph does nothing.
- **Each node that is selected has its letter in a circle** (``graphkit_core.emblems``), and the
  answer the person types refers to the nodes by their letters. A letter stays as given, and is
  not handed out again.
- **Exactly so many.** When the number is reached, one more is not taken. The script goes on only
  then: the step needs the target ``FULL``, and until it is there the script says what is asked
  (``asks``), as with any step that needs something (qt-graphkit D87).
- **What is kept:** which letter stood for which node (``kept``), with the answer.
- **Each selected node has a label close against the speaking box,** on the side of its node and
  with a line to it, as a step's labels have (the owner, in the live review of the first cut):
  its letter, a bracket and its name (``label``), and a small cross that takes it back.
"""

from __future__ import annotations

from dataclasses import dataclass

from graphkit_core.emblems import NODE, Emblems, sign

FULL = "selection:full"  # the target that is there once as many are selected as are asked for
REMOVE, REMOVE_TIP = "\u2715", "Take this one back"  # the cross on a selected node's label
MOST = 26  # nodes to select from: one letter each


class SelectError(ValueError):
    """What is wrong with what a step asks to select, in words for a person."""


@dataclass(frozen=True)
class Select:
    """``of``: the nodes that may be selected, as targets (``node:<id>``). ``count``: how many
    of them are asked for."""

    of: tuple[str, ...]
    count: int

    def __post_init__(self) -> None:
        if not self.of or len(self.of) > MOST:
            raise SelectError(f"select names 1 to {MOST} nodes to select from")
        if any(not name.startswith(NODE) or name == NODE for name in self.of):
            raise SelectError('select names nodes, as "node:sketch"')
        if len(set(self.of)) < len(self.of):
            raise SelectError("select names a node twice")
        if not 1 <= self.count <= len(self.of):
            raise SelectError(f"select asks for 1 to {len(self.of)} of its nodes, not {self.count}")


def read(raw: object) -> Select:
    """What a step asks to select, as a script says it."""
    if not isinstance(raw, dict) or set(raw) - {"of", "count"}:
        raise SelectError('select is a table with of and count, as { of = ["node:a"], count = 1 }')
    of, count = raw.get("of", []), raw.get("count", 0)
    if not isinstance(of, list) or not all(isinstance(name, str) for name in of):
        raise SelectError("select: of is a list of nodes")
    if not isinstance(count, int) or isinstance(count, bool):
        raise SelectError("select: count is a whole number")
    return Select(tuple(of), count)


def label(letter: str, name: str) -> str:
    """What the label of a selected node says: "a) Shapes"."""
    return f"{letter}) {name}"


def asks(select: Select) -> str:
    """What is said while fewer are selected than are asked for."""
    gets = "it gets" if select.count == 1 else "each gets"
    return f"Select {select.count} of the {len(select.of)} lit nodes first: {gets} a letter."


class Selection:
    """What is selected at one question, each with its letter."""

    def __init__(self, select: Select) -> None:
        self.select = select
        self.picked: list[str] = []
        self.emblems = Emblems()

    def toggle(self, target: str) -> bool:
        """A click on ``target``: it is selected, or taken back. False: nothing changed (it is
        not one of those that may be selected, or as many are selected as are asked for)."""
        if target in self.picked:
            self.picked.remove(target)
        elif target in self.select.of and not self.full:
            self.picked.append(target)
        else:
            return False
        self.emblems.follow(self.picked)
        return True

    @property
    def full(self) -> bool:
        return len(self.picked) == self.select.count

    def letters(self) -> dict[str, str]:
        """The selected nodes, each with its letter."""
        return dict(self.emblems.follow(self.picked))

    def kept(self) -> dict[str, str]:
        """What goes with the answer: letter to node."""
        self.emblems.follow(self.picked)
        return self.emblems.kept()

    def said(self) -> str:
        """The selection in words, for an answer that has none of its own."""
        return ", ".join(f"{sign(at)} {node[len(NODE) :]}" for at, node in self.kept().items())


__all__ = [
    "FULL",
    "MOST",
    "REMOVE",
    "REMOVE_TIP",
    "Select",
    "SelectError",
    "Selection",
    "asks",
    "label",
    "read",
]
