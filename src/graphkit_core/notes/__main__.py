"""The design loop's view of the notes (qt-graphkit D68).

python -m graphkit_core.notes                 new notes, as Markdown
python -m graphkit_core.notes --take ID...    mark notes taken into the design loop
python -m graphkit_core.notes statement       the statement in progress, and the
                                              exceptions so far by kind
... --folder PATH                             another notes folder (default: see ``folder``)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from graphkit_core.notes.folder import Folder, default_folder
from graphkit_core.notes.quick import markdown
from graphkit_core.notes.statement import kinds


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m graphkit_core.notes", description=__doc__)
    ap.add_argument("what", nargs="?", choices=("new", "statement"), default="new")
    ap.add_argument("--take", nargs="+", metavar="ID", help="mark these notes taken")
    ap.add_argument("--folder", type=Path, default=None)
    args = ap.parse_args(argv)
    folder = Folder(args.folder or default_folder())
    if args.take:
        n = folder.queue.take(args.take)
        print(f"{n} note{'s' if n != 1 else ''} taken")
        return 0
    if args.what == "statement":
        print(folder.statement().markdown() or "(no points)")
        print("\nexceptions by kind:", kinds(folder.exceptions.all()) or "none")
        return 0
    print(markdown(folder.queue.new()) or "no new notes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
