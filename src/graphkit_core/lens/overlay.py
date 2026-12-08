"""What a host hands the view for lenses (D26; no Qt): overlay values and lens memberships.

A perspective's rules (``graphkit_core.perspective.resolve``) see a node's **overlay values** as
properties and match on **lens membership**; both are plain mappings, so the perspective package
knows nothing of results collections. This module makes them from the lens model.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from graphkit_core.lens.format import LensError, LensStore, members
from graphkit_core.lens.results import Results, ResultsError


def overlay_values(
    collections: Iterable[Results],
    revision: str | None = None,
    uids: Iterable[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Node id -> its overlay values from every collection (``<job>.<field>``, ``<job>.review``
    and, with the graph's ``revision``, ``<job>.stale``); only ``uids`` when given (the nodes
    shown). Records without an answer give none."""
    wanted = set(uids) if uids is not None else None
    out: dict[str, dict[str, Any]] = {}
    for res in collections:
        for uid, rec in res.records.items():
            if not rec.answer or (wanted is not None and uid not in wanted):
                continue
            out.setdefault(uid, {}).update(res.overlay(uid, revision))
    return out


def memberships(
    names: Iterable[str],
    store: LensStore,
    results_for: Callable[[str], Results] | None = None,
    run_query: Callable[[str, Mapping[str, Any]], Iterable[str]] | None = None,
) -> tuple[dict[str, frozenset[str]], list[str]]:
    """Each named lens's members (by the name given, as a rule names it), and what could not
    be found; a lens that fails has no members."""
    out: dict[str, frozenset[str]] = {}
    problems: list[str] = []
    for name in dict.fromkeys(names):
        try:
            out[name] = frozenset(members(store.load(name), results_for, run_query).uids)
        except (LensError, ResultsError, KeyError, OSError) as exc:
            out[name] = frozenset()
            problems.append(f"lens {name}: {exc}")
    return out, problems
