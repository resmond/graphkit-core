"""A stamp of graphkit-core's code on disk (no Qt): has it changed since a process started?

A long-lived process (the core as a sidecar) keeps the code it imported. With an editable
install, the files under it change as work goes on, and its tools no longer match them. The
process records ``stamp()`` when it starts; anyone may compare it with ``stamp()`` now.

The stamp is a hash of every ``.py`` file's path, size and modification time under the package:
cheap (no file is read) and it changes when a file is edited, added or removed.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent


def stamp(root: Path = PACKAGE) -> str:
    h = hashlib.sha1(usedforsecurity=False)
    for path in sorted(root.rglob("*.py")):
        try:
            st = path.stat()
        except OSError:  # removed while we looked
            continue
        h.update(f"{path.relative_to(root)}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:16]
