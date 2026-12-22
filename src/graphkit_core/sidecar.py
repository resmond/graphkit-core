"""The core as a sidecar: one process per repository that serves the editor link (B2, D20).

    graphkit-core --directory <repository> [--idle 10] [--wait 60] [--stay]

It finds the repository's work items directory and offers the core's tools over the editor
link's protocol (``rpc.protocol``) on a local socket. The tools cover work items, materials,
parts, viewer pages and the editor focus. Clients find the socket through a discovery file
under ``$XDG_RUNTIME_DIR/graphkit-core/`` (``rpc.discovery``, ``CORE_DIR``): the VS Code
extension, the MCP bridge and scripts. Graph tools stay with qt-graphkit-app, which shows the
graph.

**Projections (B3).** Hosts draw the core's panels from data: ``describe.tree`` {panel, node?}
gives a panel's rows (``graphkit_core.projection``), ``events.select`` and ``events.action``
say what the person did, ``session.state`` gives the version and the target work item.
``describe.form`` {form, facts?} gives a form's fields (capturing a material, choosing the
target) and ``events.submit`` checks the values and writes.
Whenever something shown changes, every client gets ``describe.changed`` {panels, version}.

**The Job Builder (B4).** Panel ``builder``: the job open in the builder, as the scan model's
tree (``job_builder.scan`` holds the rules). A work item's ``open-in-builder`` action opens its
job; each node's form is ``job-node`` with facts ``{panel, node}``. Claude reads and fills the
same job with ``read_job_draft`` and ``fill_job_step``, offered while a job is open; only the
person saves. The rules' facts about a source (named queries, relationship types) come from the
source config and its mapping, without connecting.

**The presenter (B5).** When qt-graphkit-app runs on the repository with its editor link open,
the core connects to it (``presenter.PresenterLink``) and presents: the editor focus, and the
selected builder node's part of the job (``present.query``, ``present.select``). Pick in Graph
asks the app for node ids (``present.input``). The app's events of note come back:
``events.selection`` and ``events.query`` become prompt context (``editor_focus``),
``events.input`` fills the field. ``session.state`` says whether the graph is there (``graph``).

**Perspectives (D25 step 5).** The app reports the perspective it shows after each step of its
trail (``events.perspective``, the file form with the camera). The core keeps the last one:
``session.state`` names it, the Perspectives panel shows it above the saved perspectives, and
``save_perspective`` saves it (saved perspectives are files: the core is their one writer
over the bridge). A saved perspective's ``show`` action sends ``present.perspective``. Over the
bridge, the tools that change the view (``use_perspective``, ``turn_view``...) go to the app.

**Agent writes (Approved writes).** A write from Claude Code (``host-agent``) is approved in
Claude Code's prompt; the core keeps it (``agent_writes``, in the user's state directory) and
sends the app ``present.write`` {at, tool, who, work_item?, driver?, args?, error?} to show.

**Locate (VS Code trees: reveal, open).** ``locate.at`` {path, line, source?}: the graph
node or nodes an editor position means (``graphkit_core.locate`` holds the rule), selected in
the app when it is there; the answer is ``{nodes: [{id, label, type}], source, shown, message}``,
an empty list when no node is there (never the nearest). ``locate.source`` {node, source?}:
where a node's text is, ``{path, line, end, revision, moved, message}`` (``path`` absolute in
the checkout; ``end`` 0: the whole file; ``moved``: the working copy's file differs from the
graph's revision, null when that cannot be told), or only ``{message}``. ``locate.open`` {node,
source?} answers the same and sends editors ``editor.open`` {path, line, end, moved, message};
so does the app's ``events.open`` {id}. The sources are the config's with ``checkouts``, opened
in the core with the config's own credentials; the source the app shows is tried first. The
hello's ``methods`` and ``notifications`` say what a core offers, for an editor to tell an
older one.

**One per repository.** A lock file (named after the work items directory) makes a second
start find the first and exit, printing where it listens. So every VS Code window on the
repository, and Claude Code's bridge, share one core and one writer.

**Lifetime.** It stops when the last client has gone and ``--idle`` seconds pass with none, or
when no client arrives within ``--wait`` seconds of the start. ``--stay`` keeps it running
until it is stopped (SIGTERM, Ctrl+C). A client may ask it to stop (``core.stop``), so the
MCP bridge can restart a core whose code changed on disk since it started (its hello's
``code``, a ``code_stamp``); it refuses while others use it, unless forced.

**Who asks.** ``user`` (the person, in an editor) gets every tool. ``host-agent`` (Claude Code
through the bridge, which asks the person before each call) gets Claude's profile. ``agent``
gets Claude's profile too, but the core has no window to ask in, so it refuses tools that need
approval.

When it is ready it prints one JSON line on stdout: ``{"pid", "socket", "work_items_dir",
"already_running"}``, or ``{"error"}`` if it cannot listen. The token is only in the discovery
file, which only this user can read.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO, Any

from graphkit_core import code_stamp, source_config, tool_profiles
from graphkit_core.agent_writes import AgentWrites
from graphkit_core.graph_tools import perspective_file_tools
from graphkit_core.job_builder.parts import PartsCatalog, project_places
from graphkit_core.job_builder.scan import Facts
from graphkit_core.job_builder.tools import draft_tools, part_tools
from graphkit_core.lens import LensStore, Results, find_run, runs_in
from graphkit_core.lens.results import RECORDS, git_source_lines
from graphkit_core.lens.tools import lens_tools
from graphkit_core.locate import Locator, Place
from graphkit_core.perspective import Perspective, PerspectiveError, PerspectiveStore, parse
from graphkit_core.presenter import PresenterLink
from graphkit_core.projection import builder as job_panel
from graphkit_core.projection.builder import BuilderPanel, Graph, JobBuilder
from graphkit_core.projection.capture import capture_call, capture_form, target_form
from graphkit_core.projection.forms import Form
from graphkit_core.projection.perspectives import PerspectivesPanel
from graphkit_core.projection.session import SessionState, directory_key
from graphkit_core.projection.work_items import WorkItemsPanel
from graphkit_core.rpc import discovery
from graphkit_core.rpc.focus import EditorFocus
from graphkit_core.rpc.protocol import INVALID_PARAMS, Dispatcher, RpcError
from graphkit_core.rpc.server import SocketServer
from graphkit_core.settings.store import Settings, load_settings
from graphkit_core.tools import ToolOutcome, ToolSpec, run_handler
from graphkit_core.variants.tools import variant_tools
from graphkit_core.viewer.model import Views
from graphkit_core.viewer.tools import view_tools
from graphkit_core.work_items.materials import Materials
from graphkit_core.work_items.store import WorkItemStore, find_directory
from graphkit_core.work_items.tools import material_tools, work_item_tools

# Successful calls of these tell every client to refresh (as the app does).
WORK_ITEM_WRITES = frozenset({"create_work_item", "save_iteration", "revise_charter"})
MATERIAL_WRITES = frozenset(
    {
        "add_material",
        "import_material",
        "annotate_materials",
        "keep_view",
        "keep_variant_comparison",
    }
)
DRIVING_WRITES = frozenset({"claim_work_item", "release_work_item"})  # the marker only
PART_WRITES = frozenset({"save_part"})
VIEW_WRITES = frozenset({"publish_view"})
PERSPECTIVE_WRITES = frozenset({"save_perspective"})
NOTIFICATIONS = (
    "describe.changed",
    "workItems.changed",
    "parts.changed",
    "views.changed",
    "editor.open",
)
log = logging.getLogger("graphkit_core.sidecar")
MADE_WITH = {"host-agent": "Claude Code (MCP bridge)", "agent": "a model (editor link)"}


class Core:
    """The core's tools and its link for one work items directory (no process handling)."""

    def __init__(
        self,
        work_items_dir: Path,
        settings: Settings | None = None,
        state_dir: Path | None = None,
        places: Callable[[], list[Place]] | None = None,
    ) -> None:
        self.work_items_dir = Path(work_items_dir)
        self.locator = Locator(places or self.places)  # editor positions <-> graph nodes
        self.settings = settings if settings is not None else load_settings()
        self.focus = EditorFocus()
        self.session = SessionState(self.work_items_dir, state_dir)
        self.session.on_change = self.changed
        self.writes = AgentWrites(self.work_items_dir, state_dir)  # Claude Code's writes, shown
        self.builder = JobBuilder(self.store, self.catalog, self.facts, self.session, self.author)
        # qt-graphkit-app as the presenter (B5), when it runs; started by serve()
        self.presenter = PresenterLink(self.work_items_dir, self.presented, self.presenter_state)
        self.shown: dict[str, Any] | None = None  # the app's last events.perspective
        self.panels: dict[str, Any] = {
            WorkItemsPanel.id: WorkItemsPanel(
                self.store, lambda: Materials(self.work_items_dir), self.session, self.builder.open
            ),
            BuilderPanel.id: BuilderPanel(
                self.builder, Graph(lambda: self.presenter.connected, self.presenter.send)
            ),
            PerspectivesPanel.id: PerspectivesPanel(
                self.perspectives,
                lambda: self.shown,
                lambda: self.presenter.connected,
                self.presenter.send,
            ),
        }
        self.views = Views(lambda: self.work_items_dir)
        self.caller: str | None = None  # the initiator of the call running now
        self.specs: list[ToolSpec] = [
            *work_item_tools(self.store, self.author, self.made_with),
            *material_tools(lambda: Materials(self.work_items_dir), self.author, self.made_with),
            *variant_tools(
                self.store, lambda: Materials(self.work_items_dir), self.author, self.made_with
            ),
            *part_tools(self.catalog, self.author, self.made_with),
            *draft_tools(
                lambda: self.builder.draft,
                self.builder.set,
                self.builder.catalog,
                lambda: self.builder.facts().queries,
                self.builder.states,
            ),
            *view_tools(lambda: self.views, self.author, self.made_with),
            *perspective_file_tools(self.perspectives, self.shown_perspective, self.shown_steps),
            *lens_tools(
                lambda: LensStore(self.work_items_dir / "lenses"),
                self.results_for,
                self.result_runs,
                None,  # no source is open in the core: query lenses are the app's
                self.author,
                self.lens_source_lines,
            ),
            self.focus.spec(),
        ]
        self.dispatcher = Dispatcher(
            SocketServer.new_token(),
            lambda: self.specs,
            self.offered,
            approver=lambda spec, args: False,  # no window to ask in: agents get refused
            info=self.info,
            called=self.called,
            calling=self.calling,
        )
        self.dispatcher.add_method("editor.focus", self.focus.set)
        self.dispatcher.add_method("session.state", self.state)
        self.dispatcher.add_method("describe.tree", self.describe_tree)
        self.dispatcher.add_method("events.select", self.select)
        self.dispatcher.add_method("events.action", self.action)
        self.dispatcher.add_method("describe.form", self.describe_form)
        self.dispatcher.add_method("events.submit", self.submit)
        self.dispatcher.add_method("core.stop", self.stop)
        self.dispatcher.add_method("locate.at", self.locate_at)
        self.dispatcher.add_method("locate.source", self.locate_source)
        self.dispatcher.add_method("locate.open", self.locate_open)
        self.server: SocketServer | None = None
        self.code = code_stamp.stamp()  # the code this process imported (see info)
        self.on_stop: Callable[[str], None] | None = None  # set by serve(): end the process

    # ---- what the tools need -----------------------------------------------------------------
    def store(self) -> WorkItemStore:
        return WorkItemStore(self.work_items_dir)

    def perspectives(self) -> PerspectiveStore:
        return PerspectiveStore(self.work_items_dir / "perspectives")

    def shown_perspective(self) -> tuple[Perspective | None, None]:
        """What the app last reported showing (its camera is in the file form)."""
        p = (self.shown or {}).get("perspective") if self.presenter.connected else None
        if not isinstance(p, dict):
            return None, None
        try:
            return parse(p), None
        except PerspectiveError as exc:
            raise RuntimeError(
                f"the app reported a perspective that does not read: {exc}"
            ) from None

    def shown_steps(self) -> int:
        steps = (self.shown or {}).get("steps", 0)
        return steps if isinstance(steps, int) else 0

    def author(self) -> str:
        return self.settings.author or getpass.getuser()

    def made_with(self) -> str:
        return MADE_WITH.get(self.caller or "", "")  # the person, in an editor: no model

    def catalog(self, item_id: str | None = None) -> PartsCatalog:
        """The parts catalog; with a work item, its own parts come first."""
        return PartsCatalog(
            project_places(self.work_items_dir, item_id or None, self.settings.shared_parts_dir)
        )

    def facts(self, source: str) -> Facts:
        """What the Job Builder's rules know of a source: read from the source config and its
        mapping, never by connecting (no password is asked for)."""
        try:
            entries = source_config.registry(lenient=True)
        except (source_config.ConfigError, OSError, ValueError) as exc:
            return Facts(source, problem=f"the source config cannot be read: {exc}")
        names = tuple(entries)
        if not source:
            return Facts(sources=names, problem="the job names no source")
        entry = entries.get(source)
        if entry is None:
            return Facts(source, sources=names, problem=f"no source {source!r} in the config")
        if entry.describe is None:
            return Facts(source, sources=names, problem=f"{source} is described only when opened")
        try:
            desc = entry.describe()
        except Exception as exc:  # a mapping file that cannot be read: say so, go on
            return Facts(source, sources=names, problem=f"{source}: {exc}")
        edges = tuple(t.name for t in desc.types.edge_types)
        return Facts(source, True, desc.queries, edges, names)

    # ---- lenses (D26): results collections named by the source config ------------------------
    def _result_sources(self) -> list[source_config.SourceEntry]:
        try:
            entries = source_config.registry(lenient=True)
        except (source_config.ConfigError, OSError, ValueError):
            return []
        return [e for e in entries.values() if e.results]

    def result_runs(self) -> list[Path]:
        """Every source's results collections (its ``results`` folders)."""
        return runs_in(f for e in self._result_sources() for f in e.results)

    def _source_of(self, run: str) -> source_config.SourceEntry | None:
        """The source whose results folders hold ``run`` (a name, or a run directory)."""
        path = Path(run).expanduser()
        for e in self._result_sources():
            folders = [Path(f).expanduser() for f in e.results]
            if path.is_absolute():
                if path.parent in folders:
                    return e
            elif any((f / run / RECORDS).is_file() for f in folders):
                return e
        return None

    def results_for(self, run: str) -> Results:
        """A results collection by name or path, with the reviews folder of the source whose
        results folders hold it."""
        e = self._source_of(run)
        folders = [f for x in self._result_sources() for f in x.results]
        return Results(find_run(run, folders), e.reviews if e else None)

    def lens_source_lines(self, results: Results):
        e = self._source_of(str(results.run_dir))
        return git_source_lines(e.checkouts, results.project) if e else None

    # ---- locate: editor positions and graph nodes -------------------------------------------
    def places(self) -> list[Place]:
        """The config's sources that know where their files are (``checkouts``)."""
        try:
            entries = source_config.registry(lenient=True)
        except (source_config.ConfigError, OSError, ValueError):
            return []
        return [Place(n, e.checkouts, e.factory) for n, e in entries.items() if e.checkouts]

    def _prefer(self, params: Any) -> list[str]:
        """The source asked for, then the one the app shows (its last selection says which)."""
        return [str(params.get("source") or ""), str(self.focus.graph.get("source") or "")]

    def locate_at(self, params: Any) -> dict[str, Any]:
        """``locate.at`` {path, line, source?}: the nodes there, selected in the app if open."""
        path, line = params.get("path"), params.get("line")
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise RpcError(INVALID_PARAMS, "path is the file's absolute path")
        if not isinstance(line, int) or isinstance(line, bool) or line < 1:
            raise RpcError(INVALID_PARAMS, "line is a number from 1")
        found = self.locator.at(path, line, self._prefer(params))
        out = found.to_dict()
        shown = bool(found.nodes) and self.presenter.offers("present.select")
        if shown:
            self.presenter.send("present.select", ids=[n.id for n in found.nodes])
        elif found.nodes:
            out["message"] += " (qt-graphkit-app is not open on this repository: not shown)"
        out["shown"] = shown
        return out

    def _node_param(self, params: Any, key: str = "node") -> str:
        node = params.get(key)
        if not isinstance(node, str) or not node:
            raise RpcError(INVALID_PARAMS, f"{key} is a graph node's id")
        return node

    def locate_source(self, params: Any) -> dict[str, Any]:
        """``locate.source`` {node, source?}: where the node's text is in the working copy."""
        return self.locator.source(self._node_param(params), self._prefer(params)).to_dict()

    def locate_open(self, params: Any) -> dict[str, Any]:
        """``locate.open`` {node, source?}: as ``locate.source``, and editors open it."""
        return self.open_in_editor(self._node_param(params), self._prefer(params))

    def open_in_editor(self, node: str, prefer: list[str]) -> dict[str, Any]:
        where = self.locator.source(node, prefer)
        out = where.to_dict()
        if where.found and self.server is not None:
            self.server.notify("editor.open", out)
        return out

    # ---- projections (B3): panels described as data, events from the hosts ------------------
    def panel(self, params: Any) -> Any:
        panel = self.panels.get(str(params.get("panel", "")))
        if panel is None:
            raise RpcError(INVALID_PARAMS, f"panel is one of {', '.join(self.panels)}")
        return panel

    def state(self, _params: Any) -> dict[str, Any]:
        """``session.state``: the version, the target work item (with its title), whether the
        graph is there and the job open in the builder."""
        target = self.session.target
        title = ""
        if target:
            try:
                title = self.store().item(target).title
            except ValueError:
                target = None  # deleted or renamed since: as if none was chosen
        return {
            "version": self.session.version,
            "target": target,
            "target_title": title,
            "graph": self.presenter.connected,
            "perspective": self.shown_name(),
            "job": self.job_state(),
        }

    def job_state(self) -> dict[str, str] | None:
        """The job open in the Job Builder, if any: hosts offer the draft tools while one is."""
        d = self.builder.draft
        if d is None:
            return None
        return {"name": d.name, "work_item": d.work_item, "version": d.work_item_version}

    def describe_tree(self, params: Any) -> dict[str, Any]:
        """``describe.tree`` {panel, node?}: the top rows, or a lazy node's children."""
        panel = self.panel(params)
        node = params.get("node")
        try:
            nodes = panel.tree(str(node) if node else None)
        except (KeyError, ValueError) as exc:
            raise RpcError(INVALID_PARAMS, f"no node {node!r}: {exc}") from None
        return {
            "panel": panel.id,
            "version": self.session.version,
            "nodes": [n.to_dict() for n in nodes],
        }

    def select(self, params: Any) -> dict[str, Any]:
        """``events.select`` {panel, node}: the person selected a row. It becomes the editor
        focus; the reply carries it, for a host that passes it on (the app, until B5)."""
        panel = self.panel(params)
        try:
            focus = panel.focus(str(params.get("node", "")))
        except (KeyError, ValueError):
            focus = {}  # gone meanwhile: nothing selected
        self.focus.set(focus)
        if focus:
            self.presenter.send("editor.focus", **focus)  # for the app's own chat
        if panel.id == BuilderPanel.id:
            panel.show(str(params.get("node", "")))
        return {"focus": focus}

    def action(self, params: Any) -> dict[str, Any]:
        """``events.action`` {panel, node, action}: the core does it and says what the host does
        next (``{"open": path}``), or nothing."""
        panel = self.panel(params)
        node, act = str(params.get("node", "")), str(params.get("action", ""))
        log.info("action %s on %s", act, node.split(":", 1)[0])
        try:
            return panel.action(node, act)
        except (KeyError, ValueError) as exc:
            raise RpcError(INVALID_PARAMS, str(exc)) from None

    def form(self, name: str, context: Any) -> Form:
        if name == job_panel.FORM:
            node = str(context.get("node", "")) if isinstance(context, dict) else ""
            try:
                return self.panels[BuilderPanel.id].form(node)
            except KeyError:
                raise ValueError(f"no node {node!r} in the Job Builder") from None
        items, target = self.store().items(), self.session.target
        if name == "target":
            return target_form(items, target)
        if name == "capture":
            return capture_form(context if isinstance(context, dict) else {}, items, target)
        raise ValueError(f"no form {name!r}: capture, target or {job_panel.FORM}")

    def describe_form(self, params: Any) -> dict[str, Any]:
        """``describe.form`` {form, facts?}: the fields to ask for, with their defaults."""
        try:
            form = self.form(str(params.get("form", "")), params.get("facts") or {})
        except ValueError as exc:
            raise RpcError(INVALID_PARAMS, str(exc)) from None
        return {"version": self.session.version, **form.to_dict()}

    def submit(self, params: Any) -> dict[str, Any]:
        """``events.submit`` {form, values, context?, payload?}: check the values and do what
        the form is for. The reply is ``{"message"}`` to show, or an RPC error saying what is
        wrong."""
        name = str(params.get("form", ""))
        values, payload = params.get("values") or {}, params.get("payload") or {}
        try:
            if name == job_panel.FORM:
                return {"message": self.submit_node(params.get("context") or {}, values)}
            form = self.form(name, params.get("context") or {})
            checked = form.values(values if isinstance(values, dict) else {})
            if name == "target":
                self.session.set_target(checked["work_item"])
                return {"message": f"New materials go to {self.state({})['target_title']}."}
            target = checked.get("work_item") or self.session.target or ""
            tool, args = capture_call(form, checked, target, payload)
        except ValueError as exc:
            raise RpcError(INVALID_PARAMS, str(exc)) from None
        out = self.run_tool(tool, args)
        if out.is_error:
            raise RpcError(INVALID_PARAMS, out.content)
        if checked.get("work_item"):
            self.session.set_target(target)
        title = self.store().item(target).title
        return {"message": f'Kept "{args["title"]}" as a private material of {title}.'}

    def submit_node(self, context: Any, values: Any) -> str:
        """A Job Builder node's form: merged with what changed meanwhile, checked, applied."""
        ctx = context if isinstance(context, dict) else {}
        node, was = str(ctx.get("node", "")), ctx.get("was") or {}
        panel = self.panels[BuilderPanel.id]
        try:
            form = panel.merge(node, values if isinstance(values, dict) else {}, was)
            return panel.submit(node, form.values({}))
        except KeyError:
            raise ValueError(f"no node {node!r} in the Job Builder (removed meanwhile?)") from None

    def run_tool(self, name: str, args: dict[str, Any], initiator: str = "user") -> ToolOutcome:
        """A tool called by the core for a host's event: logged and announced like any call."""
        spec = next(s for s in self.specs if s.name == name)
        self.calling(name, initiator)
        out = run_handler(spec, args)
        self.called(name, args, out, initiator)
        return out

    # ---- the presenter (B5): qt-graphkit-app's events of note --------------------------------
    def presented(self, method: str, params: dict[str, Any]) -> None:
        """An event from the presenter, on its link's thread: handled like a request, one at
        a time with them."""
        with self.server.lock if self.server is not None else contextlib.nullcontext():
            if method == "events.selection":
                ids = params.get("ids") or []
                self.focus.graph_selection(
                    [str(i) for i in ids] if isinstance(ids, list) else [],
                    str(params.get("source") or ""),
                )
            elif method == "events.focus":
                self.focus.note("graph focus", str(params.get("id", "")))
            elif method == "events.input":
                ids = params.get("ids") or []
                try:
                    what = self.panels[BuilderPanel.id].take_input(
                        str(params.get("node", "")),
                        str(params.get("key", "")),
                        [str(i) for i in ids] if isinstance(ids, list) else [],
                    )
                except (KeyError, ValueError) as exc:
                    log.info("events.input refused: %s", exc)
                    return
                self.focus.note("graph input", what)
            elif method == "events.perspective":
                self.shown = dict(params)
                name = self.shown_name()
                self.focus.note("graph perspective", name or "the plain look")
                self.session.bump()  # the Perspectives panel shows it
            elif method == "events.open":  # the app's "Open in editor"
                out = self.open_in_editor(str(params.get("id") or ""), self._prefer(params))
                self.focus.note("graph open", out["message"])
            elif method == "events.query":
                ok = "ok" if params.get("ok") else f"failed: {params.get('error', '')}"
                self.focus.note("graph query", f"{params.get('query', '')}: {ok}")

    def shown_name(self) -> str | None:
        p = (self.shown or {}).get("perspective") if self.presenter.connected else None
        return str(p.get("name", "")) if isinstance(p, dict) else None

    def presenter_state(self, connected: bool) -> None:
        self.focus.note("graph", "qt-graphkit-app " + ("connected" if connected else "closed"))
        self.session.bump()  # the builder offers Pick in Graph, or stops offering it

    def changed(self, version: int) -> None:
        """A new version: every host redraws its panels."""
        if self.server is not None:
            self.server.notify(
                "describe.changed", {"panels": list(self.panels), "version": version}
            )

    # ---- the link --------------------------------------------------------------------------
    def offered(self, spec: ToolSpec, initiator: str) -> bool:
        if initiator == "user":
            return True
        return tool_profiles.available(spec, tool_profiles.CLAUDE, self.builder.draft is not None)

    def info(self) -> dict[str, Any]:
        return {
            "app": "graphkit-core",
            "pid": os.getpid(),
            "work_items_dir": str(self.work_items_dir),
            "clients": self.server.clients if self.server else [],
            "code": self.code,
            "notifications": list(NOTIFICATIONS),
        }

    def stop(self, params: Any) -> dict[str, Any]:
        """``core.stop`` {client, force}: end this core, e.g. to restart it on newer code. It
        refuses, saying why, while another client is connected or a job draft is open, unless
        ``force``. Variant runs are processes of their own and go on."""
        params = params or {}
        others = list(self.server.clients if self.server else [])
        if params.get("client") in others:
            others.remove(params["client"])  # the one asking
        reasons = [f"connected: {', '.join(others)}"] if others else []
        if self.builder.draft is not None:
            reasons.append(f"a job draft is open ({self.builder.draft.name}), not kept")
        if reasons and not params.get("force"):
            return {"stopping": False, "reasons": reasons}
        if self.on_stop is None:
            return {"stopping": False, "reasons": ["this core is not a process of its own"]}
        self.on_stop(f"asked by {params.get('client') or 'a client'}")
        return {"stopping": True, "reasons": reasons}

    def agent_wrote(self, name: str, args: Any, outcome: ToolOutcome) -> None:
        """A write from Claude Code, approved in its prompt: kept and shown in the app."""
        spec = next((s for s in self.specs if s.name == name), None)
        if spec is None or spec.side_effect not in ("write", "run"):
            return
        entry = self.writes.entry(
            name,
            args if isinstance(args, dict) else {},
            MADE_WITH["host-agent"],
            outcome.content if outcome.is_error else "",
        )
        try:
            self.writes.record(entry)
        except OSError as exc:  # the write itself stands; say why it is not kept
            log.warning("agent write not kept: %s", exc)
        self.presenter.send("present.write", **entry)

    def calling(self, _name: str, initiator: str) -> None:
        self.caller = initiator
        self._started = time.monotonic()

    def called(self, name: str, args: Any, outcome: ToolOutcome, initiator: str) -> None:
        self.caller = None
        ms = (time.monotonic() - getattr(self, "_started", time.monotonic())) * 1000
        keys = ", ".join(sorted(args)) if isinstance(args, dict) else ""
        if outcome.is_error:
            log.warning("%s by %s (%s): error: %s", name, initiator, keys, outcome.content[:200])
        else:
            log.info(
                "%s by %s (%s): ok, %d chars, %.0f ms",
                name,
                initiator,
                keys,
                len(outcome.content),
                ms,
            )
        if initiator == "host-agent":
            self.agent_wrote(name, args, outcome)
        if outcome.is_error:
            return
        if name in WORK_ITEM_WRITES | MATERIAL_WRITES | PERSPECTIVE_WRITES | DRIVING_WRITES:
            self.session.bump()
        if self.server is None:
            return
        if name in WORK_ITEM_WRITES | MATERIAL_WRITES | DRIVING_WRITES:
            self.server.notify("workItems.changed", {"tool": name})
        if name in PART_WRITES:
            self.server.notify("parts.changed", {"tool": name})
        if name in VIEW_WRITES:
            self.server.notify("views.changed", {"tool": name})


