"""Composite rules (D65): when a pattern holds for a set of nodes, present them as one.

A perspective's rules conclude about one node at a time (its colour, its outline). A **composite
rule** concludes about a set of nodes, in three parts:

- **match**: a named pattern, asked of each node (``guard``: a decision whose one branch goes
  straight to a given type, a raise, and whose other goes on; ``of-type``: a node of the types
  named);
- **gather**: which matches become one (``leading-run``: those met one after another from the
  start; ``adjacent-run``: any such run; ``before-first-change``: the check phase, every block
  met before the first that changes something; ``each``: all of them, a row each);
- **present**: how the gathering is shown (``repeat``: one box with a label, a count and a row
  per member, each with its mark; what a row leads to on failure is folded into its mark).

``composed`` runs them on a copy of the graph, so the facts stay whole (D56): graph in, the graph
to show out, with what each rule did and the **near misses** (nodes the pattern matched and the
gathering left out), for the exception hook. No model is in the loop: reasoning, a person's or a
model's, writes the rules, and this runs them every time.

The rules are **order-free**: in each pass every rule is asked of the same graph, gatherings that
claim the same nodes are settled by size and then by the rules' names, never by the order the
rules were written or loaded. The **loop guard**: a rule never matches a node its own pass made,
and the passes stop at a limit; when they do, the outcome says so.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from graphkit_core.model import Edge, Graph, Node

PASSES = 4  # passes before the loop guard stops them
PRESENTED = "presented"  # the property of a node a composite rule made: how it is presented
MATCH_KEYS = {
    "guard": ("pattern", "type", "fails", "to", "passes"),
    "of-type": ("pattern", "types"),
}
GATHER_KEYS = {
    "leading-run": ("how", "from", "via", "min"),
    "adjacent-run": ("how", "min"),
    "before-first-change": ("how", "from", "via", "min", "change"),
    "each": ("how", "with", "min"),
}
PRESENT_KEYS = {
    "repeat": (
        "form",
        "label",
        "row",
        "mark",
        "then",
        "type",
        "colour",
        "order",
        "place",
        "at",
    ),
}
ORDERS = ("as-written", "cheapest-first")
PLACES = ("first", "mean", "min", "max")
RULE_KEYS = ("name", "says", "from", "like", "match", "gather", "present", "near_miss")

COMPOSE_VOCABULARY: Mapping[str, Any] = MappingProxyType(
    {
        "name": "required, unique; a rule set's compose names it",
        "says": "one line: what it does",
        "from": "provenance: who or what wrote it",
        "like": "another composite rule's name: its parts, with the ones given here changed",
        "match": "{pattern = 'guard', type = 'Decision', fails = 'yes', to = 'Raise', "
        "passes = 'no'} (a decision whose one branch goes straight to a raise) or "
        "{pattern = 'of-type', types = [...]}",
        "gather": "{how = 'leading-run' | 'adjacent-run' | 'before-first-change' | 'each', "
        "min = 2}; leading-run and before-first-change start at the first node of type "
        "'from' (Start) and follow 'via' (then); before-first-change takes change = {types = "
        "['Writes'], checks = 'check_', calls = 'calls'}: what counts as a change (a node of "
        "those types, or a step calling anything but checks); each takes with = [types]: a "
        "node of those types leading into a match goes first in its row",
        "present": "{form = 'repeat', label, row = 'name' | 'cause' | a property, mark = "
        "'raise', then = 'passed' (the word on the line out), type = 'Group', colour, order = "
        "'as-written' | 'cheapest-first' (a row moved up is marked), place = {property = "
        "'first' | 'mean' | 'min' | 'max'} (from the members), at = {property = value}}",
        "near_miss": "{why = '...'}: said of a node the pattern matched and the gathering "
        "left out; it goes to the exception hook",
    }
)


class CompositeRuleError(ValueError):
    """A composite rule that cannot run; the message says where and what is allowed."""


@dataclass(frozen=True)
class CompositeRule:
    """match -> gather -> present, with where it comes from."""

    name: str
    match: Mapping[str, Any]
    gather: Mapping[str, Any]
    present: Mapping[str, Any]
    says: str = ""
    provenance: str = ""
    why_near: str = "matches the pattern, not the gathering"
    like: str | None = None  # the rule it was built on

    def to_dict(self) -> dict[str, Any]:
        """Its file form, whole (a rule built ``like`` another is written out in full)."""
        out: dict[str, Any] = {"name": self.name}
        if self.says:
            out["says"] = self.says
        if self.provenance:
            out["from"] = self.provenance
        out |= {"match": _plain(self.match), "gather": _plain(self.gather)}
        out["present"] = _plain(self.present)
        out["near_miss"] = {"why": self.why_near}
        return out


@dataclass(frozen=True)
class Applied:
    """What one rule did once: the nodes it took, and the node it made of them."""

    rule: str
    members: tuple[str, ...]
    node: str
    passed: int  # the pass it happened in
    provenance: str = ""


@dataclass(frozen=True)
class NearMiss:
    """A node the pattern matched and the gathering left out: for review (the exception hook)."""

    rule: str
    node: str
    label: str
    why: str

    def to_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "node": self.node, "label": self.label, "why": self.why}


@dataclass(frozen=True)
class Outcome:
    graph: Graph  # the graph to show
    applied: tuple[Applied, ...] = ()
    near: tuple[NearMiss, ...] = ()
    passes: int = 0
    stopped: str = ""  # said when the loop guard stopped the passes

    def made(self, rule: str) -> list[str]:
        """The nodes ``rule`` made."""
        return [a.node for a in self.applied if a.rule == rule]


# ---- reading -------------------------------------------------------------------------------


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def _merged(base: Mapping[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        b = base.get(k)
        out[k] = _merged(b, v) if isinstance(v, Mapping) and isinstance(b, Mapping) else v
    return out


def _fail(where: str, msg: str) -> CompositeRuleError:
    return CompositeRuleError(f"{where}: {msg}")


def _check_part(at: str, raw: Any, kind_key: str, keys: Mapping[str, tuple[str, ...]]) -> None:
    if not isinstance(raw, Mapping):
        raise _fail(at, f"a table with {kind_key} = one of {', '.join(keys)}")
    kind = raw.get(kind_key)
    if kind not in keys:
        raise _fail(f"{at}.{kind_key}", f"one of {', '.join(keys)}, not {kind!r}")
    if extra := set(raw) - set(keys[kind]):
        raise _fail(at, f"unknown {sorted(extra)} for {kind}; keys: {', '.join(keys[kind])}")
    if "min" in raw and (isinstance(raw["min"], bool) or not isinstance(raw["min"], int)):
        raise _fail(f"{at}.min", "a whole number")


def _check(at: str, raw: Mapping[str, Any]) -> None:
    _check_part(f"{at}.match", raw.get("match"), "pattern", MATCH_KEYS)
    _check_part(f"{at}.gather", raw.get("gather"), "how", GATHER_KEYS)
    _check_part(f"{at}.present", raw.get("present"), "form", PRESENT_KEYS)
    present = raw["present"]
    if not isinstance(present.get("label"), str) or not present["label"]:
        raise _fail(f"{at}.present.label", "required, the box's title")
    if present.get("order", "as-written") not in ORDERS:
        raise _fail(f"{at}.present.order", f"one of {', '.join(ORDERS)}")
    for k, v in (present.get("place") or {}).items():
        if v not in PLACES:
            raise _fail(f"{at}.present.place.{k}", f"one of {', '.join(PLACES)}")
    if raw["match"]["pattern"] == "of-type" and not raw["match"].get("types"):
        raise _fail(f"{at}.match.types", "required: the node types it matches")


def parse_composites(raw: Any) -> tuple[CompositeRule, ...]:
    """The ``[[compose]]`` section of a perspective, checked, each ``like`` worked out."""
    if not isinstance(raw, list):
        raise _fail("compose", "an array of tables ([[compose]])")
    by_name: dict[str, Mapping[str, Any]] = {}
    for i, r in enumerate(raw):
        at = f"compose[{i}]"
        if not isinstance(r, Mapping):
            raise _fail(at, f"a table with {', '.join(RULE_KEYS)}")
        if extra := set(r) - set(RULE_KEYS):
            raise _fail(at, f"unknown {sorted(extra)}; keys: {', '.join(RULE_KEYS)}")
        name = r.get("name")
        if not isinstance(name, str) or not name:
            raise _fail(f"{at}.name", "required, a non-empty string")
        if name in by_name:
            raise _fail(f"{at}.name", f"{name!r} twice")
        by_name[name] = r

    def whole(name: str, seen: tuple[str, ...]) -> dict[str, Any]:
        r = by_name[name]
        base = r.get("like")
        if base is None:
            return dict(r)
        if base not in by_name:
            raise _fail(f"compose {name}.like", f"no composite rule {base!r}")
        if base in seen:
            raise _fail(f"compose {name}.like", f"goes round: {' -> '.join((*seen, base))}")
        return _merged(whole(base, (*seen, base)), {k: v for k, v in r.items() if k != "like"})

    out = []
    for i, name in enumerate(by_name):
        full = whole(name, (name,))
        _check(f"compose[{i}]", full)
        near = full.get("near_miss") or {}
        out.append(
            CompositeRule(
                name=name,
                match=MappingProxyType(dict(full["match"])),
                gather=MappingProxyType(dict(full["gather"])),
                present=MappingProxyType(dict(full["present"])),
                says=str(by_name[name].get("says", "")),
                provenance=str(full.get("from", "")),
                why_near=str(near.get("why", CompositeRule.why_near)),
                like=by_name[name].get("like"),
            )
        )
    return tuple(out)


# ---- patterns: is this node one? -----------------------------------------------------------


def links_from(graph: Graph, node: str) -> dict[str, list[str]]:
    """The node's outgoing links by their type (a control flow's yes, no, then)."""
    out: dict[str, list[str]] = {}
    for e in graph.edges_of(node, "out"):
        out.setdefault(e.type, []).append(e.target)
    return out


def guard(graph: Graph, node: str, m: Mapping[str, Any]) -> bool:
    """A decision whose one branch goes straight to a raise, and whose other goes on."""
    if graph.node(node).type != m.get("type", "Decision"):
        return False
    out = links_from(graph, node)
    fail, go = out.get(m.get("fails", "yes"), []), out.get(m.get("passes", "no"), [])
    return len(fail) == 1 and graph.node(fail[0]).type == m.get("to", "Raise") and len(go) == 1


def of_type(graph: Graph, node: str, m: Mapping[str, Any]) -> bool:
    types = m["types"]
    return graph.node(node).type in ([types] if isinstance(types, str) else types)


PATTERNS: Mapping[str, Callable[[Graph, str, Mapping[str, Any]], bool]] = MappingProxyType(
    {"guard": guard, "of-type": of_type}
)

# ---- gatherings: which matches become one --------------------------------------------------
Rows = list[list[str]]  # a gathering: rows, each the node it stands for first, then what it holds


def _start(graph: Graph, g: Mapping[str, Any]) -> str | None:
    kind = g.get("from", "Start")
    return next((i for i, n in graph.nodes.items() if n.type == kind), None)


def leading_run(graph: Graph, matches: set[str], g: Mapping, m: Mapping) -> list[Rows]:
    """The matches met one after another from the start, before anything else happens."""
    start = _start(graph, g)
    if start is None:
        return []
    nxt = links_from(graph, start).get(g.get("via", "then"), [])
    run: Rows = []
    while len(nxt) == 1 and nxt[0] in matches and [nxt[0]] not in run:
        run.append([nxt[0]])
        nxt = links_from(graph, nxt[0]).get(m.get("passes", "no"), [])
    return [run] if len(run) >= g.get("min", 2) else []


def adjacent_run(graph: Graph, matches: set[str], g: Mapping, m: Mapping) -> list[Rows]:
    """Every run of matches, each leading straight to the next, wherever it stands."""
    passes = m.get("passes", "no")
    following = {
        x: nxt[0]
        for x in matches
        if len(nxt := links_from(graph, x).get(passes, [])) == 1 and nxt[0] in matches
    }
    heads = [x for x in graph.nodes if x in matches and x not in following.values()]
    out = []
    for head in heads:
        run, x = [[head]], head
        while x in following and [following[x]] not in run:
            x = following[x]
            run.append([x])
        if len(run) >= g.get("min", 2):
            out.append(run)
    return out


def reach(graph: Graph, node: str) -> dict[str, int]:
    """Every node reachable from ``node`` (itself included), with its distance."""
    seen, todo = {node: 0}, [node]
    while todo:
        n = todo.pop(0)
        for e in graph.edges_of(n, "out"):
            if e.target not in seen:
                seen[e.target] = seen[n] + 1
                todo.append(e.target)
    return seen


def calls_of(node: Node, g: Mapping[str, Any]) -> list[str]:
    """The names a block calls (its ``calls`` property, or the one ``change.calls`` names)."""
    calls = node.properties.get((g.get("change") or {}).get("calls", "calls"))
    if isinstance(calls, str):
        return [c.strip() for c in calls.split(",") if c.strip()]
    return [str(c) for c in calls or ()]


def is_change(graph: Graph, node: str, g: Mapping[str, Any]) -> bool:
    """Whether the block changes something outside: a node of the change's types (writes), or
    a step that calls anything but checks."""
    n, c = graph.node(node), g.get("change") or {}
    if n.type in c.get("types", ["Writes"]):
        return True
    calls = calls_of(n, g)
    checks = c.get("checks", "check_")
    return n.type == "Step" and bool(calls) and not all(x.startswith(checks) for x in calls)


def before_first_change(graph: Graph, matches: set[str], g: Mapping, m: Mapping) -> list[Rows]:
    """The check phase: from the start, every block met before the first that changes
    something (owner, 2026-12-17: a sanity check is anything that can refuse before the first
    change). A guard is a row; a decision whose branches meet again, changing nothing, is one
    row with all it holds; a step that only checks is a row."""
    start = _start(graph, g)
    if start is None:
        return []
    passes = m.get("passes", "no")
    nxt, rows = links_from(graph, start).get(g.get("via", "then"), []), []
    seen: set[str] = set()
    while len(nxt) == 1 and nxt[0] not in seen and not is_change(graph, nxt[0], g):
        cur = nxt[0]
        seen.add(cur)
        kind = graph.node(cur).type
        out = links_from(graph, cur)
        if cur in matches:
            rows.append([cur])
            nxt = out.get(passes, [])
        elif kind == m.get("type", "Decision"):
            branches = [reach(graph, b) for bs in out.values() for b in bs]
            meet = set.intersection(*(set(r) for r in branches)) if branches else set()
            if not meet:
                break
            join = min(meet, key=lambda x: (max(r[x] for r in branches), x))
            after = set(reach(graph, join))
            index = {x: k for k, x in enumerate(graph.nodes)}
            held = sorted({x for r in branches for x in r if x not in after}, key=index.get)
            if any(is_change(graph, x, g) for x in held):
                break
            rows.append([cur, *held])
            nxt = [join]
        elif kind == "Step":
            rows.append([cur])
            nxt = out.get(g.get("via", "then"), [])
        else:
            break
    return [rows] if sum(1 for r in rows if r[0] in matches) >= g.get("min", 2) else []


def each(graph: Graph, matches: set[str], g: Mapping, m: Mapping) -> list[Rows]:
    """All matches in one gathering, a row each, in the graph's order; a match reached through
    a node of a type in ``with`` (a handler) has that node first in its row."""
    with_ = set(g.get("with") or ())
    rows = []
    for x in (i for i in graph.nodes if i in matches):
        into = [e.source for e in graph.edges_of(x, "in") if graph.node(e.source).type in with_]
        rows.append([*into, x])
    return [rows] if len(rows) >= g.get("min", 2) else []


GATHERINGS: Mapping[str, Callable[[Graph, set[str], Mapping, Mapping], list[Rows]]] = (
    MappingProxyType(
        {
            "leading-run": leading_run,
            "adjacent-run": adjacent_run,
            "before-first-change": before_first_change,
            "each": each,
        }
    )
)

# ---- forms: how a gathering is shown -------------------------------------------------------


def _failing(graph: Graph, rows: Rows, m: Mapping[str, Any]) -> list[str]:
    """What the rows lead to on failure (the raises their decisions go straight to)."""
    to = m.get("to", "Raise")
    fails = m.get("fails", "yes")
    return [
        b
        for r in rows
        for x in r
        for b in links_from(graph, x).get(fails, [])
        if graph.node(b).type == to
    ]


def claims(graph: Graph, rule: CompositeRule, rows: Rows) -> set[str]:
    """Every node a gathering takes away: its rows, and what they lead to on failure."""
    return {x for r in rows for x in r} | set(_failing(graph, rows, rule.match))


def _lines(node: Node) -> list[str]:
    return [x for x in str(node.properties.get("note", "")).splitlines() if x.strip()]


def _row_text(graph: Graph, row: list[str], p: Mapping[str, Any]) -> str:
    head = graph.node(row[0])
    key = p.get("row", "name")
    return head.label if key in ("name", "label") else str(head.properties.get(key, head.label))


def _row(graph: Graph, rule: CompositeRule, row: list[str], g: Mapping, gone: set[str]) -> dict:
    """One row: its text, its mark, and what is folded into the mark."""
    m, p = rule.match, rule.present
    to = m.get("to", "Raise")
    if p.get("row") == "cause":  # named by what leads into it
        into = [e.source for e in graph.edges_of(row[0], "in") if e.source not in gone]
        texts = []
        for a in into:
            n = graph.node(a)
            if n.type == m.get("type", "Decision"):
                texts.append(n.label)
            else:
                texts.append((", ".join(calls_of(n, g)) or n.label) + " fails")
        text = " / ".join(texts) or graph.node(row[0]).label
        folds = [
            str(graph.node(x).properties.get("note", "")) for x in row if graph.node(x).type == to
        ]
    else:  # a guard's condition; a row holding more: the checks it calls
        raises = _failing(graph, [row], m) + [x for x in row[1:] if graph.node(x).type == to]
        calls = list(dict.fromkeys(c for x in row for c in calls_of(graph.node(x), g)))
        if len(row) == 1 and raises:
            text = _row_text(graph, row, p)
        else:
            text = "checks " + ", ".join(calls) if calls else _row_text(graph, row, p)
        folds = [str(graph.node(b).properties.get("note", "")) for b in dict.fromkeys(raises)]
        if calls:
            folds.append(f"may raise inside {', '.join(calls)} (not seen in this graph)")
    lines = _lines(graph.node(row[0]))
    return {
        "text": text,
        "mark": p.get("mark") if folds else None,
        "folds": folds,
        "nodes": list(row),
        "first_line": lines[0] if lines else "",
        "last_line": lines[-1] if lines else "",
    }


def _cost(graph: Graph, rule: CompositeRule, row: list[str]) -> int:
    """A plain guard costs least; a row that calls checks costs more."""
    return 0 if len(row) == 1 and guard(graph, row[0], rule.match) else 1


def _place(graph: Graph, members: list[str], how: Mapping[str, str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for prop, way in how.items():
        values = [
            v
            for x in members
            if isinstance(v := graph.node(x).properties.get(prop), int | float)
            and not isinstance(v, bool)
        ]
        if not values:
            continue
        out[prop] = {
            "first": values[0],
            "mean": sum(values) / len(values),
            "min": min(values),
            "max": max(values),
        }[way]
    return out


def repeat(graph: Graph, rule: CompositeRule, rows_: Rows) -> str:
    """One box in place of the members: a label, then one row per member (only what ``row``
    names), each with its ``mark``; what a row leads to on failure is folded into the mark.
    Returns the made node's id."""
    p, g = rule.present, rule.gather
    members = [r[0] for r in rows_]
    made = f"{rule.name}:{members[0]}"
    gone = claims(graph, rule, rows_)
    order = list(range(len(rows_)))
    if p.get("order") == "cheapest-first":
        order.sort(key=lambda i: _cost(graph, rule, rows_[i]))
    rows = [_row(graph, rule, rows_[i], g, gone) for i in order]
    for k, i in enumerate(order):
        if k < i:  # earlier than the code has it: the code would change to match
            rows[k]["moved"] = "up"
            rows[k]["was"] = i
    properties: dict[str, Any] = {
        "note": "\n".join(
            f"{r['text']} -> {r['folds'][0]}" if r["folds"] else r["text"] for r in rows
        ),
        **_place(graph, members, p.get("place") or {}),
        **dict(p.get("at") or {}),
        PRESENTED: {
            "form": p["form"],
            "rule": rule.name,
            "from": rule.provenance,
            "color": p.get("colour"),
            "rows": rows,
            "members": [x for r in rows_ for x in r],
        },
    }
    outside_in = [e for x in gone for e in graph.edges_of(x, "in") if e.source not in gone]
    after = {e.target for x in gone for e in graph.edges_of(x, "out") if e.target not in gone}
    with graph.batch():
        graph.add_node(Node(made, p.get("type", "Group"), p["label"], properties, computed=True))
        for e in sorted(outside_in, key=lambda e: e.id):  # what led in now leads to the box
            graph.add_edge(Edge(f"{e.source}-{e.type}-{made}", e.type, e.source, made))
        then = p.get("then", "passed")
        for b in sorted(after):
            graph.add_edge(Edge(f"{made}-{then}-{b}", then, made, b))
        for x in gone:
            graph.remove_node(x)
    return made


