"""A source's probed schema, cached as JSON so probes run once per load (qt-graphkit D35).

A cached schema is used while its revision matches the source's (when the source knows its
revision); otherwise it is probed again.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from graphkit_core.schema.model import Schema


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "source"


class SchemaStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def path(self, source: str, project: str = "") -> Path:
        name = _slug(source) + (f"--{_slug(project)}" if project else "")
        return self.root / f"{name}.schema.json"

    def load(self, source: str, project: str = "", revision: str = "") -> Schema | None:
        """The cached schema, or None if there is none, it cannot be read, or it was probed
        at another revision than ``revision`` (when given)."""
        path = self.path(source, project)
        try:
            schema = Schema.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if revision and schema.revision != revision:
            return None
        return schema

    def save(self, schema: Schema) -> Path:
        path = self.path(schema.source, schema.project)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(schema.to_dict(), indent=1), encoding="utf-8")
        tmp.replace(path)
        return path
