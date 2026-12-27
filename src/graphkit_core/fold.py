"""Lists that fold to one line once something is picked in them: an accordion's rule (D46).

A panel that drills down has **levels**, the outer first: a lens, then a member of it, then the page
about that. One level is open at a time, the others show their title. No UI here: a host says what
is picked and what the person pressed, and draws ``Levels.open`` and the titles.

- **Nothing picked: the level is open.** No level behind it can be opened meanwhile.
- **Picking folds it** and opens the next one with nothing picked; with none left, the page has all
  the room. *When* a pick is done (a click, Enter, the focus gone, not an arrow key on its way
  through the list) is ``Picking``'s to say: a host tells it what the person's hand does.
- **A title never hides what matters:** a filter that is on, how many are listed, the review state.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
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


class Picking:
    """When a pick is done. While the person's hand is at a level the pick there is not: the mouse
    is down, or an arrow key is on its way through the list. It is done at a click, at Enter, or
    when the focus leaves the level. A pick by the program is done at once.

    A level that just folded or opened moved its rows, so the second half of a double click there
    is not meant for what stands under it now (``too_soon``). It asks no clock."""

    WAIT, DONE = "wait", "done"

    def __init__(self) -> None:
        self.at = ""  # the level the person is picking at
        self._turned = float("-inf")  # when a level last folded or opened

    def reach(self, name: str) -> None:
        """The person pressed on a row there, or a key that goes through them."""
        self.at = name

    def over(self) -> None:
        self.at = ""

    def left(self, pressed: bool, elsewhere: bool) -> str:
        """The focus went somewhere: ``DONE`` with the level when it is ``elsewhere``, but what is
        pressed there comes first (``WAIT``): nothing moves under a pressed mouse."""
        if pressed:
            return self.WAIT
        return self.DONE if self.at and elsewhere else ""

    def turned(self, now: float) -> None:
        self._turned = now

    def too_soon(self, now: float, double: float) -> bool:
        """``double``: how long a double click may take."""
        return now - self._turned < double


def cut_front(name: str, room: float, width: Callable[[str], float]) -> str:
    """As much of ``name`` as fits, its front left out for an ellipsis ("" where not even that
    fits); ``width`` measures a text."""
    if width(name) <= room:
        return name
    low, high = 0, len(name)  # how much of its end is kept
    while low < high:
        middle = (low + high + 1) // 2
        if width("…" + name[len(name) - middle :]) <= room:
            low = middle
        else:
            high = middle - 1
    if low:
        return "…" + name[len(name) - low :]
    return "…" if width("…") <= room else ""


def laid_out(
    title: Title,
    mark: str,
    room: float,
    plain: Callable[[str], float],
    bold: Callable[[str], float],
    gap: int = 10,
    edge: int = 6,
) -> list[tuple[str, int, int, bool]]:
    """A title in ``room``: each piece with where it begins, its width, and whether it is bold (the
    name). The name gives way; what it is and the facts are never cut."""
    out: list[tuple[str, int, int, bool]] = []
    x = edge

    def put(text: str, width: Callable[[str], float], strong: bool = False) -> None:
        nonlocal x
        wide = round(width(text))
        out.append((text, x, wide, strong))
        x += wide + gap

    put(mark, plain)
    put(title.what, plain)
    facts = sum(round(plain(f)) + gap for f in title.facts)
    if name := cut_front(title.name, room - x - facts - edge, bold):
        put(name, bold, True)
    for fact in title.facts:
        put(fact, plain)
    return out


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
