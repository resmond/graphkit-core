"""Waiting for events (the first harvest's rule 21; qt-graphkit D90): something goes on once,
when everything it waits for has happened, or when its longest wait is over.

It asks no clock and knows no event's meaning: a host says what happened (``happened``) and when
the time is up (``time_is_up``), so that a wait never hangs on something that does not come.

    waits = Waits({"the window", "the picture"}, lambda why: lead())
    waits.happened("the window")
    waits.happened("the picture")        # goes on: everything happened
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

HAPPENED, TIME_UP = "everything happened", "the longest wait is over"


class Waits:
    def __init__(self, for_: Iterable[str], then: Callable[[str], None]) -> None:
        """``for_``: what it waits for, by name. ``then(why)`` is called once, with ``HAPPENED``
        or ``TIME_UP``."""
        self.left = set(for_)
        self.went = ""  # why it went on ("": it waits still)
        self._then = then

    def start(self) -> None:
        """Go on at once when there is nothing left to wait for."""
        if not self.left:
            self._go(HAPPENED)

    def happened(self, what: str) -> None:
        """``what`` has happened; something it does not wait for changes nothing."""
        if what in self.left:
            self.left.discard(what)
            self.start()

    def time_is_up(self) -> None:
        self._go(TIME_UP)

    def _go(self, why: str) -> None:
        if not self.went:
            self.went = why
            self._then(why)
