"""Hard-coded styling, counted by kind (no Qt): the ratchet behind the design tokens (D69).

The codegraph night run's styling hook lists the lines of our Qt code that carry styling by hand
(colours, pixel sizes, margins and spacing, corner radii) so the counts can be watched night by
night. A host's test holds each file's count per kind to a checked-in **baseline**: a count may
fall, never rise. One count per matching line and kind, ``*.py`` files only.

Two methods:

- ``values`` (the default, 2026-12-20, round 2): only **real values** count. A colour is ``#``
  and 3, 4, 6 or 8 hex digits, not part of a name (``QFrame#mpanel``, ``#add-channel``) and not a
  style sheet selector (``#add {``), or ``QColor(`` with a number; a margin is
  ``setContentsMargins`` or ``setSpacing`` with a non-zero literal, or ``padding`` / ``margin``
  with one; a radius is ``border-…radius`` with a non-zero literal, or ``drawRoundedRect`` /
  ``addRoundedRect`` whose corner arguments (the last two) hold one. A token in place of the
  number (``{space(1)}px``, ``D.space(1)``, ``radius("large")``, ``BORDER["thin"]``) is not a
  literal.
- ``hook``: the night hook's own patterns (codegraph's ``nightly.d/80-styling.sh``), which count
  ``padding:``, ``margin:`` and radius lines whatever their value; kept so the hook's numbers can
  be read beside ours until the hook follows.

``python -m graphkit_core.mwidget.hard_coded SRC [--baseline FILE] [--write] [--method hook]``
prints the totals, checks ``SRC`` against a baseline, or (with ``--write``) writes the baseline.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# the hook's patterns (codegraph's nightly.d/80-styling.sh), kind by kind, in its order
HOOK: dict[str, re.Pattern[str]] = {
    "colour": re.compile(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?\b|#[0-9A-Fa-f]{3}\b|QColor\( *[0-9]"),
    "px": re.compile(r"[0-9]+ ?px\b|setPixelSize\( *[0-9]|setPointSize\( *[0-9]"),
    "margins": re.compile(r"setContentsMargins\( *[0-9]|setSpacing\( *[0-9]|padding *:|margin *:"),
    "radius": re.compile(r"border-radius|addRoundedRect|drawRoundedRect"),
}
KINDS = tuple(HOOK)
METHODS = ("values", "hook")

_HEX = re.compile(
    r"(?<![\w#])#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3,4})(?![\w-])(?!\s*\{)"
)
_QCOLOR = re.compile(r"QColor\( *[0-9]")
_TOKEN = re.compile(r"\{[^{}]*\}|\b\w*(?:space|radius|px)\([^()]*\)|\b[A-Z_]+\[[^\]]*\]")
# a number not part of a name; a unit may follow (10px)
_NONZERO = re.compile(r"(?<![\w.])(?:[1-9][0-9]*(?:\.[0-9]*)?|0?\.[0-9]*[1-9][0-9]*)(?![0-9.])")
_CALL = re.compile(r"\b(setContentsMargins|setSpacing|drawRoundedRect|addRoundedRect)\(")
_CSS = re.compile(  # a style sheet property and its value (an f-string's {token} kept whole)
    r"\b(padding|margin|border(?:-[a-z]+)*-radius)(?:-[a-z]+)? *:((?:\{[^{}]*\}|[^;{}\"'])*)"
)

Counts = dict[str, dict[str, int]]  # file (relative, /-separated) -> kind -> lines


def _literal(text: str) -> bool:
    """Whether ``text`` holds a non-zero number once the tokens in it are taken out."""
    return bool(_NONZERO.search(_TOKEN.sub(" ", text)))


def _args(text: str) -> list[str]:
    """The top-level arguments of a call whose ``(`` was just before ``text`` (to its ``)`` or
    the end of the line)."""
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [*out, cur]


def _value_kinds(line: str) -> set[str]:
    kinds = set()
    if _HEX.search(line) or _QCOLOR.search(line):
        kinds.add("colour")
    if HOOK["px"].search(line):
        kinds.add("px")
    for m in _CALL.finditer(line):
        args = _args(line[m.end() :])
        if m.group(1) in ("setContentsMargins", "setSpacing"):
            if any(_literal(a) for a in args):
                kinds.add("margins")
        elif len(args) >= 3 and any(_literal(a) for a in args[-2:]):
            kinds.add("radius")
    for m in _CSS.finditer(line):
        if _literal(m.group(2)):
            kinds.add("radius" if m.group(1).endswith("radius") else "margins")
    return kinds


def count_text(text: str, method: str = "values") -> dict[str, int]:
    """Lines of ``text`` that carry each kind (a line may count under several kinds)."""
    lines = text.splitlines()
    if method == "hook":
        return {k: sum(1 for line in lines if rx.search(line)) for k, rx in HOOK.items()}
    found = [_value_kinds(line) for line in lines]
    return {k: sum(1 for f in found if k in f) for k in KINDS}


def count_tree(root: Path, method: str = "values") -> Counts:
    """Each ``*.py`` file under ``root`` with any hard-coded styling: its counts by kind, keyed
    by its path relative to ``root``."""
    out: Counts = {}
    for path in sorted(root.rglob("*.py")):
        counts = count_text(path.read_text(encoding="utf-8"), method)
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
    ap.add_argument("--method", choices=METHODS, default="values", help="how to count")
    a = ap.parse_args(argv)
    current = count_tree(a.src, a.method)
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
