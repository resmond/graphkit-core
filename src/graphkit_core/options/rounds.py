"""Things that a person can choose while something is found out in rounds (no Qt; unit 8,
qt-graphkit D105, D106).

A ``Spread`` is one such thing with its options, one of which it begins with. ``Choices`` holds the
spreads that a host has now and what is chosen of each. A guide script offers them by name at a
step (``options = ["pace"]``); they fold out of the speaking box.

**In rounds, on the spot.** A spread whose options are a scale (``ladder``) offers three of them:
the middle, one below and one above. Once the person has looked at their pick, ``next_round`` puts
it in the middle. If it was there already they are close, and the two others move nearer to it.
**Settled:** the person is done with one. It is offered no more, and the next that the step names
takes its place (``open``). ``again`` opens them all.

**Each pick has one of three ends.** *Open*: still asked in rounds, when a step names it
(``Spread.asked``). *A person's setting*: kept as a spread, and reached from the options of what it
belongs to; a step can no longer offer it. *Fixed*: no spread any more, but a named constant
beside its rule.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

AT_ONCE = 2  # spreads that are offered side by side
APART = 2  # rungs of a ladder, between the middle and the others in the first round
SETTLED = "settled"  # beside what is picked, in what a host keeps


@dataclass(frozen=True)
class Spread:
    """``ladder``: the options are a scale, from little to much, and offered in rounds.
    ``asked``: it is still being found out, and a step of a script may offer it. One that is not
    is a person's setting: kept, and reached from the options of what it belongs to."""

    name: str
    title: str
    options: tuple[tuple[str, str], ...]  # (its key, what it says)
    first: str
    ladder: bool = False
    asked: bool = True

    def known(self, key: object) -> str:
        """``key`` if it is one of them, else the one it begins with."""
        return key if any(key == k for k, _ in self.options) else self.first

    def says(self, key: str) -> str:
        return dict(self.options)[key]


class Choices:
    def __init__(self, spreads: Iterable[Spread], kept: Mapping[str, object] | None = None) -> None:
        self.spreads = {s.name: s for s in spreads}
        kept = kept or {}
        self._now = {n: s.known(kept.get(n)) for n, s in self.spreads.items()}
        self._rounds = {n: (key, APART) for n, key in self._now.items()}  # the middle, how far
        self._before: dict[str, str] = {}
        self._shown: dict[str, str] = {}
        done = kept.get(SETTLED)
        self.settled = {n for n in done if n in self.spreads} if isinstance(done, list) else set()
        self._told: list[Callable[[str], None]] = []

    def now(self, name: str) -> str:
        """What counts now: the pick, or what is shown for a moment."""
        return self._shown.get(name, self._now[name])

    def all(self) -> dict[str, str]:
        """The picks."""
        return dict(self._now)

    def kept(self) -> dict[str, object]:
        """What a host keeps for the next session."""
        return {**self._now, SETTLED: sorted(self.settled)}

    def before(self, name: str) -> str | None:
        """The pick before this one, to compare."""
        return self._before.get(name)

    def pick(self, name: str, key: str) -> None:
        spread = self.spreads[name]
        if spread.known(key) != key:
            raise ValueError(f"{spread.title}: there is no option {key!r}")
        self._shown.pop(name, None)
        if key != self._now[name]:
            self._before[name] = self._now[name]
            self._now[name] = key
            self._tell(name)

    def show(self, name: str, key: str | None) -> None:
        """This one counts for a moment, and the pick stays (None: the pick counts again)."""
        was = self.now(name)
        if key is None:
            self._shown.pop(name, None)
        else:
            self._shown[name] = self.spreads[name].known(key)
        if self.now(name) != was:
            self._tell(name)

    # ---- rounds --------------------------------------------------------------------------------
    def offered(self, name: str) -> tuple[tuple[str, str], ...]:
        """The options of this round."""
        spread = self.spreads[name]
        if not spread.ladder:
            return spread.options
        middle, far = self._rounds[name]
        keys = [k for k, _ in spread.options]
        at = keys.index(middle)
        rungs = sorted({max(at - far, 0), at, min(at + far, len(keys) - 1)})
        now = keys.index(self._now[name])  # picked by other means: it is always there
        return tuple(spread.options[i] for i in sorted({*rungs, now}))

    def next_round(self, name: str) -> bool:
        """The person has looked at their pick; whether other options are offered now."""
        if not self.spreads[name].ladder:
            return False
        was, (middle, far) = self.offered(name), self._rounds[name]
        now = self._now[name]
        self._rounds[name] = now, max(far - 1, 1) if now == middle else far
        return self.offered(name) != was

    def settle(self, name: str) -> None:
        self.settled.add(name)
        self._tell(name)

    def again(self, names: Iterable[str]) -> None:
        for name in names:
            self.settled.discard(name)
            self._rounds[name] = self._now[name], APART
            self._tell(name)

    def open(self, names: Sequence[str]) -> tuple[str, ...]:
        """Which of these are offered now: those still asked, and not settled."""
        asked = (n for n in names if n in self.spreads and self.spreads[n].asked)
        return tuple(n for n in asked if n not in self.settled)[:AT_ONCE]

    # --------------------------------------------------------------------------------------------
    def watch(self, told: Callable[[str], None]) -> None:
        """``told`` the name of a spread of which something else counts, or that was settled."""
        self._told.append(told)

    def _tell(self, name: str) -> None:
        for told in list(self._told):
            told(name)


__all__ = ["AT_ONCE", "SETTLED", "Choices", "Spread"]
