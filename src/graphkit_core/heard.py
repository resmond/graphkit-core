"""Who gets what the person says with Go (qt-graphkit D51, no Qt).

An agent on the link **listens** while its ``guide_heard`` call waits, and for ``LATELY`` seconds
after one, as it calls again when it has dealt with a sentence. A sentence sent meanwhile is kept
until the next call. Listening grants nothing: to show something, the agent still asks.

``Outlet`` is what the capture window's Go does: the guide's open question if that expects words,
else the agent that listens, else the clipboard. It also says so, before and after.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Hashable, Mapping
from datetime import datetime
from typing import Any

from graphkit_core.tools import Later

LATELY = 60.0  # seconds
KEPT = 10  # sentences
NAME_LENGTH = 30
NOBODY = "Nobody is listening. Copied, so you can paste it."


def called(name: str, unknown: str) -> str:
    """An agent's name for the person, from the one its program gives itself."""
    name = " ".join("".join(c if c.isprintable() else " " for c in name).split())
    if name.casefold().startswith("claude"):
        return "Claude"
    return name[:NAME_LENGTH] or unknown


class Heard:
    """The sentences on their way to an agent. ``after`` as in ``guide.Display``."""

    def __init__(self, after, unknown: str) -> None:
        self._after, self._unknown = after, unknown
        # who calls now: their connection, and the name its program gave (a host says)
        self.caller: Callable[[], tuple[Hashable, str]] = lambda: (None, "")
        self.watchers: list[Callable[[], None]] = []
        self.name = ""  # of who listens, or did last
        self.key: Hashable = None
        self._kept: deque[dict[str, Any]] = deque(maxlen=KEPT)
        self._waiter: Later | None = None
        self._lately = self._asked = False  # _asked: a sentence waits for its answer
        self._cancel: Callable[[], None] | None = None

    @property
    def listening(self) -> bool:
        return self._waiter is not None or self._lately

    @property
    def status(self) -> str:
        """What became of the last sentence; empty when that is settled."""
        if not self._asked:
            return ""
        if self._kept and not self.listening:
            return f"{self.name} is not listening any more. Your sentence waits."
        return f"Sent to {self.name}, waiting for an answer"

    # ---- the person --------------------------------------------------------------------------
    def send(self, sentence: Mapping[str, Any]) -> bool:
        """Whether anyone gets it."""
        if not self.listening:
            return False
        self._kept.append(dict(sentence))
        self._asked = True
        if self._waiter is not None:
            self._hand_over()
        self._changed()
        return True

    def answered(self) -> None:
        """Something was shown to the person, or they do not want to know any more."""
        if self._asked:
            self._asked = False
            self._changed()

    # ---- the agent ---------------------------------------------------------------------------
    def wait(self, seconds: float) -> Later:
        if self._waiter is not None:  # one call waits at a time: the newest
            self._end({"waiting": True, "note": "another call listens now"})
        key, name = self.caller()
        self.key, self.name = key, called(name, self._unknown)
        self._waiter = later = Later("Nothing was said yet: call guide_heard again.")
        self._still(False)
        if self._kept:
            self._hand_over()
        else:
            self._asked = False  # it goes on listening: the last one is dealt with

            def over() -> None:
                if self._waiter is later:
                    self._end({"waiting": True, "note": "nothing was said: call again to listen"})
                    self._changed()

            self._cancel = self._after(seconds, over)
        self._changed()
        return later

    def left(self, key: Hashable) -> None:
        """A connection closed: who was behind it does not listen any more."""
        if self.listening and key == self.key:
            if self._waiter is not None:
                self._end({"waiting": True, "note": "the link closed"})
            self._still(False)
            self._changed()

    # ---- the parts ---------------------------------------------------------------------------
    def _hand_over(self) -> None:
        said = self._kept.popleft()
        self._end(said | ({"more": len(self._kept)} if self._kept else {}))

    def _end(self, result: Mapping[str, Any]) -> None:
        later, self._waiter = self._waiter, None
        self._still(True)
        later.resolve(dict(result))

    def _still(self, on: bool) -> None:
        """It counts as listening for a while (``on``); ends any other waiting."""
        if self._cancel is not None:
            self._cancel()
        self._cancel, self._lately = None, on
        if on:

            def over() -> None:
                self._cancel, self._lately = None, False
                self._changed()

            self._cancel = self._after(LATELY, over)

    def _changed(self) -> None:
        for changed in list(self.watchers):
            changed()


class Outlet:
    """``answers()``: whether the open question expects words; ``reply(text)`` answers it;
    ``copy(text)`` puts it on the clipboard."""

    def __init__(
        self,
        guide,
        answers: Callable[[], bool],
        reply: Callable[[str], Any],
        copy: Callable[[str], None],
    ) -> None:
        self._guide, self._answers, self._reply, self._copy = guide, answers, reply, copy

    @property
    def watchers(self) -> list[Callable[[], None]]:
        return self._guide.heard.watchers

    @property
    def answering(self) -> bool:
        return self._guide.asking and self._answers()

    def send(self, text: str) -> tuple[str, str]:
        """Where it went (for the log), and what to tell the person for a while."""
        if self.answering:
            self._reply(text)
            return "question", "Answered"
        if self._guide.tell(text):
            return self._guide.heard.name, ""  # ``status`` says so, and stays
        self._copy(text)
        return "clipboard", NOBODY

    @property
    def status(self) -> str:
        return self._guide.heard.status

    @property
    def aim(self) -> str:
        """What Go would do now."""
        if self.answering:
            return "Go answers the question."
        heard = self._guide.heard
        return f"{heard.name} is listening." if heard.listening else "Go copies it."

    def dismiss(self) -> None:
        self._guide.heard.answered()


def sentence(text: str, marks: list[dict[str, Any]], view: Mapping[str, Any]) -> dict[str, Any]:
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    return {"said": text, "time": now, "marks": marks, "view": dict(view)}
