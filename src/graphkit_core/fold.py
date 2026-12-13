"""Lists that fold to one line once something is picked in them: an accordion's rule (D46).

A panel that drills down has **levels**, the outer first: a lens, then a member of it, then the page
about that. One level is open at a time, the others show their title. No UI here: a host says what
is picked and what the person pressed, and draws ``Levels.open`` and the titles.

- **Nothing picked: the level is open.** No level behind it can be opened meanwhile.
- **Picking folds it** and opens the next one with nothing picked; with none left, the page has all
  the room. *When* a pick is done (a click, Enter, the focus gone, not an arrow key on its way
  through the list) is the host's to notice: it calls ``done``.
- **A title never hides what matters:** a filter that is on, how many are listed, the review state.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Title:
    """One line for a level: ``what`` it is, the ``name`` picked and ``facts``, which are never
    left out. A name that is too long loses its front, where a qualified name says least."""

    what: str
    name: str = ""
    facts: tuple[str, ...] = ()

    @property
    def words(self) -> str:
        return "  ".join(x for x in (self.what, self.name, *self.facts) if x)


class Levels:
    def __init__(self, names: Sequence[str]) -> None:
        self.names = tuple(names)
        self.picked = dict.fromkeys(self.names, False)
        self.open: str | None = self.names[0]

    def _first_free(self, after: int = -1) -> str | None:
        return next((n for n in self.names[after + 1 :] if not self.picked[n]), None)

    def put(self, name: str, picked: bool) -> None:
        """Whether something is picked at ``name`` now. This alone folds nothing."""
        self.picked[name] = picked
        free = self._first_free()
        if free is None:
            return
        if self.open is None or self.names.index(self.open) > self.names.index(free):
            self.open = free

    def done(self, name: str) -> None:
        """The person picked at ``name`` and is done there."""
        if self.open == name and self.picked[name]:
            self.open = self._first_free(self.names.index(name))

    def may_open(self, name: str) -> bool:
        return all(self.picked[n] for n in self.names[: self.names.index(name)])

    def show(self, name: str) -> None:
        if self.may_open(name):
            self.open = name

    def press(self, name: str) -> None:
        """Its title: open it, or fold it again."""
        if self.open == name:
            self.done(name)
        else:
            self.show(name)

    def back(self) -> bool:
        """Escape: the open level folds, if something is picked there."""
        was = self.open
        if was is not None:
            self.done(was)
        return self.open != was


def _of(count: int, one: str) -> str:
    return f"{count} {one}" if count == 1 else f"{count} {one}s"


def lens_title(picked: Sequence[str], members: int, listed: int, combine: str = "all") -> Title:
    """``listed``: the lenses there are; ``combine``: ``all`` or ``any`` of several."""
    if not picked:
        return Title("Lens", "none picked", (f"{listed} to pick from",))
    if len(picked) == 1:
        return Title("Lens", picked[0], (str(members),))
    return Title("Lens", f"{len(picked)} lenses, {combine} of them", (str(members),))


def member_title(
    name: str, state: str, row: int, listed: int, only: str = "", order: str = ""
) -> Title:
    """``row`` from 0 (-1: none picked); ``only``: the review state that is filtered for;
    ``order``: when it is not the lens's own."""
    filters = tuple(x for x in (f"only {only}" if only else "", order) if x)
    if row < 0:
        return Title("Member", "none picked", (f"{listed} listed", *filters))
    return Title("Member", name, (*((state,) if state else ()), f"{row + 1} of {listed}", *filters))


def change_title(row: int, listed: int) -> Title:
    """``row`` from 0 (-1: none picked). Which one it is, and not its name: that stands in the
    line of stages, and once is enough."""
    if row < 0:
        return Title("Change", "none picked", (_of(listed, "change"),))
    return Title("Change", f"{row + 1} of {listed}")
