"""How strongly each word stands out while a text is read (no Qt; qt-graphkit D99).

A window of up to four words glides along with the voice: the next word rises, the one that is heard
is at full strength, and the last two sink. It begins with the first word alone, a moment before
that is heard.

Each word has a level for each stretch of time (``_levels``), and what is shown is their mean over a
short time around now (``EASE``), weighted towards its middle. So every change is smooth, begins a
little before its word and is half done when that is heard, and a word of a few hundredths of a
second passes through as part of one movement. Nothing is remembered: a time gives a picture.
"""

from __future__ import annotations

from collections.abc import Sequence

from graphkit_core.talk.timing import Stretch

NEXT, FULL, LAST, BEFORE = 0.4, 1.0, 0.5, 0.25  # the next word, this one, the last, the one before
EASE = 0.18  # s that a change takes
AHEAD = 0.35  # s: after a pause the next word begins to rise this long before it is heard
SINKS = 0.2  # s between the steps down when no word follows
FAINT = 0.01  # less is not seen

Lit = tuple[int, int, float]  # from this character to before that one, how strongly (0 to 1)


def _share(at: float) -> float:
    """How much of the weight lies before ``at`` (0: the middle, in EASE): a smooth step."""
    x = min(max(at + 0.5, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def _levels(words: Sequence[Stretch], n: int, first: float) -> list[tuple[float, float, float]]:
    """(from, to, level) for the word ``n``, one after the other. ``first``: when the first word may
    begin to rise."""
    word, end = words[n], len(words)
    rises = first if n == 0 else max(words[n - 1].begins, word.begins - AHEAD)
    # it stays at full strength until it is over, in a pause too
    over = word.ends
    if n + 1 < end:
        over = min(max(over, word.begins), words[n + 1].begins)
    last = words[-1].ends

    def step(k: int) -> float:
        """When the word ``k`` after this one is heard, or would be."""
        return words[n + k].begins if n + k < end else last + (n + k - end) * SINKS

    sinks, gone = max(step(2), over), max(step(3), over)
    return [
        (min(rises, word.begins), word.begins, NEXT),
        (word.begins, over, FULL),
        (over, sinks, LAST),
        (sinks, gone, BEFORE),
    ]


def emphasis(words: Sequence[Stretch], now: float, first: float = -AHEAD) -> tuple[Lit, ...]:
    """The words that stand out ``now``, in the order of the text."""
    out = []
    for n, word in enumerate(words):
        if word.begins - AHEAD > now + EASE and n:
            break
        level = sum(
            much * (_share((until - now) / EASE) - _share((since - now) / EASE))
            for since, until, much in _levels(words, n, first)
        )
        if level > FAINT:
            out.append((word.start, word.end, round(min(level, 1.0), 3)))
    return tuple(out)


def alone(parts: Sequence[Stretch], now: float) -> tuple[Lit, ...]:
    """For a voice that is followed by sentences: the one that is heard, and no other."""
    here = next((s for s in parts if s.begins <= now < s.ends), None)
    return ((here.start, here.end, FULL),) if here is not None else ()


__all__ = ["BEFORE", "FULL", "LAST", "NEXT", "Lit", "alone", "emphasis"]
