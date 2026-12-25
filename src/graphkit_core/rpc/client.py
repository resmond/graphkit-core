"""A small editor-link client (no Qt, standard library): for scripts, tests and the MCP shim.

    from graphkit_core.rpc.client import Client
    with Client.for_directory(Path.cwd()) as c:          # the app open on this repository
        print([t["name"] for t in c.call("tools.list", initiator="user")])
        print(c.tool("list_work_items", {}, initiator="user"))

Notifications the app sends while waiting for a reply are kept in ``notifications``.
"""

from __future__ import annotations

import itertools
import json
import socket
from pathlib import Path
from typing import Any

from graphkit_core.rpc import discovery
from graphkit_core.rpc.protocol import PROTOCOL


class ClientError(RuntimeError):
    def __init__(self, error: dict[str, Any]) -> None:
        super().__init__(f"{error.get('code')}: {error.get('message')}")
        self.error = error


class Client:
    def __init__(
        self,
        socket_path: str,
        token: str,
        client: str = "python",
        timeout: float = 30.0,
        agent: str = "",
    ) -> None:
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self.timeout = timeout
        self._sock.connect(socket_path)
        self._file = self._sock.makefile("rwb")
        self._ids = itertools.count(1)
        self.notifications: list[dict[str, Any]] = []
        more = {"agent": agent} if agent else {}
        self.hello = self.call("rpc.hello", token=token, client=client, protocol=PROTOCOL, **more)

    @classmethod
    def for_directory(cls, path: Path, **kw: Any) -> Client:
        inst = discovery.for_directory(path)
        if inst is None:
            raise ConnectionError(f"no qt-graphkit-app with the editor link open on {path}")
        return cls(inst.socket, inst.token, **kw)

    def call(self, method: str, **params: Any) -> Any:
        rid = next(self._ids)
        # a tool that waits for the person says how long (``wait``, seconds): wait longer
        wait = (params.get("args") or {}).get("wait") if method == "tools.call" else None
        longer = float(wait) if isinstance(wait, int | float) and wait > 0 else 0.0
        self._sock.settimeout(self.timeout + longer)
        msg = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
        self._file.write(json.dumps(msg).encode("utf-8") + b"\n")
        self._file.flush()
        while True:
            try:
                line = self._file.readline()
            except TimeoutError:
                self._give_up(rid)
                raise
            if not line:
                raise ConnectionError("the app closed the link")
            reply = json.loads(line)
            if "id" not in reply:
                self.notifications.append(reply)
                continue
            if reply["id"] != rid:
                continue
            if "error" in reply:
                raise ClientError(reply["error"])
            return reply["result"]

    def _give_up(self, rid: int) -> None:
        """Nobody waits for this reply any more: a question to the person goes with it."""
        msg = {"jsonrpc": "2.0", "method": "tools.withdraw", "params": {"id": rid}}
        try:
            self._sock.sendall(json.dumps(msg).encode("utf-8") + b"\n")
        except OSError:
            pass  # the app is gone, and its questions too

    def tool(self, name: str, args: dict[str, Any], initiator: str = "user") -> dict[str, Any]:
        return self.call("tools.call", name=name, args=args, initiator=initiator)

    def close(self) -> None:
        try:
            self._file.close()
        finally:
            self._sock.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
