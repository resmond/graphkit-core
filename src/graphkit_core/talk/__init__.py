"""Talking with an agent beside the window (no Qt, qt-graphkit D40): what the app says aloud, what
it hears, and whether a click marks something.

- ``controls``: the three rows (Speaking, Listening, Selecting), their choices and rules.
- ``text``: Markdown as text to be said.
- ``speech``: this computer's own voice (``Voice``), through ``spd-say``.
- ``voices``: the voices of the settings, a command or a server each (D42); ``making`` asks one for
  a recording, ``recordings`` keeps it, ``players`` plays it.
- ``speaker``: which of them says a line, and what may be sent to whom.
- ``timing``: when a voice comes to a word, from the recording's word times or estimated (D53).
- ``ahead``: the recordings of many lines, made before they are wanted (D49).
- ``proof``: whether a voice said every line, heard back by a speech server.
- ``hearing``: the recogniser, a recorder command and a speech server (D51).
- ``capture``: the line of the capture window, where what was heard waits for Go (D51).
- ``triggers``: words that do something when they are said by themselves (D52, D54).
- ``log``: what was said, kept on this computer.
"""

from graphkit_core.talk.ahead import Ahead
from graphkit_core.talk.capture import Capture, HeardLog
from graphkit_core.talk.controls import (
    ACTIVITIES,
    ALL,
    CHOICES,
    DETAILS,
    HEARING,
    IDLE,
    LISTENING,
    MORE,
    NO_RECOGNISER,
    OFF,
    ON,
    ONCE,
    ROWS,
    SAID,
    SELECTING,
    SILENT,
    SPEAKING,
    STOP_READING,
    SUMMARY,
    TALKING,
    WORKING,
    Aloud,
    Ears,
    Place,
    Recogniser,
    Row,
    Talk,
    speaks_at_start,
)
from graphkit_core.talk.hearing import Hearing, HearingConfig
from graphkit_core.talk.log import Preferences, SpokenLog
from graphkit_core.talk.players import FoundPlayer, Player
from graphkit_core.talk.recordings import Recordings
from graphkit_core.talk.speaker import NO_VOICE, Line, Speaker
from graphkit_core.talk.speech import PACES, RATES, SpdSay, Voice, pace_of, rate_of
from graphkit_core.talk.text import speakable
from graphkit_core.talk.voices import COMPUTER, VoiceConfig, read_order, read_voices

__all__ = [
    "ACTIVITIES",
    "ALL",
    "Ahead",
    "Aloud",
    "CHOICES",
    "COMPUTER",
    "Capture",
    "DETAILS",
    "Ears",
    "FoundPlayer",
    "HEARING",
    "HeardLog",
    "Hearing",
    "HearingConfig",
    "IDLE",
    "LISTENING",
    "Line",
    "MORE",
    "NO_RECOGNISER",
    "NO_VOICE",
    "OFF",
    "ON",
    "ONCE",
    "PACES",
    "Place",
    "Player",
    "Preferences",
    "RATES",
    "ROWS",
    "SAID",
    "Recogniser",
    "Recordings",
    "Row",
    "SELECTING",
    "SILENT",
    "SPEAKING",
    "STOP_READING",
    "SUMMARY",
    "SpdSay",
    "Speaker",
    "SpokenLog",
    "TALKING",
    "Talk",
    "Voice",
    "VoiceConfig",
    "WORKING",
    "pace_of",
    "rate_of",
    "read_order",
    "read_voices",
    "speakable",
    "speaks_at_start",
]
