"""Recordings made ahead, when the person asks for it (qt-graphkit D49): all the lines of a guide
script, so that none has to wait. The library keeps them, so a line is made once; this computer's
own voice needs none. Nothing here starts by itself.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from graphkit_core.talk.speaker import OWN, READY, Line, Speaker

LOOK = 0.2  # s between two looks at what is being made


class Ahead:
    def __init__(
        self,
        speaker: Speaker,
        lines: Iterable[Line],
        after: Callable[[float, Callable[[], None]], object],
        changed: Callable[[Ahead], None] = lambda _a: None,
    ) -> None:
        self.speaker, self.after, self.changed = speaker, after, changed
        self.lines = list({x.text: x for x in lines}.values())
        self.state: dict[str, str] = {}  # by text: READY or OWN, once that is settled
        self.running = False
        self._failed: set[tuple[str, str]] = set()

    def paid(self) -> int:
        """How many characters a voice that costs money would be sent."""
        return sum(len(x.text) for x in self.lines if self.speaker.costs(x))

    def start(self) -> None:
        if not self.running:
            self.running = True
            self._look()

    def stop(self) -> None:
        """No more are asked for; what is on its way is still kept."""
        self.running = False

    @property
    def done(self) -> bool:
        return len(self.state) == len(self.lines)

    @property
    def says(self) -> str:
        """How it stands, in words for the person."""
        many, own = len(self.lines), sum(s == OWN for s in self.state.values())
        if not self.done:
            return f"Preparing the voice: {len(self.state)} of {many} lines"
        if own == many:
            return "This computer's own voice says every line: nothing has to be prepared"
        said = f"The voice is ready: {many - own} of {many} lines are recorded"
        return f"{said}; this computer's own voice says the other {own}" if own else said

    def _look(self) -> None:
        if not self.running:
            return
        for line in self.lines:
            if line.text not in self.state:
                how = self.speaker.make_ahead(line, self._failed)
                if how in (READY, OWN):
                    self.state[line.text] = how
        if self.done:
            self.running = False
        else:
            self.after(LOOK, self._look)
        self.changed(self)
