"""Hard-coded styling, counted by kind (no Qt): the ratchet behind the design tokens (D69).

The codegraph night run's styling hook lists the lines of our Qt code that carry styling by hand
(colours, pixel sizes, margins and spacing, corner radii) so the counts can be watched night by
night. This module counts the same way - the same patterns, one count per matching line, ``*.py``
files only - so a host's test can hold each file's count per kind to a checked-in **baseline**: a
count may fall, never rise. A line using a token (``{space(1)}px``) is not counted where the
pattern needs a digit; ``padding:``, ``margin:`` and ``border-radius`` lines count whatever their
value, as in the hook.

``python -m graphkit_core.mwidget.hard_coded SRC [--baseline FILE] [--write]`` prints the totals,
checks ``SRC`` against a baseline, or (with ``--write``) writes the baseline from ``SRC``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# the hook's patterns (codegraph's nightly.d/80-styling.sh), kind by kind, in its order
KINDS: dict[str, re.Pattern[str]] = {
    "colour": re.compile(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?\b|#[0-9A-Fa-f]{3}\b|QColor\( *[0-9]"),
    "px": re.compile(r"[0-9]+ ?px\b|setPixelSize\( *[0-9]|setPointSize\( *[0-9]"),
    "margins": re.compile(r"setContentsMargins\( *[0-9]|setSpacing\( *[0-9]|padding *:|margin *:"),
    "radius": re.compile(r"border-radius|addRoundedRect|drawRoundedRect"),
}

Counts = dict[str, dict[str, int]]  # file (relative, /-separated) -> kind -> lines


def count_text(text: str) -> dict[str, int]:
    """Lines of ``text`` that match each kind (a line may count under several kinds)."""
    lines = text.splitlines()
    return {k: sum(1 for line in lines if rx.search(line)) for k, rx in KINDS.items()}


def count_tree(root: Path) -> Counts:
    """Each ``*.py`` file under ``root`` with any hard-coded styling: its counts by kind, keyed
    by its path relative to ``root``."""
    out: Counts = {}
    for path in sorted(root.rglob("*.py")):
        counts = count_text(path.read_text(encoding="utf-8"))
        if any(counts.values()):
            out[path.relative_to(root).as_posix()] = counts
    return out


def totals(counts: Counts) -> dict[str, int]:
    return {k: sum(c.get(k, 0) for c in counts.values()) for k in KINDS}


@dataclass
class Ratchet:
    """What changed against a baseline: (file, kind, was, now) for each rise and each fall."""

    rises: list[tuple[str, str, int, int]] = field(default_factory=list)
    falls: list[tuple[str, str, int, int]] = field(default_factory=list)

    @property
    def held(self) -> bool:
        return not self.rises


def compare(baseline: Counts, current: Counts) -> Ratchet:
    """Each file's count per kind against the baseline (a file missing from it counts 0)."""
    r = Ratchet()
    for f in sorted(set(baseline) | set(current)):
        for k in KINDS:
            was, now = baseline.get(f, {}).get(k, 0), current.get(f, {}).get(k, 0)
            if now > was:
                r.rises.append((f, k, was, now))
            elif now < was:
                r.falls.append((f, k, was, now))
    return r


def load(path: Path) -> Counts:
    return json.loads(path.read_text(encoding="utf-8"))["files"]


def dump(counts: Counts) -> str:
    """Baseline text: the totals (for reading only) and every file's counts, sorted."""
    files = {f: {k: c.get(k, 0) for k in KINDS} for f, c in sorted(counts.items())}
    return json.dumps({"totals": totals(counts), "files": files}, indent=1) + "\n"


def report(r: Ratchet) -> str:
    lines = [f"{f}: {k} rose {was} -> {now}" for f, k, was, now in r.rises]
    lines += [f"{f}: {k} fell {was} -> {now}" for f, k, was, now in r.falls]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m graphkit_core.mwidget.hard_coded")
    ap.add_argument("src", type=Path, help="the source folder to count (its *.py files)")
    ap.add_argument("--baseline", type=Path, help="the baseline file to check or write")
    ap.add_argument("--write", action="store_true", help="write the baseline from src")
    a = ap.parse_args(argv)
    current = count_tree(a.src)
    print(", ".join(f"{k} {n}" for k, n in totals(current).items()))
    if a.baseline and a.write:
        a.baseline.write_text(dump(current), encoding="utf-8")
        print(f"wrote {a.baseline}")
    elif a.baseline:
        r = compare(load(a.baseline), current)
        if text := report(r):
            print(text)
        return 0 if r.held else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
