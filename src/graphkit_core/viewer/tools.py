"""The viewer's tools (no Qt): a model publishes a Markdown page to the app's viewer panel and
reads back what happened since (``viewer.model``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from graphkit_core.tools import ToolSpec, Words, detail, grouped, named
from graphkit_core.viewer.model import TEMPLATE, Views

NAME = {
    "type": "string",
    "description": "The view's name (lower case, digits, '-'); default 'cypher'.",
}


def view_tools(
    views: Callable[[], Views],
    author: Callable[[], str] = lambda: "",
    made_with: Callable[[], str] = lambda: "",
) -> list[ToolSpec]:
    def publish_view(
        markdown: str, title: str = "", name: str = "cypher", work_item: str = ""
    ) -> dict[str, Any]:
        return views().publish(markdown, name, title, work_item, author(), made_with())

    def read_view(name: str = "cypher") -> dict[str, Any]:
        return views().read(name)

    def _publish_view_words(a: Any) -> Words:
        title = a.get("title") or a.get("name", "cypher")
        first = next((x for x in a["markdown"].splitlines() if x.strip()), "")
        lines = len(a["markdown"].splitlines())
        where = "a work item keeps it" if a.get("work_item") else ""
        return Words(
            f"Show the page {named(title)} in the viewer?",
            "Show the page",
            details=detail(starts=first, lines=lines, also=where),
        )

    return grouped(
        "viewer",
        [
            ToolSpec(
                "publish_view",
                "Show a Markdown page in the app's viewer panel, beside the graph: the person "
                "reads it formatted, or switches to the Cypher text (the ```cypher blocks) to "
                "edit. Publish the whole page each time, as authoring goes on; each one is kept "
                "as a new version (with work_item: in that work item's views/, else a cache). "
                "Call read_view first when the person may have edited it or worked in the "
                "graph. A page for a query follows this template:\n\n" + TEMPLATE,
                publish_view,
                {
                    "type": "object",
                    "properties": {
                        "markdown": {"type": "string"},
                        "title": {"type": "string", "description": "A few words, for its history."},
                        "name": NAME,
                        "work_item": {
                            "type": "string",
                            "description": "Keep it in this work item.",
                        },
                    },
                    "required": ["markdown"],
                    "additionalProperties": False,
                },
                effect="write",
                needs_approval=True,
                words=_publish_view_words,
            ),
            ToolSpec(
                "read_view",
                "The page the viewer shows and what happened since it was published: the "
                "person's mode (formatted or Cypher text), their edited Cypher if they changed "
                "it, and events (nodes selected in the graph, queries run, edits). Answer them "
                "in the next page you publish.",
                read_view,
                {
                    "type": "object",
                    "properties": {"name": NAME},
                    "additionalProperties": False,
                },
            ),
        ],
    )