FORMS: Mapping[str, Callable[[Graph, CompositeRule, Rows], str]] = MappingProxyType(
    {"repeat": repeat}
)

# ---- running them --------------------------------------------------------------------------


def copy(graph: Graph) -> Graph:
    """A graph of its own with the same facts (nodes and edges are frozen: shared, not copied)."""
    out = Graph()
    with out.batch():
        for n in graph.nodes.values():
            out.add_node(n)
        for e in graph.edges.values():
            out.add_edge(e)
    return out


@dataclass
class _Offer:
    rule: CompositeRule
    rows: Rows
    takes: set[str] = field(default_factory=set)


def composed(graph: Graph, rules: Sequence[CompositeRule], limit: int = PASSES) -> Outcome:
    """The graph to show when ``rules`` present ``graph``: worked out on a copy, so the facts
    stay whole (D56). Order-free, with the loop guard (see the module's text)."""
    g = copy(graph)
    made_by: dict[str, str] = {}
    applied: list[Applied] = []
    near: dict[tuple[str, str], str] = {}
    passes, stopped = 0, ""
    ordered = sorted(rules, key=lambda r: r.name)
    while rules:
        if passes == limit:
            still = sorted({o.rule.name for o in _offers(g, ordered, made_by, {})})
            if still:
                stopped = f"stopped after {limit} passes; still matching: {', '.join(still)}"
            break
        passes += 1
        offers = _offers(g, ordered, made_by, near)
        taken: set[str] = set()
        accepted = []
        for o in sorted(offers, key=lambda o: (-len(o.takes), o.rule.name, o.rows[0][0])):
            if o.takes & taken:  # another rule's gathering holds some of them
                for r in o.rows:
                    near[(o.rule.name, r[0])] = "gathered, but another rule took some of them"
                continue
            accepted.append(o)
            taken |= o.takes
        if not accepted:
            break
        for o in sorted(accepted, key=lambda o: (o.rule.name, o.rows[0][0])):
            node = FORMS[o.rule.present["form"]](g, o.rule, o.rows)
            made_by[node] = o.rule.name
            members = tuple(x for r in o.rows for x in r)
            applied.append(Applied(o.rule.name, members, node, passes, o.rule.provenance))
    misses = tuple(
        NearMiss(rule, node, g.node(node).label, why)
        for (rule, node), why in sorted(near.items())
        if node in g
    )
    return Outcome(g, tuple(applied), misses, passes, stopped)


