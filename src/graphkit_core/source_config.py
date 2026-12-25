"""Source config (no Qt): the built-in demo source plus those in the user's local config.

Hosts offer these in their own way (qt-graphkit-app's Source menu). Kinds other than ``neo4j``
come from plug-ins, which add a reader with ``register_kind`` (qt-graphkit-app registers
LinuxCNC's ``hal``).

The config is the user's own file, never in a repo (it says where a database is and how to get
its password)::

    # ~/.config/qt-graphkit-app/sources.toml  (or $QT_GRAPHKIT_APP_CONFIG)
    [sources.codegraph]
    kind = "neo4j"
    uri = "bolt://neo4j.example.lan:7687"
    preset = "codegraph"              # or: mapping = "~/maps/movies.toml" (a mapping file)
    write = false                     # true: allow the edits the mapping's [write] lists
    query_defaults = { project = "freecad" }   # override the mapping's [defaults] (optional)
    # prints "user/password" or "NEO4J_AUTH=user/password" (or the password alone, with user=)
    auth_command = "ssh dbhost grep ^NEO4J_AUTH /srv/neo4j/.env"
    start = { query = "class_callers", name = "PartDesign::FeatureExtrude" }
    # or a perspective, with its parameters: start = { perspective = "~/views/overview.toml" }
    # checkouts the graph was read from, by project, for the read-only text viewer. Work items and
    # saved perspectives are kept with the first (or with query_defaults' project)
    # (a single checkout: checkout = "~/src/FreeCAD")
    checkouts = { freecad = "~/src/FreeCAD", openscad = "~/src/openscad" }
    # model jobs' results collections about this graph (run directories), for lenses (D26),
    # and where the person's verdicts on them are written (default: inside each run)
    results = "~/.cache/codegraph/llm-runs"          # or a list of folders
    reviews = "~/src/codegraph/annotations/reviews"  # optional
    # proposed changes to judge, one file each (``graphkit_core.review``, D45); the verdicts go
    # into ``reviews/`` in the same folder
    changes = "~/work/changes"        # optional
    # guide scripts to start in the app, one file each (``graphkit_core.sequence.script``, D49)
    scripts = "~/work/scripts"        # optional

    [sources.mill]
    kind = "hal"                      # a LinuxCNC HAL configuration, read from its files
    ini = "~/linuxcnc/configs/mill/mill.ini"     # or: files = ["a.hal", "b.hal"]
    hallib = "~/src/linuxcnc/lib/hallib"         # where LIB:name files are (optional)
    linuxcnc_src = "~/src/linuxcnc"              # pin directions and types from a checkout
    start = { query = "thread", name = "servo-thread" }   # default: the overview

A password in the file itself is refused: keep it where it already lives.

The same file lists local model servers for the Chat menu (``local_llm.LocalLLMConfig``)::

    [llm.local]
    url = "http://127.0.0.1:8080/v1"  # OpenAI-compatible: llama.cpp server, vLLM, ...
    tools = true                      # offer the graph tools
    timeout = 900                     # seconds to wait for a token
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphkit_core.local_llm import LLMConfigError, LocalLLMConfig
from graphkit_core.model import Edge, EdgeType, Graph, Node, NodeType, TypeRegistry
from graphkit_core.node_text import SourceText, TableText, TextProvider, Texts
from graphkit_core.sources import GraphSource, InMemorySource, SourceDescription

DEMO_TYPES = TypeRegistry(
    [
        NodeType("DocumentObjectType", "Object type", style={"color": "#3a6ea5"}),
        NodeType("PropertyType", "Property type", style={"color": "#5a8a3a"}),
        NodeType("Function", "Function", style={"color": "#a06030"}),
    ],
    [
        EdgeType("DERIVES_FROM"),
        EdgeType("DECLARES_PROPERTY"),
        EdgeType("CONTAINS"),
        EdgeType("CALLS"),
    ],
)


def demo_source() -> InMemorySource:
    """A small PartDesign-shaped graph, named after FreeCAD's real types (226841e6cd)."""
    g = Graph()
    types = {
        "App::DocumentObject": None,
        "App::GeoFeature": "App::DocumentObject",
        "Part::Feature": "App::GeoFeature",
        "PartDesign::Feature": "Part::Feature",
        "PartDesign::FeatureAddSub": "PartDesign::Feature",
        "PartDesign::ProfileBased": "PartDesign::FeatureAddSub",
        "PartDesign::FeatureExtrude": "PartDesign::ProfileBased",
        "PartDesign::Pad": "PartDesign::FeatureExtrude",
        "PartDesign::Pocket": "PartDesign::FeatureExtrude",
    }
    for name in types:
        g.add_node(Node(name, "DocumentObjectType", name, {"origin": "cpp"}))
    for name, parent in types.items():
        if parent:
            g.add_edge(Edge(f"{name}>{parent}", "DERIVES_FROM", name, parent))
    for prop in ["App::PropertyLength", "App::PropertyVector", "App::PropertyBool"]:
        g.add_node(Node(prop, "PropertyType", prop))
    props = [
        ("PartDesign::FeatureExtrude", "Length", "App::PropertyLength"),
        ("PartDesign::FeatureExtrude", "Direction", "App::PropertyVector"),
        ("PartDesign::FeatureExtrude", "AlongSketchNormal", "App::PropertyBool"),
        ("PartDesign::Pad", "Length", "App::PropertyLength"),
        ("PartDesign::Pocket", "Length", "App::PropertyLength"),
    ]
    for owner, name, ptype in props:
        g.add_edge(Edge(f"{owner}.{name}", "DECLARES_PROPERTY", owner, ptype, {"name": name}))
    for fn, owner in [
        ("PartDesign::Pad::execute", "PartDesign::Pad"),
        ("PartDesign::Pocket::execute", "PartDesign::Pocket"),
        ("PartDesign::FeatureExtrude::buildExtrusion", "PartDesign::FeatureExtrude"),
    ]:
        g.add_node(Node(fn, "Function", fn.rsplit("::", 1)[-1] + "()", {"class": owner}))
        g.add_edge(Edge(f"{owner}/{fn}", "CONTAINS", owner, fn))  # class -> member, as codegraph
    for caller in ["PartDesign::Pad::execute", "PartDesign::Pocket::execute"]:
        callee = "PartDesign::FeatureExtrude::buildExtrusion"
        g.add_edge(Edge(f"{caller}>{callee}", "CALLS", caller, callee))
    return InMemorySource(g, DEMO_TYPES, name="demo: PartDesign types")


