"""Where a running link is (no Qt): one discovery file per process (D18).

``$XDG_RUNTIME_DIR/<name>/<pid>.json`` (mode 0600 in a 0700 directory), holding the socket's
name, the token, the protocol version and the work items directory. A client lists them, drops
those whose process is gone, and picks the one for its repository.

``name`` says whose links they are: ``qt-graphkit-app`` (``APP_DIR``, the default) for the app's
editor link, ``graphkit-core`` (``CORE_DIR``) for the core running as a sidecar.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

APP_DIR = "qt-graphkit-app"
CORE_DIR = "graphkit-core"


def runtime_dir(name: str = APP_DIR) -> Path:
    """The per-user directory for ``name``'s discovery files and sockets."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        return Path(base) / name
    uid = os.getuid() if hasattr(os, "getuid") else os.getlogin()  # Windows: no uid
    return Path(tempfile.gettempdir()) / f"{name}-{uid}"


def ensure_runtime_dir(name: str = APP_DIR) -> Path:
    d = runtime_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "chmod"):
        os.chmod(d, 0o700)
    return d


@dataclass(frozen=True)
class Instance:
    pid: int
    socket: str
    token: str
    protocol: int
    work_items_dir: str
    path: Path

    @property
    def alive(self) -> bool:
        return _alive(self.pid)


def write(
    pid: int, socket: str, token: str, protocol: int, work_items_dir: str, name: str = APP_DIR
) -> Path:
    path = ensure_runtime_dir(name) / f"{pid}.json"
    data = {
        "pid": pid,
        "socket": socket,
        "token": token,
        "protocol": protocol,
        "work_items_dir": work_items_dir,
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return path


def instances(directory: Path | None = None) -> list[Instance]:
    """The running apps' links, newest first; files of processes that are gone are skipped."""
    d = directory or runtime_dir()
    found = []
    for f in sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data: dict[str, Any] = json.loads(f.read_text(encoding="utf-8"))
            inst = Instance(
                int(data["pid"]),
                str(data["socket"]),
                str(data["token"]),
                int(data["protocol"]),
                str(data.get("work_items_dir", "")),
                f,
            )
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if inst.alive:
            found.append(inst)
    return found


def prune(directory: Path | None = None) -> list[Path]:
    """Remove the discovery files and sockets of apps that are gone (killed, crashed)."""
    d = directory or runtime_dir()
    removed = []
    for f in d.glob("*.json") if d.is_dir() else ():
        try:
            pid = int(f.stem)
        except ValueError:
            continue
        if not _alive(pid):
            for stale in (f, f.with_suffix(".sock")):
                if stale.exists():
                    stale.unlink(missing_ok=True)
                    removed.append(stale)
    return removed


def for_directory(path: Path, directory: Path | None = None) -> Instance | None:
    """The running app whose work items directory is ``path``'s or inside it (a repository)."""
    path = Path(path).resolve()
    for inst in instances(directory):
        wid = Path(inst.work_items_dir).resolve() if inst.work_items_dir else None
        if wid is not None and (wid == path or path in wid.parents):
            return inst
    return None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