def lock_path(work_items_dir: Path) -> Path:
    key = directory_key(work_items_dir)
    return discovery.ensure_runtime_dir(discovery.CORE_DIR) / f"{key}.lock"


def take_lock(work_items_dir: Path) -> IO[str] | None:
    """The repository's lock, held while the file stays open; None if another core holds it."""
    import fcntl  # Unix only, like the socket

    f = open(lock_path(work_items_dir), "a+")  # noqa: SIM115 - held for the process's life
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    return f


class Lifetime:
    """Stop when no client is left for ``idle`` seconds, or none came within ``wait``."""

    def __init__(self, idle: float, wait: float, stay: bool) -> None:
        self.idle, self.wait, self.stay = idle, wait, stay
        self.done = threading.Event()
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self.ever = False
        self.reason = ""  # why it stopped

    def start(self) -> None:
        with self._lock:
            if not self.ever:  # a client may have come while the server was starting
                self._arm_locked(self.wait, "no client yet")

    def clients(self, n: int) -> None:
        with self._lock:
            if n:
                self.ever = True
                if self._timer is not None:
                    log.info("a client is connected; staying")
                self._cancel()
            else:
                self._arm_locked(self.idle, "no client left")

    def _arm_locked(self, seconds: float, why: str) -> None:
        self._cancel()
        if self.stay:
            log.info("%s; staying (--stay)", why)
            return
        log.info("%s; stopping in %g s unless one comes", why, seconds)
        self.reason = f"{why} for {seconds:g} s"
        self._timer = threading.Timer(seconds, self.done.set)
        self._timer.daemon = True
        self._timer.start()

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None


