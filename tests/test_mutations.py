"""Mutations (D30): changes of what is in view, offered on a selected node."""

import pytest

from graphkit_core.journey import MutationError, bind, load_mutations, parse_mutations
from graphkit_core.model import Node

FILE = """
[[mutations]]
name = "called-by"
label = "Called by"
tip = "Who calls into it"
match = { type = "Component", where = { kind = "bundled" } }
requires = { where = { used_by = { gt = 0 } }, why = "Nothing calls it" }
perspective = "perspectives/called-by.toml"
params = { focus = "{id}", library = "{key}", title = "Who calls {label}", n = "{prop:used_by}" }

[[mutations]]
name = "inside"
label = "Inside"
match = { type = ["Component", "Class"] }
perspective = "saved-name"
"""


def test_offered_by_type_and_where_greyed_when_not_available(tmp_path):
    p = tmp_path / "m.toml"
    p.write_text(FILE)
    ms = load_mutations(p)
    coin = Node("Component:bundled:coin", "Component", "Coin3D", {"kind": "bundled", "used_by": 9})
    offers = ms.offered(coin)
    assert [(o.mutation.name, o.available) for o in offers] == [
        ("called-by", True),
        ("inside", True),
    ]
    assert ms.get("called-by").perspective == str(tmp_path / "perspectives" / "called-by.toml")
    assert bind(ms.get("called-by"), coin) == {
        "focus": "Component:bundled:coin",
        "library": "bundled:coin",
        "title": "Who calls Coin3D",
        "n": 9,  # a whole placeholder keeps its type
    }
    unused = Node("Component:bundled:x", "Component", "X", {"kind": "bundled", "used_by": 0})
    (off, _) = ms.offered(unused)
    assert not off.available and off.why == "Nothing calls it"
    gui = Node("Component:Gui", "Component", "Gui", {"kind": "module"})
    assert [o.mutation.name for o in ms.offered(gui)] == ["inside"]
    assert ms.offered(Node("F:f", "Function", "f")) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"label": ""}, "label: required"),
        ({"match": {"kind": "x"}}, "unknown"),
        ({"match": {"type": 3}}, "match.type"),
        ({"params": 3}, "params: a table"),
    ],
)
def test_bad_mutations(change, message):
    m = {"name": "a", "label": "A", "perspective": "p"} | change
    with pytest.raises(MutationError, match=message):
        parse_mutations({"mutations": [m]})


def test_where_sees_the_id_and_label():
    ms = parse_mutations(
        {
            "mutations": [
                {
                    "name": "coin",
                    "label": "Coin",
                    "perspective": "p.toml",
                    "match": {"where": {"id": "Component:bundled:coin"}},
                },
                {
                    "name": "gui",
                    "label": "Gui",
                    "perspective": "p.toml",
                    "match": {"where": {"label": "Gui"}},
                },
            ]
        }
    )
    coin = Node("Component:bundled:coin", "Component", "Coin3D", {})
    gui = Node("Component:Gui", "Component", "Gui", {})
    assert [o.mutation.name for o in ms.offered(coin)] == ["coin"]
    assert [o.mutation.name for o in ms.offered(gui)] == ["gui"]
