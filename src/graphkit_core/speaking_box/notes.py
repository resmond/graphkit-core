"""The answer box of the speaking box: how high it is and when it folds (no Qt; unit 6, after the
live reviews, 2026-12-31).

A walkthrough's question was answered in the presenter's window only. With this box the speaking
box takes the answer itself, so that a walkthrough needs no second window.

- **It begins as one line that is not in use** (``FOLDED``), with a few words that say what it is
  for. A click on it folds it out to three lines (``OPEN``), and it takes what is typed.
- **The line below the one that is typed is always empty** (``SPARE``): the text scrolls one line
  earlier than it has to. That is calmer to read, and it is where the button that clears the box
  stands: inside the box, where no text ever runs under it.
- **It folds back** when the person leaves it and nothing is in it (``folds``).
- **While an answer is typed, what holds it is twice as wide** (``WIDER``), so that a sentence has
  room; and **the script waits**: the voice stops, the box stays where it is, and nothing goes on
  by itself, until the person is done with it (Enter, or the box is emptied or left).
- **Enter keeps the answer and puts the box away:** it is emptied, one line again at its own width,
  and says "Saved" (``SAVED``). A click takes it up for another note: it is empty, and says
  nothing (``says``). Each Enter adds a note; the last one is the answer that counts. The Clear
  button only empties what is typed.

Enter keeps the answer, Shift+Enter begins a new line; an answer that was typed and not kept is
kept when the question goes. These are the presenter's window's rules too.

- **While something is typed that is not kept, the button that goes on reads "Save"** (``button``;
  2026-12-31: an answer was typed, Next was pressed, and nothing said that it was kept). A click
  on it keeps the note as Enter does and does not go on (``saves``): the box says "Saved", and the
  button reads as before. Emptying the box does the same to the button. Every other way of going
  on (the scriptpath, the space bar, the script by itself) keeps what was typed, as before.
"""

from __future__ import annotations

FOLDED, OPEN = 1, 3  # lines high
SPARE = 1  # of them, while it is open: empty, below the line that is typed
WAITS = "Leave a comment"  # in it, while nothing is
SAVED = "Saved"  # in it, once an answer is kept
WIDER = 2  # times as wide: what holds it, while an answer is typed
CLEAR = "Clear"  # the button in its spare line
CLEAR_TIP = "Empty the box"
SAVE = "Save"  # the button that goes on, while something is typed that is not kept
SAVE_TIP = "Keep what you typed. Press again to go on"


def lines(open_: bool) -> int:
    """How many lines high it is."""
    return OPEN if open_ else FOLDED


def typed(open_: bool) -> int:
    """How many of them take text."""
    return OPEN - SPARE if open_ else FOLDED


def says(kept: str, open_: bool = False) -> str:
    """What stands in it while nothing is typed: as one line, that an answer is kept or what it
    is for; taken up for a note, nothing."""
    if open_:
        return ""
    return SAVED if kept.strip() else WAITS


def width(usual: float, typing: bool) -> float:
    """How wide what holds it is."""
    return usual * WIDER if typing else usual


def folds(text: str, in_use: bool) -> bool:
    """Whether it is one line again: nobody types in it, and nothing is in it."""
    return not in_use and not text.strip()


def saves(typed: str, kept: str = "") -> bool:
    """Whether the button that goes on keeps the answer first, and does not go on: something is
    typed, and it is not what is kept."""
    text = typed.strip()
    return bool(text) and text != kept.strip()


def button(goes_on: str, typed: str, kept: str = "") -> str:
    """What the button that goes on reads."""
    return SAVE if saves(typed, kept) else goes_on


__all__ = [
    "CLEAR",
    "CLEAR_TIP",
    "FOLDED",
    "OPEN",
    "SAVE",
    "SAVED",
    "SAVE_TIP",
    "SPARE",
    "WAITS",
    "WIDER",
    "button",
    "folds",
    "lines",
    "saves",
    "says",
    "typed",
    "width",
]
