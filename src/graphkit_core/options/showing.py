""" "Show me" and "Compare the last two": what is shown, in which order and for how long (no Qt;
unit 8, qt-graphkit D105, D106). Written once, for the speaking box and for the scriptpath.

- **Show me** shows the pick as it goes: there and back, in two legs. When it is back, the person
  has looked at their pick, so the next round may be offered (``ROUND``).
- **Compare** shows the pick before, and then this one. What is seen only as it goes (``tours``)
  is shown there and back, once for each of the two (``TOUR``). Anything else counts for ``HOLDS``
  seconds as it was before (``HOLD``), and then as it is picked again. Nothing is picked by that.

It keeps no time and moves nothing. A host tells it what happened and does what it answers::

    showing = Showing(choices, tours)
    showing.begin()              # the box sets out, there and back
    showing.turn()               # a leg is over: True, now the way back
    showing.home()               # it is back (or was stopped): the tour is over
    showing.after()              # TOUR: once more, for the second pick; ROUND; or "": done
    showing.compare(name, moves) # TOUR, HOLD, or "": there is no pick before
    showing.end()                # what it only shows is over: the pick counts again
"""

from __future__ import annotations

from collections.abc import Collection

from graphkit_core.options.rounds import Choices

HOLDS = 1.6  # s: so long the pick before is seen, where nothing moves
TOUR, HOLD, ROUND = "tour", "hold", "round"


class Showing:
    """``choices``: what the host has to choose from (None: nothing yet). ``tours``: the names of
    the spreads that are seen only as something goes."""

    def __init__(self, choices: Choices | None = None, tours: Collection[str] = ()) -> None:
        self.choices, self.tours = choices, frozenset(tours)
        self.leg = 0  # of a there-and-back: 1 on its way out, 2 on its way back, 0: none
        self.comparing = ""  # the spread of which two picks are shown one after the other
        self._then: str | None = None  # the second of them, still to come

    # ---- there and back ------------------------------------------------------------------------
    @property
    def touring(self) -> bool:
        return self.leg > 0

    def begin(self) -> None:
        """It sets out."""
        self.leg = 1

    def turn(self) -> bool:
        """A leg is over; whether the way back begins now."""
        if self.leg != 1:
            return False
        self.leg = 2
        return True

    def home(self) -> bool:
        """It is back, or was stopped on its way; whether there was a tour."""
        was, self.leg = self.leg > 0, 0
        return was

    def after(self) -> str:
        """What comes after a tour: ``TOUR`` (the second of two picks counts now, and is shown
        there and back as well), ``ROUND`` (the person has looked at their pick), or "" (a
        comparison is over, and the pick counts again)."""
        if self._then is not None:
            key, self._then = self._then, None
            self.choices.show(self.comparing, key)
            return TOUR
        if self.comparing:
            self.end()
            return ""
        return ROUND

    # ---- the pick before, and then this one ----------------------------------------------------
    def compare(self, name: str, moves: bool = False) -> str:
        """The pick before counts for now. ``moves``: things may move, so what is seen only as it
        goes can be shown. ``TOUR``: show it there and back; ``HOLD``: let it stand for ``HOLDS``
        seconds, then ``end``; "": there is no pick before, and nothing is shown."""
        self.end()
        before, now = self.choices.before(name), self.choices.all()[name]
        if before is None:
            return ""
        self.comparing = name
        self.choices.show(name, before)
        if name in self.tours and moves:
            self._then = now
            return TOUR
        return HOLD

    def end(self) -> None:
        """What is only shown is over: the pick counts again."""
        name, self.comparing, self._then = self.comparing, "", None
        if name:
            self.choices.show(name, None)


__all__ = ["HOLD", "HOLDS", "ROUND", "TOUR", "Showing"]
