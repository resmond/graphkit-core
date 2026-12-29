"""Things that a person can choose while something is found out in rounds (no Qt; qt-graphkit D105).

A ``Spread`` is one such thing with a few options, one of which it begins with. ``Choices`` holds
the spreads that a host has now and what is chosen of each. A guide script offers them by name at a
step (``options = ["pace"]``); they fold out of the speaking box.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Spread:
    name: str
    title: str
    options: tuple[tuple[str, str], ...]  # (its key, what it says)
    first: str

    def known(self, key: object) -> str:
        """``key`` if it is one of them, else the one it begins with."""
        return key if any(key == k for k, _ in self.options) else self.first


class Choices:
    def __init__(self, spreads: Iterable[Spread], kept: Mapping[str, object] | None = None) -> None:
        self.spreads = {s.name: s for s in spreads}
        kept = kept or {}
        self._now = {n: s.known(kept.get(n)) for n, s in self.spreads.items()}
        self._told: list[Callable[[str], None]] = []

    def now(self, name: str) -> str:
        return self._now[name]

    def all(self) -> dict[str, str]:
        return dict(self._now)

    def pick(self, name: str, key: str) -> None:
        spread = self.spreads[name]
        if spread.known(key) != key:
            raise ValueError(f"{spread.title}: there is no option {key!r}")
        if key != self._now[name]:
            self._now[name] = key
            for told in list(self._told):
                told(name)

    def watch(self, told: Callable[[str], None]) -> None:
        """``told`` the name of a spread of which another option was picked."""
        self._told.append(told)


__all__ = ["Choices", "Spread"]
