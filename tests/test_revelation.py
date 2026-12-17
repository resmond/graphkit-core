"""The Revelation-renderer's core (D66): spans with stable identity addresses, addresses, the
move model's two tenses, and the state a renderer draws. On a copy of Materials.add."""

from pathlib import Path

import pytest
import yaml

from graphkit_core.model import Edge, Graph, Node
from graphkit_core.perspective import composed, load
from graphkit_core.revelation import (
    Address,
    AddressError,
    SpanError,
    TrailEnd,
    addresses_for,
    change_for,
    parse_address,
    reveal,
    shown_for,
    spans_of,
)
from graphkit_core.revelation.colours import background, colour_of, highlighter, text_colour

FIXTURES = Path(__file__).parent / "fixtures"
SOURCE = (FIXTURES / "materials_add_source.txt").read_text(encoding="utf-8")
DEF = 6  # the copy's line of `def add(` (the real file's 301)


def line(text: str) -> int:
    """The copy's line number of the line that is ``text`` (stripped)."""
    return next(n for n, x in enumerate(SOURCE.splitlines(), 1) if x.strip() == text)


@pytest.fixture(scope="module")
def tree():
    return spans_of(SOURCE, "    def add(", "materials.py")


def flow() -> Graph:
    data = yaml.safe_load((FIXTURES / "materials-add-flow.yaml").read_text(encoding="utf-8"))
    g = Graph()
    for i, n in data["nodes"].items():
        g.add_node(Node(i, n["type"], n["name"], {k: v for k, v in n.items() if k != "type"}))
    for k, (a, kind, b) in enumerate(data["links"]):
        g.add_edge(Edge(f"e{k}", kind, a, b))
    return g


# ---- spans and their addresses ---------------------------------------------------------------
def test_the_blocks_are_the_flow_graphs(tree):
    data = yaml.safe_load((FIXTURES / "materials-add-flow.yaml").read_text(encoding="utf-8"))
    blocks = {k for k, n in data["nodes"].items() if n["type"] not in ("Trace point", "End")}
    assert set(tree.blocks) == blocks  # a graph node and its code are one fact
    assert tree.name == "Materials.add" and tree.function.kind == "function"


def test_line_ranges_are_worked_out_when_asked(tree):
    assert tree.lines("entry") == (DEF, line(") -> Material:"))
    # body-0: the docstring, title = title.strip(), and the header of `if not title:`
    assert tree.lines("body-0")[1] == line("if not title:")
    check = line("if not (self.root / item_id).is_dir():")
    assert tree.lines("body-7") == (check, check)  # the graph's block: the header that decides
    assert tree.lines("body-6-body-0-handlers-0") == (line("except NativeError as exc:"),) * 2
    # a statement holds its lines and the statements under it; a line its tokens
    st = tree.by_address["body-7"]  # the statement: its header and the raise under it
    assert tree.line_of(st.end - 1) == check + 1
    assert [c.kind for c in st.children] == ["line", "statement"]
    first = st.children[0]
    assert first.address == "body-7/L1" and first.children[0].address == "body-7/L1/T1"
    assert tree.columns("body-7") == (9, len(tree.text(check)))
    assert tree.owner(line("raise MaterialError(str(exc)) from None")) == (
        "body-6-body-0-handlers-0-body-0"
    )
    assert tree.block_at(line("label = check_label(label)")) == "body-4"
    with pytest.raises(SpanError):
        tree.span("body-99")


def test_a_docstring_stays_one_string_over_its_lines(tree):
    second = line('a native format (``native.NATIVE``)."""')
    kinds = {t.kind for t in tree.tokens(second)} - {"w", ""}
    assert kinds and all(k.startswith("s") for k in kinds)  # a string, not names


@pytest.mark.parametrize(
    ("text", "address"),
    [
        ("span:body-7", Address(id="body-7")),
        ("body-7", Address(id="body-7")),
        ("span:materials.py#L5-L11", Address(file="materials.py", lines=(5, 11))),
        ("span:materials.py#L6", Address(file="materials.py", lines=(6, 6))),
        ("span:materials.py#L6:42-80", Address(file="materials.py", lines=(6, 6), chars=(42, 80))),
        ("span:materials.py#body-7", Address(id="body-7", file="materials.py")),
    ],
)
def test_addresses_parse_and_print(text, address):
    assert parse_address(text) == address
    assert parse_address(str(address)) == address


@pytest.mark.parametrize("text", ["span:", "span:f.py#", "span:f.py#L9-L3", "span:f.py#L6:0-4"])
def test_bad_addresses_say_so(text):
    with pytest.raises(AddressError):
        parse_address(text)


def test_addresses_resolve_to_lines(tree):
    n = line("if not title:")
    assert tree.resolve(f"span:materials.py#L{n}:9-20") == [(n, (9, 20))]
    assert tree.resolve("span:body-3") == [(n + 2, None)]
    with pytest.raises(AddressError):
        tree.resolve("span:other.py#L5")


def test_colours_come_through_the_seam():
    kinds = [t.kind for t in highlighter().tokens("if x:\n    return 1\n")]
    assert "k" in kinds and colour_of("k")[0].startswith("#")
    assert background().startswith("#") and text_colour().startswith("#")


# ---- the move model: two tenses ----------------------------------------------------------------
@pytest.fixture(scope="module")
def change():
    p = load(FIXTURES / "materials-add.toml").choose("fail-fast")
    outcome = composed(flow(), p.composing)
    return change_for(p.chosen_set, outcome, lambda _file: SOURCE)


