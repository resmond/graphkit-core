"""``Peer``: a link client that keeps listening (no Qt, standard library).

``client.Client`` reads only while it waits for a reply, which suits scripts. The core's link
to a presenter (qt-graphkit-app, proposal B5) must also hear the events the app sends at any
time, so a ``Peer`` reads on its own thread: replies go to the call waiting for them, and
notifications to ``on_notify``. Calls may come from any thread; each waits at most ``timeout``.
"""

from __future__ import annotations

import itertools
import json
import logging
import socket
import threading
from collections.abc import Callable
from typing import Any

from graphkit_core.rpc.client import ClientError
from graphkit_core.rpc.protocol import PROTOCOL

log = logging.getLogger("graphkit_core.peer")


class Peer:
    def __init__(
        self,
        socket_path: str,
        token: str,
        client: str,
        on_notify: Callable[[str, dict[str, Any]], None] = lambda m, p: None,
        on_close: Callable[[], None] = lambda: None,
        timeout: float = 5.0,
    ) -> None:
        self.timeout = timeout
        self.on_notify, self.on_close = on_notify, on_close
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self._sock.connect(socket_path)
        self._sock.settimeout(None)  # the reader blocks; calls time out on their own
        self._file = self._sock.makefile("rb")
        self._ids = itertools.count(1)
        self._waiting: dict[int, tuple[threading.Event, list[Any]]] = {}
        self._lock = threading.Lock()
        self._write = threading.Lock()
        self.closed = threading.Event()
        threading.Thread(target=self._read, name="peer-read", daemon=True).start()
        self.hello: dict[str, Any] = self.call(
            "rpc.hello", token=token, client=client, protocol=PROTOCOL
        )

    @property
    def methods(self) -> list[str]:
        return list(self.hello.get("methods") or [])

    def call(self, method: str, **params: Any) -> Any:
        if self.closed.is_set():
            raise ConnectionError("the link is closed")
        rid = next(self._ids)
        done, box = threading.Event(), []
        with self._lock:
            self._waiting[rid] = (done, box)
        msg = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
        try:
            with self._write:
                self._sock.sendall(json.dumps(msg, default=str).encode("utf-8") + b"\n")
            if not done.wait(self.timeout):
                raise TimeoutError(f"{method}: no reply within {self.timeout:g} s")
        finally:
            with self._lock:
                self._waiting.pop(rid, None)
        if not box:
            raise ConnectionError("the link closed before the reply")
        reply = box[0]
        if "error" in reply:
            raise ClientError(reply["error"])
        return reply.get("result")

    def close(self) -> None:
        if self.closed.is_set():
            return
        self.closed.set()
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()

    def _read(self) -> None:
        try:
            for line in self._file:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                if "id" in msg and ("result" in msg or "error" in msg):
                    with self._lock:
                        waiter = self._waiting.get(msg["id"])
                    if waiter is not None:
                        waiter[1].append(msg)
                        waiter[0].set()
                elif "method" in msg:
                    try:
                        self.on_notify(str(msg["method"]), dict(msg.get("params") or {}))
                    except Exception:  # noqa: BLE001 - one bad event does not end the link
                        log.exception("handling %s", msg.get("method"))
        except (OSError, ValueError):
            pass
        finally:
            self.closed.set()
            with self._lock:
                waiting = list(self._waiting.values())
            for done, _box in waiting:
                done.set()  # no reply will come
            self.on_close()
