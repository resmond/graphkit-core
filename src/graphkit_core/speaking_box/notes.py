"""The answer box of the speaking box: how high it is and when it folds (no Qt; unit 6, after the
live reviews, 2026-12-31).

A walkthrough's question was answered in the presenter's window only. With this box the speaking
box takes the answer itself, so that a walkthrough needs no second window.

- **It begins as one line that is not in use** (``FOLDED``), with a few words that say what it is
  for. A click on it folds it out to three lines (``OPEN``), and it takes what is typed.
- **The line below the one that is typed is always empty** (``SPARE``): the text scrolls one line
  earlier than it has to. That is calmer to read, and it is where the button that clears the box
  stands: inside the box, where no text ever runs under it.
- **It folds back** when the person leaves it and nothing is in it (``folds``). With an answer in
  it, it stays open.

Enter keeps the answer, Shift+Enter begins a new line; an answer that was typed and not kept is
kept when the question goes. These are the presenter's window's rules too.
"""

from __future__ import annotations

FOLDED, OPEN = 1, 3  # lines high
SPARE = 1  # of them, while it is open: empty, below the line that is typed
WAITS = "Leave a comment"  # in it, while nothing is
CLEAR = "Clear"  # the button in its spare line
CLEAR_TIP = "Empty the box; an answer that was kept is taken back"


def lines(open_: bool) -> int:
    """How many lines high it is."""
    return OPEN if open_ else FOLDED


def typed(open_: bool) -> int:
    """How many of them take text."""
    return OPEN - SPARE if open_ else FOLDED


def folds(text: str, in_use: bool) -> bool:
    """Whether it is one line again: nobody types in it, and nothing is in it."""
    return not in_use and not text.strip()


__all__ = ["CLEAR", "CLEAR_TIP", "FOLDED", "OPEN", "SPARE", "WAITS", "folds", "lines", "typed"]
