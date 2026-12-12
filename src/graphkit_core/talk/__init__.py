"""Talking with an agent beside the window (no Qt, qt-graphkit D40): what the app says aloud, what
it hears, and whether a click marks something.

- ``controls``: the three rows (Speaking, Listening, Selecting), their choices and rules.
- ``text``: Markdown as text to be said.
- ``speech``: the voices (``Voice``); the first is this computer's own, through ``spd-say``.
- ``log``: what was said, kept on this computer.
"""

from graphkit_core.talk.controls import (
    ACTIVITIES,
    CHOICES,
    HEARING,
    IDLE,
    LISTENING,
    NO_RECOGNISER,
    NO_VOICE,
    OFF,
    ON,
    ONCE,
    ROWS,
    SELECTING,
    SPEAKING,
    TALKING,
    WORKING,
    Ears,
    Recogniser,
    Row,
    Talk,
)
from graphkit_core.talk.log import SpokenLog
from graphkit_core.talk.speech import RATES, SpdSay, Voice
from graphkit_core.talk.text import speakable

__all__ = [
    "ACTIVITIES",
    "CHOICES",
    "HEARING",
    "IDLE",
    "LISTENING",
    "NO_RECOGNISER",
    "NO_VOICE",
    "OFF",
    "ON",
    "ONCE",
    "RATES",
    "ROWS",
    "SELECTING",
    "SPEAKING",
    "TALKING",
    "WORKING",
    "Ears",
    "Recogniser",
    "Row",
    "SpdSay",
    "SpokenLog",
    "Talk",
    "Voice",
    "speakable",
]
