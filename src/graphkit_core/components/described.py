"""The components there are, by name, each with its description, and who holds whom."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from graphkit_core.components.describe import DescribeError, Description


class Components(Mapping[str, Description]):
    """Raises ``DescribeError`` when a description names a component that is not there, or two
    hold the same one."""

    def __init__(self, described: Mapping[str, Description]) -> None:
        self._all = dict(described)
        self._holder: dict[str, str] = {}
        for name, d in self._all.items():
            for word, others in (("details", d.details), ("owns", d.owns)):
                missing = [x for x in others if x not in self._all]
                if missing:
                    raise DescribeError(f"{name}: {word}: there is no component {missing}")
            for held in d.owns:
                if held in self._holder or held == name:
                    raise DescribeError(f"{name}: owns: {held!r} is held already")
                self._holder[held] = name
        for name in self._all:
            self.holders(name)  # a ring of holders would never end

    def __getitem__(self, name: str) -> Description:
        return self._all[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._all)

    def __len__(self) -> int:
        return len(self._all)

    def holder(self, name: str) -> str | None:
        """The component that holds this one (its sections' panel), or None."""
        return self._holder.get(name)

    def holders(self, name: str) -> list[str]:
        """What holds it, the nearest first."""
        out: list[str] = []
        while (name := self._holder.get(name)) is not None:
            if name in out:
                raise DescribeError(f"{name}: owns: it holds itself")
            out.append(name)
        return out

    def top(self, name: str) -> str:
        """The outermost component that holds it; itself if nothing does."""
        return (self.holders(name) or [name])[-1]