@dataclass(frozen=True)
class Start:
    """What a source shows when opened: seeds, a named query with its parameters, or a
    perspective (its file) with its parameters."""

    seeds: tuple[str, ...] = ()
    query: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    perspective: Path | None = None


@dataclass(frozen=True)
class SourceEntry:
    factory: Callable[[], GraphSource]  # called when chosen, so nothing connects at start-up
    start: Start = Start()
    home: Path | None = None  # the source's own files, if any (where work items are looked for)
    # what it offers (named queries, types), read without connecting; None: only by opening it
    describe: Callable[[], SourceDescription] | None = None
    results: tuple[Path, ...] = ()  # folders of results collections about this graph (lenses)
    reviews: Path | None = None  # where verdicts on them are written (None: in each run)
    changes: Path | None = None  # a folder of proposed changes to judge (D45)
    scripts: Path | None = None  # a folder of guide scripts to start in the app (D49)
    checkouts: Mapping[str, Path] = field(default_factory=dict)  # by project ("*": any)
    # the text a node stands for (the text viewer), from the opened source; None: no text
    text: Callable[[GraphSource], TextProvider] | None = None


BUILTIN: dict[str, SourceEntry] = {
    "demo": SourceEntry(
        demo_source, Start(seeds=("PartDesign::Pad",)), describe=lambda: demo_source().describe()
    ),
}


class ConfigError(ValueError):
    pass


def config_path() -> Path:
    env = os.environ.get("QT_GRAPHKIT_APP_CONFIG")
    return Path(env) if env else Path.home() / ".config" / "qt-graphkit-app" / "sources.toml"


