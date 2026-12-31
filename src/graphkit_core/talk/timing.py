"""When a voice comes to a place in its text (unit 3 of the live reviews, the words that follow the
voice; qt-graphkit D53, D98).

Some speech servers say when each word begins; those times are kept with the recording. For the
others the moment is estimated from the share of characters before it, of the recording's length
if that is known, else of what a voice usually needs.

``stretches`` cuts a text for the eye to follow (qt-graphkit D98): into its words where the
voice told their times, else into its sentences, since an estimated time is too far off for a word.
"""

from __future__ import annotations

import math
import re
import struct
from bisect import bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graphkit_core.talk.text import clean

USUAL = 14.5  # characters a second at a voice's own pace
NEAR = 60  # characters ahead in which a word of the times is looked for

TOLD = 0.5  # the share of a text's words whose times must be known to follow it word by word

Word = tuple[str, float, float]  # the word, when it begins and ends, in seconds


@dataclass(frozen=True)
class Stretch:
    """A part of a text, from the character ``start`` to before ``end``, and when it is said."""

    start: int
    end: int
    begins: float
    ends: float


def read_words(data: Any) -> tuple[Word, ...]:
    """Word times from a server's answer or the library's file; none if they make no sense."""
    out: list[Word] = []
    if not isinstance(data, list):
        return ()
    for e in data:
        try:
            word, start, end = (
                (e["word"], e["start_time"], e["end_time"]) if isinstance(e, dict) else e
            )
            start, end = max(float(start), 0.0), float(end)
        except (KeyError, TypeError, ValueError):
            return ()
        if not math.isfinite(start + end):
            return ()
        out.append((clean(str(word)), round(start, 3), round(end, 3)))
    return tuple(out)


def _found(text: str, words: Sequence[Word]) -> list[tuple[int, float, float]]:
    """Where in ``text`` the words are, with their times, for those that are there as said."""
    known, low, at = [], text.casefold(), 0
    if len(low) != len(text):  # a place in one is not the same place in the other
        return []
    for word, start, end in words:
        word = word.casefold()
        if not any(c.isalnum() for c in word):
            continue
        found = low.find(word, at, at + NEAR + len(word))
        if found >= 0 and (not known or start >= known[-1][1]):
            known.append((found, start, end))
            at = found + len(word)
    return known


def by_word(text: str, words: Sequence[Word]) -> bool:
    """Whether the voice told enough to follow ``text`` word by word."""
    starts = {place for place, _, _ in _found(text, words)}
    cut = _cut(text)
    return sum(start in starts for start, _ in cut) >= TOLD * max(len(cut), 1)


def _cut(text: str) -> list[tuple[int, int]]:
    """Its words with their hyphens and apostrophes, without the marks around them."""
    return [m.span() for m in re.finditer(r"\w+(?:[^\w\s]+\w+)*", text)]


def stretches(
    text: str, words: Sequence[Word] = (), length: float = 0.0, pace: float = 1.0
) -> tuple[Stretch, ...]:
    """The parts of ``text`` one after the other, as they are said at ``pace``: its words, or its
    sentences if too few of the words' times are known."""
    moment = moments(text, words, length, pace)
    ends = {place: end / pace for place, _, end in _found(text, words)}
    cut = _cut(text)
    if not by_word(text, words):
        cut = [m.span() for m in re.finditer(r"\S.*?(?:[.!?…]+[\"')\]”’»]*(?=\s)|$)", text)]
        ends = {}
    out = []
    for n, (start, end) in enumerate(cut):
        after = moment(cut[n + 1][0] if n + 1 < len(cut) else len(text))
        whole = not any(start < place < end for place in ends)  # else it was told in parts
        until = min(ends[start], after) if whole and start in ends else after
        out.append(Stretch(start, end, moment(start), max(until, moment(start))))
    return tuple(out)


def moments(
    text: str, words: Sequence[Word] = (), length: float = 0.0, pace: float = 1.0
) -> Callable[[int], float]:
    """For a place in ``text`` (a character's number), the second when it is said at ``pace``."""
    size = max(len(text), 1)
    known = [(place, start) for place, start, _ in _found(text, words)]
    if known:
        end = max(words[-1][2], known[-1][1])
        if known[0][0] > 0:
            known.insert(0, (0, 0.0))
        known.append((max(size, known[-1][0] + 1), end))
    else:
        known = [(0, 0.0), (size, length or size / USUAL)]
    places = [p for p, _ in known]

    def moment(place: int) -> float:
        i = min(max(bisect_right(places, place) - 1, 0), len(known) - 2)
        (p0, t0), (p1, t1) = known[i], known[i + 1]
        share = min(max((place - p0) / (p1 - p0), 0.0), 1.0)
        return (t0 + share * (t1 - t0)) / pace

    return moment


# ---- how long a recording is -----------------------------------------------------------------
_RATES = {  # kbit/s of layer 3, by version
    1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}


def seconds_of(path: Path) -> float:
    """The length of a WAV file, or of an MP3 file with one bit rate (from its first frame); 0 if
    it cannot be told."""
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(65536)
    except OSError:
        return 0.0
    if head[8:12] == b"WAVE":
        fmt, data = head.find(b"fmt "), head.find(b"data")
        if fmt < 0 or data < 0 or len(head) < fmt + 20:
            return 0.0
        per_second = struct.unpack_from("<I", head, fmt + 16)[0]
        # a server that streams does not know the size beforehand: the file's counts
        return (size - data - 8) / per_second if per_second else 0.0
    start = 0
    if head[:3] == b"ID3" and len(head) > 10:
        start = 10 + sum((b & 0x7F) << s for b, s in zip(head[6:10], (21, 14, 7, 0), strict=True))
    if start > len(head) - 4:
        return 0.0
    at = next((i for i in range(start, len(head) - 4) if _frame(head[i : i + 4])), None)
    return (size - at) * 8 / (_frame(head[at : at + 4]) * 1000) if at is not None else 0.0


def _frame(b: bytes) -> int:
    """The bit rate (kbit/s) in an MP3 frame's first bytes; 0: they are none."""
    if b[0] != 0xFF or b[1] & 0xE6 != 0xE2 or b[1] & 0x18 == 0x08:  # layer 3, a known version
        return 0
    rate = b[2] >> 4
    return _RATES[1 if b[1] & 0x18 == 0x18 else 2][rate] if rate < 15 else 0
