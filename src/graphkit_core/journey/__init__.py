"""Journeys (experimental; qt-graphkit-app ``docs/journeys.md``): thought experiments about how
the graph view reveals meaning, kept so they can be shown again.

A journey file lists **guesses**: best-guess answers to the open questions of a journey, each
with the view that shows it (a perspective and its parameters, the nodes selected, the panels
shown) and what that view would tell the chat. A host shows one button per guess; pressing
it shows the guess. Discussing what works turns guesses into saved context, code, or things
left to the chat.

**Mutations** (``mutations``): changes of what is in view that a selected node offers (what it
uses, what calls it, what it holds), each a perspective with parameters from the node.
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
from graphkit_core.journey.mutations import (
    Mutation,
    MutationError,
    Mutations,
    Offer,
    bind,
    load_mutations,
    parse_mutations,
)

__all__ = [
    "Mutation",
    "MutationError",
    "Mutations",
    "Offer",
    "bind",
    "load_mutations",
    "parse_mutations",
    "PANELS",
    "Guess",
    "Journey",
    "JourneyError",
    "guess_text",
    "load_journey",
    "parse_journey",
]
