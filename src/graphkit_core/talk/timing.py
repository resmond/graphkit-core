"""When a voice comes to a place in its text (qt-graphkit D53, provisional).

Some speech servers say when each word begins; those times are kept with the recording. For the
others the moment is estimated from the share of characters before it, of the recording's length
if that is known, else of what a voice usually needs.
"""

from __future__ import annotations

import math
import struct
from bisect import bisect_right
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from graphkit_core.talk.text import clean

USUAL = 14.5  # characters a second at a voice's own pace
NEAR = 60  # characters ahead in which a word of the times is looked for

Word = tuple[str, float, float]  # the word, when it begins and ends, in seconds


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


def moments(
    text: str, words: Sequence[Word] = (), length: float = 0.0, pace: float = 1.0
) -> Callable[[int], float]:
    """For a place in ``text`` (a character's number), the second when it is said at ``pace``."""
    size = max(len(text), 1)
    known, low, at = [], text.casefold(), 0
    if len(low) == len(text):  # else a place in one is not the same place in the other
        for word, start, _ in words:
            word = word.casefold()
            if not any(c.isalnum() for c in word):
                continue
            found = low.find(word, at, at + NEAR + len(word))
            if found >= 0 and (not known or start >= known[-1][1]):
                known.append((found, start))
                at = found + len(word)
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
