"""The rule a claim is judged by (no Qt, D44): the instructions the model was given, when their
text can be had.

A record names its prompt (``provenance``: ``prompt``, a file's name, and ``prompt_sha``, the first
characters of the SHA-256 of that file). The text is taken only from a file of that name whose
hash matches: in the results collection, in the folder the collection is in, or in a folder the
person named in their settings. The name comes from a record, so it is used only when it is a plain
file name.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from graphkit_core.lens.doubt import PROSE
from graphkit_core.lens.results import Result, Results

MOST_BYTES = 500_000  # a longer file is no prompt
LEAST_SHA = 8  # characters: a shorter hash says too little
_HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*$")
_FENCE = re.compile(r"^ {0,3}(```|~~~)")


@dataclass(frozen=True)
class Rule:
    """``text``: the part that names the claim's fields, else all of it; ``left_out``: the
    headings of the other parts. Without a text, ``why`` says why not."""

    text: str = ""
    name: str = ""
    left_out: tuple[str, ...] = ()
    why: str = ""


def rule_of(results: Results, uid: str, folders: Iterable[str | Path] = ()) -> Rule:
    rec = results.records[uid]
    name, sha = (str(rec.provenance.get(k) or "") for k in ("prompt", "prompt_sha"))
    missing = "The rule this claim is judged by is not with these results"
    if not name:
        return Rule(why=f"{missing}: they do not name it.")
    if name != Path(name).name or name in (".", "..") or "\\" in name or not name.isprintable():
        return Rule(why=f"{missing}: the name they give is not a file's name.")
    if len(sha) < LEAST_SHA:
        return Rule(name=name, why=f"{missing}: they name {name}, but not which version of it.")
    another = False
    places = [results.run_dir, results.run_dir.parent, *(Path(f).expanduser() for f in folders)]
    for folder in places:
        try:
            with (folder / name).open("rb") as f:
                data = f.read(MOST_BYTES + 1)
            if len(data) > MOST_BYTES or not hashlib.sha256(data).hexdigest().startswith(sha):
                another = True
                continue
            return relevant(data.decode("utf-8"), name, rec)
        except (OSError, ValueError):
            continue
    if another:
        return Rule(name=name, why=f"{missing}: a file {name} is there, but with another text.")
    return Rule(name=name, why=f"{missing} ({name}).")


def relevant(text: str, name: str, rec: Result) -> Rule:
    """The parts under headings that name a field of the claim; all when none does."""
    fields = [k for k in rec.answer if k not in PROSE]
    parts: list[tuple[str, list[str]]] = [("", [])]
    fenced = ""
    for line in text.splitlines():
        if fence := _FENCE.match(line):
            fenced = "" if fenced == fence[1] else fenced or fence[1]
        heading = None if fenced else _HEADING.match(line)
        if heading:
            parts.append((heading[1], []))
        parts[-1][1].append(line)
    parts = [(head, lines) for head, lines in parts if any(line.strip() for line in lines)]
    named = re.compile(rf"(?<!\w)({'|'.join(map(re.escape, fields))})(?!\w)") if fields else None
    keep = [bool(named and named.search("\n".join(lines))) for _, lines in parts]
    if not any(keep):
        keep = [True] * len(parts)
    shown = "\n".join(
        line for (_, lines), on in zip(parts, keep, strict=True) if on for line in lines
    )
    out = tuple(
        head or "the beginning" for (head, _), on in zip(parts, keep, strict=True) if not on
    )
    if not shown.strip():
        return Rule(name=name, why=f"The rule's file, {name}, is empty.")
    return Rule(shown.strip("\n"), name, out)
