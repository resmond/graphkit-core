"""The core's link to ui-srv, the presenter (proposal B5): qt-graphkit-app with its editor link
open on the same repository.

The core is the hub. When the app runs, the core connects to it (the app's discovery file says
where; the core looks every ``poll`` seconds) and:

- sends ``present.*``, which the app shows without keeping any builder state:
  ``present.query`` (run a named query of a source), ``present.select`` (select and frame
  nodes, with no ``events.selection`` echoed back), ``present.input`` (the next selection,
  confirmed in the app, fills a field), ``present.clear``, ``present.perspective`` (show the
  graph under a perspective, given in its file form), ``present.camera`` (turn the view) and
  ``present.write`` (a write Claude Code made, approved in its prompt: shown, not asked again);
  and ``editor.focus``, what the person selected in the editor, for the app's own chat;
- hears ``events.*`` notifications, only events of note: ``events.selection`` (coalesced by the
  app), ``events.input`` (the answer to ``present.input``), ``events.perspective`` (the
  perspective shown, after a step of the trail; coalesced), ``events.open`` (the person asked
  to open a node in the editor) and ``events.closing``.

Nothing here requires the app: without it every ``send`` is dropped and ``connected`` is false.
Sends go out on one worker thread, in order, so an event from an editor never waits for the app.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from graphkit_core.rpc import discovery
from graphkit_core.rpc.peer import Peer

log = logging.getLogger("graphkit_core.presenter")
PRESENT = (
    "present.query",
    "present.select",
    "present.input",
    "present.clear",
    "present.perspective",
    "present.camera",
    "present.write",
)


class PresenterLink:
    def __init__(
        self,
        work_items_dir: Path,
        on_event: Callable[[str, dict[str, Any]], None],
        on_state: Callable[[bool], None] = lambda connected: None,
        poll: float = 2.0,
        runtime: Path | None = None,
    ) -> None:
        self.work_items_dir = Path(work_items_dir)
        self.on_event, self.on_state = on_event, on_state
        self.poll = poll
        self.runtime = runtime
        self.peer: Peer | None = None
        self._queue: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue()
        self._stop = threading.Event()
        self._lock = threading.Lock()

    @property
    def connected(self) -> bool:
        peer = self.peer
        return peer is not None and not peer.closed.is_set()

    def offers(self, method: str) -> bool:
        peer = self.peer
        return peer is not None and not peer.closed.is_set() and method in peer.methods

    # ---- lifetime ----------------------------------------------------------------------------
    def start(self) -> None:
        threading.Thread(target=self._watch, name="presenter-watch", daemon=True).start()
        threading.Thread(target=self._send_loop, name="presenter-send", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(None)
        peer = self.peer
        if peer is not None:
            peer.close()

    def check(self) -> bool:
        """Connect now if the app is there (the watcher does this every ``poll`` s)."""
        with self._lock:
            if self.connected:
                return True
            runtime = self.runtime or discovery.runtime_dir(discovery.APP_DIR)
            inst = discovery.for_directory(self.work_items_dir, runtime)
            if inst is None:
                return False
            try:
                peer = Peer(
                    inst.socket,
                    inst.token,
                    "graphkit-core",
                    on_notify=self._notified,
                    on_close=self._closed,
                )
            except (OSError, ConnectionError, TimeoutError, RuntimeError) as exc:
                log.info("qt-graphkit-app %d: cannot connect: %s", inst.pid, exc)
                return False
            self.peer = peer
        log.info("presenting to qt-graphkit-app %d", inst.pid)
        self.on_state(True)
        return True

    def _watch(self) -> None:
        while not self._stop.is_set():
            self.check()
            self._stop.wait(self.poll)

    def _closed(self) -> None:
        log.info("qt-graphkit-app closed the link")
        self.on_state(False)

    # ---- both ways -----------------------------------------------------------------------------
    def send(self, method: str, **params: Any) -> None:
        """Queue a call to the app; dropped when it is not there or does not offer it."""
        if self.offers(method):
            self._queue.put((method, params))

    def _send_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            method, params = item
            peer = self.peer
            if peer is None or peer.closed.is_set():
                continue
            try:
                peer.call(method, **params)
            except Exception as exc:  # noqa: BLE001 - the app said no, or went away: log, go on
                log.info("%s: %s", method, exc)

    def _notified(self, method: str, params: dict[str, Any]) -> None:
        if method == "events.closing":
            peer = self.peer
            if peer is not None:
                peer.close()
            return
        if method.startswith("events."):
            self.on_event(method, params)