def command_auth(command: str, user: str | None = None) -> Callable[[], tuple[str, str]]:
    """Credentials from a command's output, read when the source connects (never stored)."""

    def auth() -> tuple[str, str]:
        out = subprocess.run(
            shlex.split(command), capture_output=True, text=True, check=True, timeout=30
        ).stdout.strip()
        value = out.partition("=")[2] if "=" in out.split("/", 1)[0] else out
        value = value.strip().strip("\"'")
        if user is not None:
            return user, value
        name, sep, password = value.partition("/")
        if not sep:
            raise ConfigError("auth_command printed no user/password; set user = ...")
        return name, password

    return auth


def neo4j_entry(name: str, cfg: Mapping[str, Any]) -> SourceEntry:
    if "password" in cfg:
        raise ConfigError(f"[sources.{name}]: no passwords in the config; use auth_command")
    for key in ("uri", "auth_command"):
        if key not in cfg:
            raise ConfigError(f"[sources.{name}]: missing {key}")
    if ("preset" in cfg) == ("mapping" in cfg):
        raise ConfigError(f"[sources.{name}]: give either preset or mapping")
    if not isinstance(cfg.get("write", False), bool):
        raise ConfigError(f"[sources.{name}]: write is true or false")
    if not isinstance(cfg.get("query_defaults", {}), dict):
        raise ConfigError(
            f'[sources.{name}]: query_defaults is a table, e.g. {{project = "freecad"}}'
        )

    checkouts = checkouts_of(name, cfg)

    def mapping() -> Any:
        from graphkit_core.sources import load_mapping
        from graphkit_core.sources.presets import PRESETS

        if "mapping" in cfg:
            return load_mapping(Path(cfg["mapping"]).expanduser())
        return PRESETS[cfg["preset"]]

    def describe() -> SourceDescription:
        """The mapping's queries and types: no connection, no password."""
        m = mapping()
        return SourceDescription(m.name, m.types(), queries=tuple(q.spec for q in m.queries))

    def factory() -> GraphSource:
        from graphkit_core.sources import Neo4jSource

        auth = command_auth(cfg["auth_command"], cfg.get("user"))
        return Neo4jSource(
            cfg["uri"],
            auth,
            mapping(),
            cfg.get("database", "neo4j"),
            writable=cfg.get("write", False),
            defaults=cfg.get("query_defaults"),
        )

    def text(source: GraphSource) -> TextProvider | None:
        m = mapping()
        if m.text is None:
            return None
        providers: list[TextProvider] = []
        if checkouts:  # source text needs to know where the files are
            providers.append(
                SourceText(checkouts, getattr(source, "revision", None), m.text.fields)
            )
        rows = getattr(source, "text_rows", None)
        if m.text.tables and rows is not None:
            providers.append(TableText(m.text.tables, rows))
        return Texts(providers) if providers else None

    results, reviews = results_of(name, cfg)
    return SourceEntry(
        factory,
        start_of(cfg),
        describe=describe,
        text=text,
        results=results,
        reviews=reviews,
        changes=folder_of(name, cfg, "changes"),
        scripts=folder_of(name, cfg, "scripts"),
        checkouts=checkouts,
        home=home_of(checkouts, cfg.get("query_defaults")),
    )


def home_of(
    checkouts: Mapping[str, Path], defaults: Mapping[str, Any] | None = None
) -> Path | None:
    """The checkout whose work items and saved perspectives go with a graph read from several: the
    project its queries take by default, else the first one listed; None when it is not there."""
    first = checkouts.get((defaults or {}).get("project")) or next(iter(checkouts.values()), None)
    return first if first is not None and first.is_dir() else None


def results_of(name: str, cfg: Mapping[str, Any]) -> tuple[tuple[Path, ...], Path | None]:
    """``results`` (a folder of results collections, or a list of them) and ``reviews``."""
    raw = cfg.get("results", [])
    folders = [raw] if isinstance(raw, str) else raw
    if not isinstance(folders, list) or not all(isinstance(f, str) for f in folders):
        raise ConfigError(f"[sources.{name}]: results is a folder, or a list of folders")
    reviews = cfg.get("reviews")
    if reviews is not None and not isinstance(reviews, str):
        raise ConfigError(f"[sources.{name}]: reviews is a folder")
    return (
        tuple(Path(f).expanduser() for f in folders),
        Path(reviews).expanduser() if reviews else None,
    )


