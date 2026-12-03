"""``SocketServer``: the editor link's transport without Qt, for the core running as a sidecar.

The same line-delimited JSON-RPC (``rpc.protocol``) as qt-graphkit-app's Qt ``LinkServer``, on
a Unix socket readable by this user only, with a discovery file (``rpc.discovery``). Each
connection is read on its own thread; requests are handled one at a time (``lock``), so tool
handlers never run concurrently and the stores need no locking of their own.

It counts authenticated clients, so its owner can stop when the last one leaves (``on_clients``).
"""

from __future__ import annotations

import logging
import os
import secrets
import socket
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from graphkit_core.rpc import discovery
from graphkit_core.rpc.protocol import MAX_LINE, PROTOCOL, Dispatcher, Session, notification

log = logging.getLogger("graphkit_core.link")


class _Client:
    def __init__(self, conn: socket.socket) -> None:
        self.conn = conn
        self.session = Session()
        self.write_lock = threading.Lock()

    def send(self, line: str) -> None:
        data = (line + "\n").encode("utf-8")
        with self.write_lock:
            self.conn.sendall(data)


class SocketServer:
    def __init__(
        self,
        dispatcher: Dispatcher,
        work_items_dir: str = "",
        name: str = discovery.CORE_DIR,
        on_clients: Callable[[int], None] = lambda n: None,
    ) -> None:
        self.dispatcher = dispatcher
        self.work_items_dir = work_items_dir
        self.name = name
        self.on_clients = on_clients  # called with the number of authenticated clients
        self.lock = threading.Lock()  # one request at a time, across all connections
        self.socket_name = ""
        self.discovery_file: Path | None = None
        self._server: socket.socket | None = None
        self._clients: dict[_Client, bool] = {}  # value: counted as authenticated
        self._clients_lock = threading.Lock()
        self._stopped = threading.Event()

    @staticmethod
    def new_token() -> str:
        return secrets.token_urlsafe(24)

    # ---- lifetime ---------------------------------------------------------------------------
    def start(self) -> str:
        """Listen, write the discovery file and accept on a thread. Returns the socket path."""
        if not hasattr(socket, "AF_UNIX"):
            raise OSError("the sidecar needs Unix sockets (Linux, macOS)")
        d = discovery.ensure_runtime_dir(self.name)
        discovery.prune(d)
        pid = os.getpid()
        path = d / f"{pid}.sock"
        path.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)  # the socket is this user's only (the directory is 0700 too)
        try:
            srv.bind(str(path))
        finally:
            os.umask(old)
        srv.listen()
        self._server = srv
        self.socket_name = str(path)
        self.discovery_file = discovery.write(
            pid, self.socket_name, self.dispatcher.token, PROTOCOL, self.work_items_dir, self.name
        )
        threading.Thread(target=self._accept, name="link-accept", daemon=True).start()
        return self.socket_name

    def stop(self) -> None:
        if self._stopped.is_set():
            return
        self._stopped.set()
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
        with self._clients_lock:
            clients = list(self._clients)
            self._clients.clear()
        for c in clients:
            try:
                c.conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            c.conn.close()
        if self.socket_name:
            Path(self.socket_name).unlink(missing_ok=True)
        if self.discovery_file is not None:
            self.discovery_file.unlink(missing_ok=True)
            self.discovery_file = None

    @property
    def clients(self) -> list[str]:
        with self._clients_lock:
            return [c.session.client for c in self._clients if c.session.authenticated]

    def notify(self, method: str, params: Mapping[str, Any] | None = None) -> None:
        """Send a notification to every authenticated client."""
        line = notification(method, params)
        with self._clients_lock:
            clients = [c for c in self._clients if c.session.authenticated]
        log.info("notify %s %s -> %d client(s)", method, dict(params or {}), len(clients))
        for c in clients:
            try:
                c.send(line)
            except OSError:
                pass  # its reader thread drops it

    # ---- connections ------------------------------------------------------------------------
    def _accept(self) -> None:
        assert self._server is not None
        while not self._stopped.is_set():
            try:
                conn, _ = self._server.accept()
            except OSError:
                return  # closed by stop()
            client = _Client(conn)
            with self._clients_lock:
                self._clients[client] = False
            log.debug("connection opened")
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: _Client) -> None:
        try:
            with client.conn.makefile("rb") as f:
                while not self._stopped.is_set():
                    line = f.readline(MAX_LINE + 1)
                    if not line or len(line) > MAX_LINE:
                        return  # closed, or a line that never ends
                    if not line.strip():
                        continue
                    with self.lock:
                        reply = self.dispatcher.handle(client.session, line)
                    if reply is not None:
                        client.send(reply)
                    self._count(client)
        except OSError:
            return
        finally:
            self._drop(client)

    def _count(self, client: _Client) -> None:
        with self._clients_lock:
            if client not in self._clients or self._clients[client]:
                return
            if not client.session.authenticated:
                return
            self._clients[client] = True
            n = sum(self._clients.values())
        log.info("client %r connected (%d now)", client.session.client, n)
        self.on_clients(n)

    def _drop(self, client: _Client) -> None:
        with self._clients_lock:
            counted = self._clients.pop(client, None)
            n = sum(self._clients.values())
        try:
            client.conn.close()
        except OSError:
            pass
        if counted:
            log.info("client %r left (%d now)", client.session.client, n)
            self.on_clients(n)
        else:
            log.debug("connection closed before rpc.hello")
