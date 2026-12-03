"""``EchoBackend``: a model-free backend for trying the chat widget and the tool bridge.

- ``/tools`` lists the tools on offer.
- ``/call <name> {json args}`` calls one, e.g. ``/call show {"node_id": "PartDesign::Pad"}``.
- Anything else is echoed back a word at a time, so streaming and Stop can be seen.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator

from graphkit_core.chat.backend import ChatEvent, Failed, Finished, TextDelta
from graphkit_core.tools import Tools

HELP = 'Echo backend (no model). Try /tools, or /call show {"node_id": "PartDesign::Pad"}.'


class EchoBackend:
    title = "Echo (no model)"

    def __init__(self, delay: float = 0.05) -> None:
        self.delay = delay  # seconds between words
        self.history: list[str] = []

    def send(self, prompt: str, tools: Tools, cancel: threading.Event) -> Iterator[ChatEvent]:
        self.history.append(prompt)
        text = prompt.strip()
        if text == "/tools":
            names = [
                f"{s.name}{' (asks first)' if s.needs_approval else ''}: {s.description}"
                for s in tools.specs
            ]
            yield TextDelta("\n".join(names) or "no tools")
        elif text.startswith("/call"):
            parts = text.split(maxsplit=2)
            if len(parts) < 2:
                yield Failed("usage: /call <name> {json args}")
                return
            try:
                args = json.loads(parts[2]) if len(parts) > 2 else {}
            except json.JSONDecodeError as exc:
                yield Failed(f"arguments are not JSON: {exc}")
                return
            outcome = tools.call(parts[1], args)
            yield TextDelta(("error: " if outcome.is_error else "") + outcome.content)
        else:
            for i, word in enumerate(text.split()):
                if cancel.is_set():
                    yield Finished("stopped")
                    return
                yield TextDelta(("" if i == 0 else " ") + word)
                time.sleep(self.delay)
        yield Finished()

    def reset(self) -> None:
        self.history.clear()
