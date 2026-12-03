"""``SshTunnel``: an ``ssh -N -L`` port forward the backend opens when it first needs it.

For a model server that listens only on its own machine (``127.0.0.1``): the tunnel forwards a
free local port to the server's address as seen from the ssh destination. ssh runs with
``BatchMode`` (keys or an agent, never a password prompt) and ``ExitOnForwardFailure``; the
tunnel counts as open once the local port accepts connections.
"""

from __future__ import annotations

import atexit
import shlex
import socket
import subprocess
import threading
import time
from collections.abc import Callable

OPEN_TIMEOUT = 20.0  # seconds for ssh to connect and listen


class TunnelError(Exception):
    pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SshTunnel:
    def __init__(
        self, destination: str, remote_host: str, remote_port: int, ssh_command: str = "ssh"
    ) -> None:
        self.destination = destination
        self.remote_host = remote_host
        self.remote_port = remote_port
        self.ssh_command = ssh_command
        self.local_port: int | None = None
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        atexit.register(self.close)

    @property
    def is_open(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def open(self, cancelled: Callable[[], bool] = lambda: False) -> int:
        """Open the tunnel unless it is open; returns the local port."""
        with self._lock:
            if self.is_open and self.local_port is not None:
                return self.local_port
            self._close_locked()
            port = free_port()
            argv = [
                *shlex.split(self.ssh_command),
                "-N",
                "-o", "BatchMode=yes",
                "-o", "ExitOnForwardFailure=yes",
                "-o", "ServerAliveInterval=30",
                "-L", f"127.0.0.1:{port}:{self.remote_host}:{self.remote_port}",
                self.destination,
            ]  # fmt: skip
            try:
                proc = subprocess.Popen(
                    argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE, start_new_session=True,
                )  # fmt: skip
            except OSError as exc:
                raise TunnelError(f"cannot run {argv[0]!r}: {exc}") from None
            self._proc = proc
            deadline = time.monotonic() + OPEN_TIMEOUT
            while True:
                if proc.poll() is not None:
                    err = proc.stderr.read().decode(errors="replace").strip() if proc.stderr else ""
                    self._proc = None
                    raise TunnelError(f"ssh to {self.destination} failed: {err or proc.returncode}")
                if cancelled():
                    self._close_locked()
                    raise TunnelError("stopped while opening the tunnel")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        break
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    self._close_locked()
                    raise TunnelError(
                        f"ssh to {self.destination}: no tunnel after {OPEN_TIMEOUT:g} s"
                    )
                time.sleep(0.1)
            self.local_port = port
            return port

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        proc, self._proc, self.local_port = self._proc, None, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        if proc is not None and proc.stderr:
            proc.stderr.close()