def serve(
    directory: Path,
    work_items_dir: Path | None = None,
    idle: float = 10.0,
    wait: float = 60.0,
    stay: bool = False,
    out: IO[str] = sys.stdout,
) -> int:
    """Run the core for ``directory`` until its lifetime ends. Returns the exit status."""
    wid = (work_items_dir or find_directory(directory)).resolve()
    lock = take_lock(wid)
    if lock is None:  # another core serves this repository; it may still be starting
        log.info("another graphkit-core serves %s", wid)
        inst = None
        for _ in range(50):
            inst = discovery.for_directory(wid, discovery.runtime_dir(discovery.CORE_DIR))
            if inst is not None:
                break
            threading.Event().wait(0.1)
        ready(out, inst.pid if inst else None, inst.socket if inst else "", wid, True)
        return 0
    core = Core(wid)
    life = Lifetime(idle, wait, stay)
    server = SocketServer(core.dispatcher, str(wid), discovery.CORE_DIR, life.clients)
    core.server = server

    def stop_signal(signum: int, _frame: Any) -> None:
        life.reason = signal.Signals(signum).name
        life.done.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop_signal)

    def stop_asked(why: str) -> None:
        life.reason = why
        life.done.set()

    core.on_stop = stop_asked
    try:
        try:
            server.start()
        except OSError as exc:  # e.g. a socket path longer than the system allows
            out.write(json.dumps({"error": f"graphkit-core cannot listen: {exc}"}) + "\n")
            out.flush()
            return 1
        log.info("graphkit-core %d serves %s on %s", os.getpid(), wid, server.socket_name)
        life.start()
        core.presenter.start()
        ready(out, os.getpid(), server.socket_name, wid, False)
        while not life.done.wait(0.5):
            pass
        log.info("stopping: %s", life.reason or "asked to")
    finally:
        core.presenter.stop()
        core.locator.close()
        server.stop()
        lock.close()
    return 0