def _offers(
    g: Graph,
    rules: Iterable[CompositeRule],
    made_by: Mapping[str, str],
    near: dict[tuple[str, str], str],
) -> list[_Offer]:
    """Every gathering each rule finds in ``g`` as it is now; the matches left out are noted
    in ``near``."""
    out = []
    for rule in rules:
        pattern = PATTERNS[rule.match["pattern"]]
        # the loop guard: a rule never matches what its own pass made
        matches = {i for i in g.nodes if made_by.get(i) != rule.name and pattern(g, i, rule.match)}
        found = GATHERINGS[rule.gather["how"]](g, matches, rule.gather, rule.match)
        gathered = {x for rows in found for r in rows for x in r}
        for x in matches - gathered:
            near.setdefault((rule.name, x), rule.why_near)
        out += [_Offer(rule, rows, claims(g, rule, rows)) for rows in found]
    return out


def show_in(target: Graph, shown: Graph) -> None:
    """Make ``target`` (a view's graph) the same as ``shown``, touching only what differs, in
    one change. A node whose type or name changed is a new node to a view, under the same id."""
    with target.batch():
        for i in [i for i, e in target.edges.items() if shown.edges.get(i) != e]:
            target.remove_edge(i)
        for i in [
            i
            for i, n in target.nodes.items()
            if i not in shown or (shown.node(i).type, shown.node(i).label) != (n.type, n.label)
        ]:
            target.remove_node(i)
        for i, n in shown.nodes.items():
            if target.nodes.get(i) != n:
                target.add_node(n)
        for i, e in shown.edges.items():
            if i not in target.edges:
                target.add_edge(e)
