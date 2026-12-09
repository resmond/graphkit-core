"""Journeys (experimental; qt-graphkit-app ``docs/journeys.md``): thought experiments about how
the graph view reveals meaning, kept so they can be shown again.

A journey file lists **guesses**: best-guess answers to the open questions of a journey, each
with the view that shows it (a perspective and its parameters, the nodes selected, the panels
shown) and what that view would tell the chat. A host shows one button per guess; pressing
it shows the guess. Discussing what works turns guesses into saved context, code, or things
left to the chat.
"""

from graphkit_core.journey.format import (
    PANELS,
    Guess,
    Journey,
    JourneyError,
    guess_text,
    load_journey,
    parse_journey,
)

__all__ = [
    "PANELS",
    "Guess",
    "Journey",
    "JourneyError",
    "guess_text",
    "load_journey",
    "parse_journey",
]
