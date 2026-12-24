"""An MWidget card's state, from its presence (qt-graphkit D63 and D48, both provisional).

A card stands over the window. *When* it opens and recedes is ``graphkit_core.presence``: the
pointer comes near, a key, a guide pointing into it, its pin, time. *What it shows* is named by
the MWidget states:

- **label**: it rests as one line that says what matters (presence: resting);
- **peek**: open for a moment, because the pointer, a key or a guide woke it (near or presented,
  not pinned): it goes back to its label by itself;
- **open**: open until the person lets it go (pinned);
- **expanded**: its editor is open (the person is changing its layout).

Hidden (not in the window at all) is no state of the card: it is ``None``. Only label and open are
kept between runs (``KEPT_STATES``): the pin.
"""

from __future__ import annotations

from dataclasses import replace

from graphkit_core.presence import HIDDEN, RESTING, TALK, TYPES, Presence, Traits

LABEL, PEEK, OPEN, EXPANDED = "label", "peek", "open", "expanded"
CARD: Traits = TYPES["tool"]  # a card is used for a moment, beside the work
# Opened only when asked (a click on its label, a key, a guide), as the talk panel is: the
# controls along the bottom of the window (D72), which a passing pointer must not open.
ASKED: Traits = replace(TALK, always_shows=())


def card_state(presence: Presence, editing: bool = False) -> str | None:
    """The card's state now; ``editing``: its editor is open."""
    if presence.state == HIDDEN:
        return None
    if editing:
        return EXPANDED
    if presence.pinned:
        return OPEN
    return LABEL if presence.state == RESTING else PEEK


def kept_state(presence: Presence) -> str:
    """What is kept for the next run: open while pinned, else its label."""
    return OPEN if presence.pinned else LABEL


def pinned_by(kept: str) -> bool:
    """Whether a kept state pins the card (expanded is kept as open)."""
    return kept in (OPEN, EXPANDED)