def folder_of(name: str, cfg: Mapping[str, Any], key: str) -> Path | None:
    """``changes`` (proposed changes, D45) or ``scripts`` (guide scripts, D49)."""
    folder = cfg.get(key)
    if folder is not None and not (isinstance(folder, str) and folder):
        raise ConfigError(f"[sources.{name}]: {key} is a folder")
    return Path(folder).expanduser() if folder else None


def checkouts_of(name: str, cfg: Mapping[str, Any]) -> dict[str, Path]:
    """``checkouts = {project = path}``, or ``checkout = path`` for every project."""
    if "checkout" in cfg and "checkouts" in cfg:
        raise ConfigError(f"[sources.{name}]: give checkout or checkouts, not both")
    if "checkout" in cfg:
        if not isinstance(cfg["checkout"], str):
            raise ConfigError(f"[sources.{name}]: checkout is a path")
        return {"*": Path(cfg["checkout"]).expanduser()}
    table = cfg.get("checkouts", {})
    if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
        raise ConfigError(
            f'[sources.{name}]: checkouts is a table, e.g. {{freecad = "~/src/FreeCAD"}}'
        )
    return {k: Path(v).expanduser() for k, v in table.items()}


def start_of(cfg: Mapping[str, Any], default: Start = Start()) -> Start:
    if "start" not in cfg:
        return default
    start = dict(cfg["start"])
    query = start.pop("query", None)
    seeds = tuple(start.pop("seeds", ()))
    perspective = start.pop("perspective", None)
    if perspective and (query or seeds):
        raise ConfigError("start: a perspective, a query or seeds, not two of them")
    return Start(seeds, query, start, Path(perspective).expanduser() if perspective else None)


KINDS: dict[str, Callable[[str, Mapping[str, Any]], SourceEntry]] = {
    "neo4j": lambda name, cfg: neo4j_entry(name, cfg),
}


def register_kind(kind: str, reader: Callable[[str, Mapping[str, Any]], SourceEntry]) -> None:
    """Let ``kind = "<kind>"`` tables be read by ``reader(name, table)`` (a plug-in's sources)."""
    KINDS[kind] = reader


def load_config(path: Path | None = None, lenient: bool = False) -> dict[str, SourceEntry]:
    """The config's sources. ``lenient``: a kind no plug-in has registered here (graphkit-core
    alone does not know LinuxCNC's ``hal``) is listed, but cannot be opened or described."""
    path = path or config_path()
    if not path.exists():
        return {}
    data = tomllib.loads(path.read_text())
    entries = {}
    for name, cfg in data.get("sources", {}).items():
        kind = cfg.get("kind", "neo4j")
        if kind not in KINDS:
            problem = f"[sources.{name}]: unknown kind {kind!r} (known: {', '.join(KINDS)})"
            if not lenient:
                raise ConfigError(problem)
            entries[name] = SourceEntry(_refuse(problem))
            continue
        entries[name] = KINDS[kind](name, cfg)
    return entries


def _refuse(problem: str) -> Callable[[], GraphSource]:
    def factory() -> GraphSource:
        raise ConfigError(problem)

    return factory


def registry(path: Path | None = None, lenient: bool = False) -> dict[str, SourceEntry]:
    """Built-in sources, then the config's (a config entry may replace a built-in)."""
    return BUILTIN | load_config(path, lenient)


def load_llms(path: Path | None = None) -> dict[str, LocalLLMConfig]:
    """The config's ``[llm.<name>]`` tables: local model servers for the Chat menu."""
    path = path or config_path()
    if not path.exists():
        return {}
    data = tomllib.loads(path.read_text())
    try:
        return {
            name: LocalLLMConfig.from_mapping(name, cfg)
            for name, cfg in data.get("llm", {}).items()
        }
    except LLMConfigError as exc:
        raise ConfigError(str(exc)) from None
