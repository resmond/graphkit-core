"""When each repository is read again (brief, section 11): after a write, when asked, every 5 s for
the open card and every 60 s for the others; never twice at once; a slow read less often; and a
reading that began before the last write is not used."""

from __future__ import annotations

from dataclasses import dataclass

OPEN_EVERY, OTHERS_EVERY = 5.0, 60.0
SLOW, TIMES = 0.5, 10  # a read slower than this is repeated at ten times its duration
ACTIVATED = 2.0  # at most this often when the window becomes active


@dataclass
class Turn:
    """One root's reading: times are any clock's that only goes forward."""

    asked: bool = True
    began: float | None = None  # a read is running
    ended: float | None = None
    took: float = 0.0
    writes: int = 0  # running or waiting
    wrote: float = float("-inf")  # when the last one ended

    def due(self, now: float, is_open: bool, timers: bool) -> bool:
        if self.began is not None or self.writes:
            return False
        if self.asked or self.ended is None:
            return True
        every = OPEN_EVERY if is_open else OTHERS_EVERY
        if self.took > SLOW:
            every = max(every, self.took * TIMES)
        return timers and now - self.ended >= every

    def begin(self, now: float) -> None:
        self.began, self.asked = now, False

    def end(self, now: float) -> bool:
        """Whether the reading may be used."""
        began, self.began = self.began, None
        self.ended = now
        if began is None:
            return False
        self.took = now - began
        if self.writes or began <= self.wrote:
            self.asked = True
            return False
        return True

    def write_begins(self) -> None:
        self.writes += 1

    def write_ends(self, now: float) -> None:
        self.writes, self.wrote, self.asked = max(self.writes - 1, 0), now, True
