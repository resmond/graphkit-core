"""Immutable version files (no Qt): the convention shared by work items, parts and materials.

Each change is a new file named ``v<n>-<4 hex>.<ext>``, written once and never changed. The
random suffix keeps versions saved on separate git branches from colliding; after a merge two
files may share the highest number (a *tie*), which callers report rather than guess. A version
names the one it was ``based_on`` by its file name without the extension (``v2-a91b``), and a
reference may pin one (``name@v2-a91b``).
"""

from __future__ import annotations

import datetime as dt
import os
import re
import secrets
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")

VERSION = r"v(\d+)-([0-9a-f]{4})"
_VERSION_NAME_RE = re.compile(rf"^{VERSION}$")


def version_re(ext: str) -> re.Pattern[str]:
    """Matches a version file name with this extension; group 1 is the number."""
    return re.compile(rf"^{VERSION}\.{re.escape(ext)}$")


def is_version_name(name: str) -> bool:
    """``v2-a91b`` (a version without its extension)."""
    return bool(_VERSION_NAME_RE.match(name))


def now() -> str:
    """The time a version is created: local, to the second, with its offset."""
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def write_exclusive(path: Path, text: str) -> Path:
    """Write a new file; FileExistsError if it is there already (never overwrite)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def write_exclusive_bytes(path: Path, data: bytes) -> Path:
    """``write_exclusive`` for bytes, as captured."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return path


def write_new(directory: Path, number: int, ext: str, text: str, prefix: str = "") -> Path:
    """Write version ``number`` as a new file ``<prefix>v<number>-<random>.<ext>`` in
    ``directory``."""
    for _ in range(20):
        name = f"{prefix}v{number}-{secrets.token_hex(2)}.{ext}"
        try:
            return write_exclusive(directory / name, text)
        except FileExistsError:
            continue
    raise FileExistsError(f"{directory}: could not pick a free name for version {number}")


def newest(items: Sequence[T], number: Callable[[T], int]) -> list[T]:
    """The items with the highest number: one, or several after a merge (a tie)."""
    if not items:
        return []
    top = max(number(i) for i in items)
    return [i for i in items if number(i) == top]


def unique_id(directory: Path, prefix: str) -> str:
    """A new directory ``<prefix>-<4 hex>`` under ``directory``, made now so no one else takes
    it; returns its name."""
    for _ in range(20):
        name = f"{prefix}-{secrets.token_hex(2)}"
        try:
            (directory / name).mkdir(parents=True)
            return name
        except FileExistsError:
            continue
    raise FileExistsError(f"{directory}: could not pick a free name for {prefix}")


def slug(title: str, limit: int = 40, default: str = "item") -> str:
    words = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return words[:limit].rstrip("-") or default
