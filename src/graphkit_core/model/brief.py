"""Values cut for showing. Facts are kept whole (D56); a text for a person or a prompt need
not be, so whoever shows a value cuts it here, at the last moment."""

from __future__ import annotations

from typing import Any

MAX_CHARS = 200  # of a text
MAX_ITEMS = 8  # of a list


def brief(value: Any) -> Any:
    """``value`` as it is when it is short, else its beginning and a sign that there is more."""
    if isinstance(value, list | tuple) and len(value) > MAX_ITEMS:
        value = [*value[:MAX_ITEMS], f"... {len(value) - MAX_ITEMS} more"]
    text = str(value)
    return text[:MAX_CHARS] + "..." if len(text) > MAX_CHARS else value
