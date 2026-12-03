"""Ready-made ``Neo4jMapping``s for known graph schemas, by name."""

from graphkit_core.sources.presets.codegraph import CODEGRAPH

PRESETS = {CODEGRAPH.name: CODEGRAPH}

__all__ = ["CODEGRAPH", "PRESETS"]
