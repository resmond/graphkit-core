"""The kinds of entry that the options can hold (no Qt; unit 8, settled 2026-12-30). Settings and
offered answers are built; of "more" and a jump **only the data shape is defined here.**

============  =====================================================================================
``setting``   a spread of the host's, by its name: the person picks one of its options
``answer``    an offered answer to the step's question: one click keeps what it says. Whether
              a comment goes with it is the person's to say, where it is offered
``more``      "more about this": first the rest of the step's explanation, later a side branch
``jump``      a jump to a document, a view or another script
============  =====================================================================================

A step of a guide script names its entries in ``options``. A name alone is a setting
(``options = ["pace"]``); a table says its kind (``{ kind = "answer", says = "Yes" }``).
Naming a kind that is not built is refused with "not built yet" (``read``).

Offered answers are shown all at once, before any setting, and are not asked in rounds: they are
no setting of the person's, and nothing of them is remembered from step to step.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

SETTING, ANSWER, MORE, JUMP = KINDS = ("setting", "answer", "more", "jump")
BUILT = (SETTING, ANSWER)
WORDS = ("kind", "name", "says", "to", "comment")


class EntryError(ValueError):
    """What is wrong with an entry, in words for a person."""


@dataclass(frozen=True)
class Entry:
    """``name``: of a setting, the spread. ``says``: what an answer offers, or what "more" and a
    jump are called. ``to``: where a jump goes."""

    kind: str
    name: str = ""
    says: str = ""
    to: str = ""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise EntryError(f"an entry's kind is one of {', '.join(KINDS)}, not {self.kind!r}")
        if self.kind == SETTING and not self.name:
            raise EntryError("a setting names its spread")
        if self.kind == ANSWER and not self.says:
            raise EntryError("an answer says what it offers")
        if self.kind == JUMP and not self.to:
            raise EntryError("a jump says where it goes to")

    @property
    def built(self) -> bool:
        return self.kind in BUILT


def setting(name: str) -> Entry:
    return Entry(SETTING, name)


def read(raw: object) -> Entry:
    """An entry as a script names it. ``EntryError``: it cannot be read, or its kind is defined
    and not built yet."""
    if isinstance(raw, str) and raw:
        return setting(raw)
    if not isinstance(raw, Mapping):
        raise EntryError('an entry is a name, as "pace", or a table that says its kind')
    if unknown := sorted(str(k) for k in set(raw) - set(WORDS)):
        raise EntryError(f"an entry has no {unknown[0]!r} (it has: {', '.join(WORDS)})")
    texts = {k: raw.get(k, "") for k in ("kind", "name", "says", "to")}
    if not all(isinstance(v, str) for v in texts.values()):
        raise EntryError("an entry's kind, name, says and to are texts")
    if "comment" in raw:  # it was the script's to say until the live review of 2026-12-31
        raise EntryError(
            "an entry has no 'comment' any more: the person says that a comment goes with "
            "their answer, with the pencil beside the answers"
        )
    entry = Entry(texts["kind"] or SETTING, texts["name"], texts["says"], texts["to"])
    if not entry.built:
        raise EntryError(f"an entry of the kind {entry.kind!r} is not built yet")
    return entry


def settings(entries: Iterable[Entry]) -> tuple[str, ...]:
    """The spreads that these entries name, in their order."""
    return tuple(e.name for e in entries if e.kind == SETTING)


def answers(entries: Iterable[Entry]) -> tuple[Entry, ...]:
    """The answers that these entries offer, in their order."""
    return tuple(e for e in entries if e.kind == ANSWER)


def in_order(entries: Iterable[Entry]) -> tuple[Entry, ...]:
    """As they are shown: the offered answers first, then the rest as they were named."""
    some = tuple(entries)
    return (*answers(some), *(e for e in some if e.kind != ANSWER))


__all__ = [
    "ANSWER",
    "BUILT",
    "JUMP",
    "KINDS",
    "MORE",
    "SETTING",
    "Entry",
    "EntryError",
    "answers",
    "in_order",
    "read",
    "setting",
    "settings",
]
