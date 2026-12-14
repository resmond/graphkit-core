"""A model's answer as a code exhibit (D41): the function at the revision it was judged at, with
the lines the answer names as its evidence shaded."""

from __future__ import annotations

from graphkit_core.exhibit.model import EVIDENCE, Exhibit, ExhibitError, Origin, Shade
from graphkit_core.exhibit.places import Lines
from graphkit_core.exhibit.sources import Checkouts
from graphkit_core.lens.doubt import evidence_lines
from graphkit_core.lens.results import Results


def result_exhibit(results: Results, uid: str, checkouts: Checkouts) -> Exhibit:
    """The code a result is about; ExhibitError says why it cannot be shown. Evidence in another
    file, or past the end of this one, is not on the page: the doubt names it."""
    rec = results.records[uid]
    if not rec.file or rec.line < 1:
        raise ExhibitError("the record does not say where its code is")
    project = str(rec.provenance.get("project") or results.project)
    origin = Origin(
        rec.file,
        rec.line,
        max(rec.end, rec.line),
        title=rec.symbol,
        project=project,
        revision=rec.revision,
        uid=uid,
    )
    ex = checkouts.open(origin)
    places = {  # the same line may be named twice
        Lines(e.first, e.last): e.inside
        for e in evidence_lines(rec)
        if e.first and e.file == rec.file and e.last <= len(ex.content)
    }
    return ex.shaded(
        [
            Shade(p, EVIDENCE, "" if inside else "outside the function")
            for p, inside in places.items()
        ]
    )


def first_evidence(exhibit: Exhibit) -> Lines | None:
    """Where to open it: the first of its evidence lines in the function, if there are any."""
    inside = [s.place for s in exhibit.shades if s.place.first in exhibit.origin.lines]
    return min(inside, key=lambda p: p.first, default=None)
