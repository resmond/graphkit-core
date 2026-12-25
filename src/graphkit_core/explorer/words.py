"""The Explorer's small words: how long ago, how many, and names as they can be shown."""

from __future__ import annotations

import os
import time
import unicodedata

MINUTE, HOUR, DAY = 60, 3600, 86400


def ago(then: float | None, now: float) -> str:
    """``4 min ago``, ``yesterday``, ``3 weeks ago``; "" when the time is not known."""
    if then is None:
        return ""
    past = now - then
    if past < MINUTE:  # also a clock that is a little ahead
        return "just now"
    if past < HOUR:
        return f"{int(past // MINUTE)} min ago"
    days = _day(now) - _day(then)
    if past < DAY and (days == 0 or past < 6 * HOUR):
        return f"{int(past // HOUR)} h ago"
    if days <= 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    if days < 730:
        return f"{days // 30} months ago"
    return f"{days // 365} years ago"


def _day(at: float) -> int:
    t = time.localtime(at)
    return int((at + t.tm_gmtoff) // DAY)


def count(n: int, one: str) -> str:
    """``1 file``, ``3 files``."""
    return f"{n} {one}{'' if n == 1 else 's'}"


def shown(text: str) -> str:
    """A name on one line: bytes that are no UTF-8, line ends and other characters that would
    not be seen become a mark."""
    if text.isascii() and text.isprintable():
        return text
    return "".join(
        "�" if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp", "Cs") else c for c in text
    )


def short_path(path: str) -> str:
    """``~/src/qt-graphkit``."""
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        path = "~" + path[len(home) :]
    return shown(path)


def split(path: str) -> tuple[str, str]:
    """(name, folder) of a path in a repository."""
    folder, _, name = path.rpartition("/")
    return name, folder