def test_the_change_is_moves_and_the_record_apart(change):
    m = change.moves[0]
    check = line("if not (self.root / item_id).is_dir():")
    assert (m.span, m.lines, m.before) == (
        "body-7",
        (check, check + 1),
        line("label = check_label(label)"),
    )
    assert change.record.diff.startswith("--- a/materials.py")  # the record: a unified diff
    assert "moved before" in change.record.said


def test_the_two_tenses_order_the_lines_and_end_the_trail(tree, change):
    check, label = (
        line("if not (self.root / item_id).is_dir():"),
        line("label = check_label(label)"),
    )
    after = line("parent = self._base(item_id) if shared else self._base(item_id) / PRIVATE")
    proposal = reveal(tree, change, "proposal")
    assert list(proposal.order) == list(range(tree.first_line, tree.last_line + 1))
    assert proposal.trail.origin == TrailEnd(check, "line")  # the dot at the span
    assert proposal.trail.destination == TrailEnd(label, "above")  # the arrow where it would go
    history = reveal(tree, change, "history")
    o = list(history.order)
    assert o[o.index(label) - 2 : o.index(label) + 1] == [check, check + 1, label]
    assert o.index(after) == o.index(check - 1) + 1  # it is gone from where it was
    assert history.trail.origin == TrailEnd(after, "above")  # the dot where it was
    assert history.trail.destination == TrailEnd(check, "line")  # the arrow where it is
    assert history.numbers[check] == label and history.numbers[label] == label + 2
    assert set(history.order) == set(proposal.order)
    assert reveal(tree, change, "history", trail=False).trail is None
    with pytest.raises(ValueError):
        reveal(tree, change, "future")


def test_emphasis_and_visibility_by_address(tree):
    r = reveal(
        tree,
        emphasise=["span:body-7", "span:materials.py#L12:9-14"],
        hide=["span:entry"],
        align=False,  # the code's own columns
    )
    first, _ = tree.lines("body-7")
    assert r.emphasis[first] is None and first + 1 not in r.emphasis
    assert r.emphasis[12] == (9, 14)
    assert r.hidden == frozenset(range(*(lambda a, b: (a, b + 1))(*tree.lines("entry"))))
    assert reveal(tree, emphasise=["span:inputs-checked"]).unknown == ("span:inputs-checked",)
    assert reveal(tree).trail is None  # no change: the code as it is, no trail


def test_graph_nodes_and_their_spans():
    p = load(FIXTURES / "materials-add.toml").choose("check-then-do")
    shown = composed(flow(), p.composing).graph
    box = next(i for i in shown.nodes if i.startswith("checks-first:"))
    assert "span:body-0" in addresses_for(shown, [box])  # a box stands for its members' code
    assert addresses_for(shown, ["body-8"]) == ["span:body-8"]
    assert shown_for(shown, "body-3") == box and shown_for(shown, "body-8") == "body-8"
    assert shown_for(shown, "nowhere") is None


def test_the_reveal_tool_drives_a_revealer():
    from graphkit_core.graph_tools import reveal_tools

    seen = []

    class Pane:
        def reveal(self, addresses=None, tense=None, trail=None):
            seen.append((addresses, tense, trail))
            return {"tense": tense or "proposal"}

    pane = None
    (tool,) = reveal_tools(lambda: pane)
    assert tool.name == "reveal" and tool.group == "revelation" and not tool.needs_approval
    assert "error" in tool.handler(tense="history")
    pane = Pane()
    assert tool.handler(addresses=["span:body-7"], tense="history") == {"tense": "history"}
    assert seen == [(["span:body-7"], "history", None)]


# ---- display-only formatting: parameters aligned (D66) ---------------------------------------
def test_the_signature_is_drawn_with_its_parameters_aligned(tree):
    r = reveal(tree)
    first, last = tree.lines("entry")
    params = [r.lines[n] for n in range(first, last + 1) if ":" in r.lines[n].text]
    params = [c for c in params if not c.text.strip().startswith(")")]
    assert len(params) == 15

    def starts(text: str) -> int:
        after = text.index(":") + 1
        return after + len(text[after:]) - len(text[after:].lstrip())

    ann = {starts(c.text) for c in params}
    assert len(ann) == 1  # every annotation starts in one column
    eq = {c.text.index(" = ") for c in params if " = " in c.text}
    assert len(eq) == 1  # every default too
    assert all(c.source and c.source != c.text for c in params[1:])  # drawn, not the code
    assert tree.text(first + 2) == "        item_id: str,"  # the code itself is untouched
    assert reveal(tree, align=False).lines[first + 2].text == "        item_id: str,"


def test_colours_and_emphasis_stay_on_their_characters(tree):
    n = line("origin: dict[str, str] | None = None,")
    src = tree.text(n)
    a = src.index("dict") + 1
    b = a + len("dict[str, str] | None") - 1
    r = reveal(tree, emphasise=[f"span:materials.py#L{n}:{a}-{b}"])
    c0, c1 = r.emphasis[n]
    assert r.lines[n].text[c0 - 1 : c1] == "dict[str, str] | None"
    for run in r.lines[n].runs:  # each coloured run covers the same text as in the code
        assert r.lines[n].text[run.start : run.end].strip() in src
