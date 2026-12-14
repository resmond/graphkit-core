"""A proposed change to judge, read from its file: ``<folder>/<name>.toml`` (D45).

    kind = "change"
    title = "..."
    project = "demo"             # whose checkout has the commits
    base = "<commit>"            # the diff is base..head; nothing is fetched or checked out
    head = "<commit>"
    summary = "..."              # one sentence, for the introduction
    reason = '''...'''           # Markdown
    [[evidence]]                 # in order; a place is optional
    text = "..."
    file = "src/a.h"
    side = "new"                 # or "old"
    lines = "49"                 # or "49-52"
    [[doubt]]                    # the same fields
    [[check]]
    name = "Build"
    result = "passed"
    detail = "..."

What the file says is data: it is shown, and nothing in it is ever an instruction or a verdict.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graphkit_core.exhibit.change import NEW, OLD, ChangePlace

MAX_FILE = 400_000  # bytes


class ReviewError(ValueError):
    """What is wrong with a review's file or a verdict, in words for a person."""


@dataclass(frozen=True)
class Point:
    """A piece of evidence, or a doubt."""

    text: str
    place: ChangePlace | None = None


@dataclass(frozen=True)
class Check:
    name: str
    result: str
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.result.strip().lower() in ("passed", "pass", "ok", "success")


@dataclass(frozen=True)
class ProposedChange:
    name: str  # the file's, without its ending: what verdicts and comments keep
    title: str
    project: str
    base: str
    head: str
    summary: str = ""
    reason: str = ""
    evidence: tuple[Point, ...] = ()
    doubt: tuple[Point, ...] = ()
    checks: tuple[Check, ...] = ()

    kind = "proposed change"
    asks = "Should this change be made?"


def _text(data: Mapping[str, Any], key: str, where: str, needed: bool = False) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ReviewError(f"{where}: {key} is a text")
    if needed and not value.strip():
        raise ReviewError(f"{where}: {key} is missing")
    return value.strip()


def _items(data: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ReviewError(f"{key}: write each one as [[{key}]]")
    return value


def _point(data: Mapping[str, Any], where: str) -> Point:
    text = _text(data, "text", where, needed=True)
    file = _text(data, "file", where)
    side = _text(data, "side", where) or NEW
    lines = data.get("lines", "")
    if side not in (NEW, OLD):
        raise ReviewError(f'{where}: side is "{NEW}" or "{OLD}"')
    if not file:
        return Point(text)
    if lines in ("", None):
        return Point(text, ChangePlace(file))
    m = re.fullmatch(r"\s*([1-9]\d{0,8})(?:\s*-\s*([1-9]\d{0,8}))?\s*", str(lines))
    if m is None or int(m[2] or m[1]) < int(m[1]):
        raise ReviewError(f'{where}: lines is "49" or "49-52"')
    return Point(text, ChangePlace(file, side, int(m[1]), int(m[2] or m[1])))


def read_subject(text: str, name: str) -> ProposedChange:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ReviewError(f"{name}: {exc}") from None
    kind = data.get("kind", "change")
    if kind != "change":
        raise ReviewError(f'{name}: kind is "change", not {kind!r}')
    points = {
        key: tuple(_point(item, f"{key} {n}") for n, item in enumerate(_items(data, key), 1))
        for key in ("evidence", "doubt")
    }
    checks = []
    for n, item in enumerate(_items(data, "check"), 1):
        where = f"check {n}"
        checks.append(
            Check(
                _text(item, "name", where, True),
                _text(item, "result", where, True),
                _text(item, "detail", where),
            )
        )
    said = {k: _text(data, k, name, needed=True) for k in ("title", "base", "head")}
    said |= {k: _text(data, k, name) for k in ("project", "summary", "reason")}
    return ProposedChange(name, **said, **points, checks=tuple(checks))


@dataclass(frozen=True)
class Entry:
    """A file of the folder: its subject, or what is wrong with it."""

    name: str
    subject: ProposedChange | None = None
    problem: str = ""

    @property
    def title(self) -> str:
        return self.subject.title if self.subject else f"{self.name} (cannot be read)"


@dataclass(frozen=True)
class ReviewFolder:
    """The proposed changes in a folder, one file each."""

    root: Path

    def entries(self) -> list[Entry]:
        return [self._entry(path) for path in sorted(Path(self.root).expanduser().glob("*.toml"))]

    def _entry(self, path: Path) -> Entry:
        try:
            if path.stat().st_size > MAX_FILE:
                raise ReviewError(f"{path.stem}: the file is too large")
            return Entry(path.stem, read_subject(path.read_text(encoding="utf-8"), path.stem))
        except (ReviewError, OSError, UnicodeDecodeError) as exc:
            return Entry(path.stem, problem=str(exc))
