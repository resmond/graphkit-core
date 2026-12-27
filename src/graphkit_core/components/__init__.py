"""Components described in one set of words, and an engine that arranges them (no UI toolkit;
qt-graphkit D88).

A **component** is a card or a panel: one kind. What the engine reads about it is its
**description** (``describe``), the block ``describes`` of its MWidget spec, in the words of the
term sheet (``words``). The engine keeps the **situation** (which component the person works in
and how, who leads), is told of **events** in one shape (what happened, in which component, by
whom, through what) and answers each with **verbs** for the host, saying which **operation** gave
each and what must be said because a change was refused. An operation is Python, says what it
needs and what it gives, and names no component. A **value** a rule can change carries who set it
and, when the person set it by hand, what releases it (``values``).

This is about arranging attention and room only. What one widget reads to fill itself has no
word here; neither have content states, lineage or the inside of the graph view.
"""

from graphkit_core.components.describe import DescribeError, Description, read
from graphkit_core.components.described import Components
from graphkit_core.components.engine import Answer, Engine, Said, Verb
from graphkit_core.components.events import Event
from graphkit_core.components.operations import (
    ON_A_DESK,
    OPERATIONS,
    Give,
    Now,
    Operation,
    operation,
)
from graphkit_core.components.situation import Situation
from graphkit_core.components.values import Value, Values, refusal

__all__ = [
    "ON_A_DESK",
    "OPERATIONS",
    "Answer",
    "Components",
    "DescribeError",
    "Description",
    "Engine",
    "Event",
    "Give",
    "Now",
    "Operation",
    "Said",
    "Situation",
    "Value",
    "Values",
    "Verb",
    "operation",
    "read",
    "refusal",
]
