"""Exhibits (decision D41; no UI toolkit): something shown so that a person and an agent can look
at it, point at it and comment on it, never changing it.

- ``places``: the text that says where (``lines=1757-1759``).
- ``model``: the exhibit, its origin, the part shown, its shades.
- ``page``: a code exhibit as HTML for a simple page widget.
- ``sources``: files at a revision from the checkouts, and how versions compare.
- ``comments``: saved comments, and finding their place again after a change.
- ``desk``: what is open; ``tools``: the agent's verbs on it.
"""

from graphkit_core.exhibit.comments import Author, Comment, CommentError, CommentStore
from graphkit_core.exhibit.desk import Desk, Look
from graphkit_core.exhibit.model import Exhibit, ExhibitError, Origin, Shade, code_exhibit
from graphkit_core.exhibit.places import Lines, PlaceError, parse_place
from graphkit_core.exhibit.sources import Checkouts
from graphkit_core.exhibit.tools import exhibit_tools

__all__ = [
    "Author",
    "Checkouts",
    "Comment",
    "CommentError",
    "CommentStore",
    "Desk",
    "Exhibit",
    "ExhibitError",
    "Lines",
    "Look",
    "Origin",
    "PlaceError",
    "Shade",
    "code_exhibit",
    "exhibit_tools",
    "parse_place",
]
