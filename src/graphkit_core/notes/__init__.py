"""Quick notes and super-notes (qt-graphkit D68), with no Qt and no AI in the loop.

- ``quick``: a **quick note** and its context, the ``Queue`` the design loop reads, and the
  rules by which the app **offers** a note (``Reversal``, ``Failure``);
- ``statement``: **super-notes**' statement, a tree of **points** with a cursor, shaped by
  command words and by hand (several points at once), the checks before it is sent, undo, and
  the **exceptions** a rule could not decide;
- ``folder``: where the notes are kept, and the files of super-notes.

``python -m graphkit_core.notes`` shows the new notes as Markdown (``--take ID...`` marks them
taken into the design loop; ``statement`` shows the statement in progress and the exceptions
by kind). The speech helpers are ``graphkit_core.talk.dictation`` and ``talk.cleaning``.
"""

from graphkit_core.notes.folder import MOODS, Folder, default_folder
from graphkit_core.notes.quick import (
    AROUND,
    SUPER,
    TAGS,
    Activity,
    Failure,
    Note,
    Offer,
    Queue,
    Reversal,
    Rule,
    amend,
    make_note,
    markdown,
    offered,
    revision,
    target_name,
)
from graphkit_core.notes.statement import (
    COMMANDS,
    Exceptions,
    Finding,
    Op,
    Point,
    Statement,
    Undo,
    check,
    kinds,
    label,
    parse,
)

__all__ = [
    "AROUND",
    "COMMANDS",
    "SUPER",
    "TAGS",
    "MOODS",
    "Activity",
    "Exceptions",
    "Failure",
    "Finding",
    "Folder",
    "Note",
    "Offer",
    "Op",
    "Point",
    "Queue",
    "Reversal",
    "Rule",
    "Statement",
    "Undo",
    "amend",
    "check",
    "default_folder",
    "kinds",
    "label",
    "make_note",
    "markdown",
    "offered",
    "parse",
    "revision",
    "target_name",
]