def ready(out: IO[str], pid: int | None, sock: str, wid: Path, already: bool) -> None:
    line = {"pid": pid, "socket": sock, "work_items_dir": str(wid), "already_running": already}
    out.write(json.dumps(line) + "\n")
    out.flush()


def ensure_running(
    directory: Path, work_items_dir: Path | None = None, timeout: float = 15.0
) -> discovery.Instance:
    """The core serving ``directory``'s work items: the one running, or one started now with
    this Python (``python -m graphkit_core.sidecar``), as the VS Code extension starts it. It
    stops by itself once its last client leaves. Raises ``ConnectionError`` if it cannot start."""
    import subprocess

    wid = (work_items_dir or find_directory(directory)).resolve()
    runtime = discovery.runtime_dir(discovery.CORE_DIR)
    inst = discovery.for_directory(wid, runtime)
    if inst is not None:
        return inst
    cmd = [sys.executable, "-m", "graphkit_core.sidecar", "--directory", str(directory)]
    cmd += ["--work-items", str(wid)]
    proc = subprocess.Popen(  # noqa: S603 - our own module, with this Python
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # it outlives the starter by its idle time, not a signal
        text=True,
    )
    line: list[str] = []
    reader = threading.Thread(target=lambda: line.append(proc.stdout.readline()), daemon=True)
    reader.start()
    reader.join(timeout)
    if proc.stdout is not None:
        proc.stdout.close()
    try:
        ready_line = json.loads(line[0]) if line and line[0] else {}
    except ValueError:
        ready_line = {}
    if "error" in ready_line or not ready_line.get("socket"):
        why = ready_line.get("error") or f"no answer within {timeout:g} s"
        raise ConnectionError(f"graphkit-core did not start: {why}")
    inst = discovery.for_directory(wid, runtime)
    if inst is None:
        raise ConnectionError("graphkit-core started but wrote no discovery file")
    return inst


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="graphkit-core", description="graphkit-core as a sidecar for one repository"
    )
    parser.add_argument("--directory", type=Path, default=Path.cwd(), help="the repository")
    parser.add_argument(
        "--work-items", type=Path, help="the work items directory (default: found from it)"
    )
    parser.add_argument("--idle", type=float, default=10.0, help="seconds with no client")
    parser.add_argument("--wait", type=float, default=60.0, help="seconds for the first client")
    parser.add_argument("--stay", action="store_true", help="run until stopped")
    parser.add_argument(
        "--log",
        choices=["off", "info", "debug"],
        default="off",
        help="log to stderr: connections, tool calls, notifications, lifetime (default off)",
    )
    args = parser.parse_args(argv)
    if args.log != "off":
        logging.basicConfig(
            level=logging.DEBUG if args.log == "debug" else logging.INFO,
            format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
            stream=sys.stderr,
        )
    sys.exit(serve(args.directory.resolve(), args.work_items, args.idle, args.wait, args.stay))


if __name__ == "__main__":
    main()
