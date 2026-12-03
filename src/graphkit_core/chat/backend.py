"""The ``ChatBackend`` protocol and the events a reply streams as (no Qt).

A backend owns its conversation: the Claude backend keeps the API's own message blocks
(tool calls, thinking) so each turn sends them back exactly; a local backend keeps whatever its
server needs. ``send`` runs on a worker thread and yields events as the reply arrives; tools
are called through ``tools`` (on the GUI thread in the app, handled by the bridge), and a
backend should check ``cancel`` between steps and stop early when it is set.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from graphkit_core.tools import Tools


@dataclass(frozen=True)
class TextDelta:
    """More of the reply's text."""

    text: str


@dataclass(frozen=True)
class Notice:
    """A status line for the transcript, not part of the reply (e.g. "continued on <model>")."""

    text: str


@dataclass(frozen=True)
class Finished:
    """The reply is complete. ``reason``: e.g. "done", "stopped", "max_tokens"."""

    reason: str = "done"


@dataclass(frozen=True)
class Failed:
    """The reply could not be completed; ``message`` is shown to the user."""

    message: str


ChatEvent = TextDelta | Notice | Finished | Failed


class ChatBackend(Protocol):
    title: str  # shown in the window, e.g. "Claude (claude-opus-5-5)"

    def send(self, prompt: str, tools: Tools, cancel: threading.Event) -> Iterator[ChatEvent]:
        """Add ``prompt`` to the conversation and stream the reply."""
        ...

    def reset(self) -> None:
        """Forget the conversation."""
        ...

    # Optional: ``close()``, called when the backend is replaced or the window closes, for
    # what a backend holds open (the local LLM's ssh tunnel). Not part of the protocol, so a
    # backend without one needs nothing.
