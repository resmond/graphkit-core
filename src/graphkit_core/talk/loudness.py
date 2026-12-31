"""How loud a recording is from moment to moment, for a mark that moves with the voice (no Qt;
unit 3 of the live reviews, qt-graphkit D102).

A sound file with plain 16 bit samples (WAV) is cut into steps of ``STEP`` seconds. The level of
each is measured against the loud parts of the same recording, so a quiet voice moves the mark as
much as a loud one. It rises quickly and falls slowly, as the eye likes it. Of another kind of
file nothing is known (an empty result), and the caller shows only that somebody speaks.
"""

from __future__ import annotations

import math
import struct
import sys
from array import array
from collections.abc import Sequence
from pathlib import Path

STEP = 0.04  # s
ENOUGH = 6000  # samples a second that are looked at: more tell nothing new about loudness
LOUD = 0.95  # the level that this share of the sounding steps stays under is full strength
FLOOR = 0.05  # of that: less is silence
RISES, FALLS = 0.7, 0.3  # how much of the way to a new level each step goes


def loudness(path: Path) -> tuple[float, ...]:
    """A level from 0 to 1 for each step; empty if the file cannot be looked at."""
    try:
        data = path.read_bytes()
    except OSError:
        return ()
    fmt, at = data.find(b"fmt ", 0, 65536), data.find(b"data", 0, 65536)
    if data[8:12] != b"WAVE" or fmt < 0 or at < 0 or len(data) < fmt + 24:
        return ()
    kind, channels, rate = struct.unpack_from("<HHI", data, fmt + 8)
    if kind != 1 or not channels or not rate or struct.unpack_from("<H", data, fmt + 22)[0] != 16:
        return ()
    # a server that streams does not know the size beforehand: to the file's end
    samples = array("h", data[at + 8 : len(data) - (len(data) - at - 8) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    wide, every = max(round(rate * STEP), 1) * channels, channels * max(rate // ENOUGH, 1)
    raw = []
    for start in range(0, len(samples), wide):
        some = samples[start : start + wide : every]
        raw.append(math.sqrt(sum(x * x for x in some) / len(some)))
    heard = sorted(x for x in raw if x > FLOOR * max(raw))
    if not heard:
        return (0.0,) * len(raw)
    full, out, now = heard[int(LOUD * (len(heard) - 1))], [], 0.0
    for level in raw:
        share = min(level / full, 1.0)
        aim = share if share > FLOOR else 0.0
        now += (aim - now) * (RISES if aim > now else FALLS)
        out.append(round(now, 3))
    return tuple(out)


def level_at(levels: Sequence[float], second: float) -> float:
    """The level at this second of the recording, between its steps too; 0 before and after it."""
    place = second / STEP - 0.5  # a step's level stands for its middle
    n = math.floor(place)
    if n < -1 or n >= len(levels):
        return 0.0
    here = levels[n] if n >= 0 else 0.0
    after = levels[n + 1] if n + 1 < len(levels) else 0.0
    return here + (after - here) * (place - n)


__all__ = ["STEP", "level_at", "loudness"]
