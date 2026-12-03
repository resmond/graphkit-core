"""Preset for codegraph's Neo4j (github.com/resmond/codegraph): C++/Python facts, the lifted
FreeCAD type system, refactor proposals. The mapping itself is ``codegraph.toml``, a mapping
file like any user's (``graphkit_core.sources.mapping_file``).
"""

from __future__ import annotations

from importlib.resources import files

from graphkit_core.sources.mapping_file import mapping_from_dict

_FILE = files(__package__).joinpath("codegraph.toml")


def _load():
    import tomllib

    return mapping_from_dict(tomllib.loads(_FILE.read_text(encoding="utf-8")), "codegraph.toml")


CODEGRAPH = _load()
