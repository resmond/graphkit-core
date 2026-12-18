"""Authoring a query by choosing offers (D67): offers, Cypher, sentence, noun phrases, rich
nodes, snuggles, the focus change and the preferences."""

import json
from pathlib import Path

import pytest

from graphkit_core.authoring import (
    EXAMPLES,
    HOLDABLE,
    STEPS,
    WAYS,
    Preferences,
    Query,
    Terrain,
    arrival,
    build,
    busy_ms,
    find,
    motion,
    outline_of,
    plural,
    plural_verb,
    rich_nodes,
    roles,
    short,
    snuggle,
    specs,
    tab_widths,
    timeline,
    verb,
)
from graphkit_core.authoring.preferences import CHOICES, OPTIONS, TUNING
from graphkit_core.perspective import loads
from graphkit_core.schema import Schema

FIXTURE = Path(__file__).parent / "fixtures" / "authoring-schema.json"

CLASS_CALLERS = [
    ("filter", "qname"),
    ("filter", "def"),
    ("optional", True),
    ("step", "CONTAINS", "out", "Function"),
    ("step", "CALLS", "in", "Function"),
]
CLASS_CALLERS_CYPHER = """MATCH (c:Class {project: $project})
WHERE c.qname = $qname AND c.def
OPTIONAL MATCH (c)-[:CONTAINS]->(f:Function)
OPTIONAL MATCH (f2:Function)-[:CALLS]->(f)
RETURN DISTINCT c, f, f2 LIMIT $limit"""
BIGGER = CLASS_CALLERS + [
    ("step", "DECLARED_IN", "out", "File"),
    ("move", "c"),
    ("step", "INHERITS", "out", "Class"),
    ("move", "c"),
    ("step", "CONTAINS", "out", "Field"),
    ("move", "f"),
    ("step", "OVERRIDES", "out", "Function"),
    ("move", "f"),
    ("step", "READS", "out", "Field"),
]


@pytest.fixture(scope="module")
def terrain() -> Terrain:
    return Terrain(Schema.from_dict(json.loads(FIXTURE.read_text())))


def test_words():
    assert verb("CALLS") == "calls" and verb("CALLS", backwards=True) == "is called by"
    assert verb("MADE_UP") == "made up" and verb("MADE_UP", True) == "is made up by"
    assert (
        plural("Class") == "Classes" and plural("File") == "Files" and plural("Entry") == "Entries"
    )
    assert plural_verb("calls") == "call" and plural_verb("is declared in") == "are declared in"
    assert plural_verb("uses as a type") == "use as a type"
    assert [short(n) for n in (950, 1234, 157000, 1_500_000)] == ["950", "1.2k", "157k", "1.5M"]


def test_terrain_leaves_out_the_umbrella_and_identities(terrain):
    assert "Symbol" not in terrain.counts
    assert all(s.label != "Symbol" and s.target != "Symbol" for s in terrain.steps)
    names = [p.name for p in terrain.filters_of("Class")]
    assert "uid" not in names and "project" not in names
    flags = [p.name for p in terrain.filters_of("Class") if p.flag]
    assert flags[0] == names[0] and "def" in flags  # flags first
    counts = [s.count for s in terrain.steps_from("Function")]
    assert counts == sorted(counts, reverse=True)


def test_class_callers_rebuilt_by_choosing_offers_alone(terrain):
    q = build(Query.start(terrain, "Class"), CLASS_CALLERS)
    assert q.cypher() == CLASS_CALLERS_CYPHER
    assert q.cursor == "f2"
    assert [s for _, s in q.statements()] == [
        "c is a Class whose qname is $qname and which is def.",
        "c contains f, a Function, if any.",
        "f2, a Function, calls f, if any.",
    ]


def test_the_bigger_query_and_its_noun_phrases(terrain):
    q = build(Query.start(terrain, "Class"), BIGGER)
    assert [v.name for v in q.vars] == ["c", "f", "f2", "fi", "c2", "fd", "f3", "fd2"]
    assert q.title("f2") == "f2: Functions that call f"
    assert q.title("fi") == "fi: Files f2 is declared in"
    assert q.phrase("c") == "the Class whose qname is $qname and which is def"
    assert q.phrase("fi", nested=True) == (
        "Files the Functions that call the Functions the Class whose qname is $qname and which "
        "is def contains are declared in"
    )
    assert q.tree()["c"] == ["f", "c2", "fd"]


def test_offers_move_with_the_cursor_and_filters_go_once_chosen(terrain):
    q = Query.start(terrain, "Class")
    before = {o.prop.name for o in q.offers() if o.kind == "filter"}
    q.choose(find(q, ("filter", "qname")))
    after = {o.prop.name for o in q.offers() if o.kind == "filter"}
    assert before - after == {"qname"}
    step = find(q, ("step", "CONTAINS", "out", "Function"))
    name, phrase = q.would_be(step)
    assert (name, phrase) == ("f", "Functions c contains") and len(q.vars) == 1
    q.choose(step)
    assert q.cursor == "f" and q.offers()[0].at == "f"
    assert all(o.at == "f" for o in q.offers())


def test_undo_and_start_again(terrain):
    q = build(Query.start(terrain, "Class"), CLASS_CALLERS)
    assert q.undo() and q.cursor == "f" and len(q.vars) == 2
    q.start_again()
    assert [v.name for v in q.vars] == ["c"] and not q.clauses and not q.filters
    assert q.undo() and len(q.vars) == 2


def test_flags_cycle_and_optional_toggles(terrain):
    q = Query.start(terrain, "Class")
    assert q.cycle_flag("c", "def") is True
    assert q.cycle_flag("c", "def") is False
    assert "WHERE NOT c.def" in q.cypher() and "which is not def" in q.statements()[0][1]
    assert q.cycle_flag("c", "def") is None
    q.choose(find(q, ("step", "CONTAINS", "out", "Function")))
    assert "MATCH (c)-[:CONTAINS]->(f:Function)" in q.cypher()
    q.toggle_optional("f")
    assert "OPTIONAL MATCH (c)-[:CONTAINS]" in q.cypher()


def test_a_move_not_offered_is_refused(terrain):
    with pytest.raises(LookupError):
        build(Query.start(terrain, "Class"), [("step", "CALLS", "out", "Nothing")])
    with pytest.raises(KeyError):
        Query.start(terrain, "Nothing")


def test_rich_nodes_are_the_cursor_by_default_and_rules_may_add_more(terrain):
    q = build(Query.start(terrain, "Class"), BIGGER)  # cursor fd2, parent f
    assert roles(q)["fd2"] == "cursor" and roles(q)["f"] == "parent"
    assert rich_nodes(q) == ["fd2"]
    assert rich_nodes(q, EXAMPLES["cursor + parent"]) == ["fd2", "f"]
    q.move("f")
    assert rich_nodes(q, EXAMPLES["cursor + parent + first child"]) == ["f", "c", "f2"]
    # a perspective's own rule composing a kind of view: every Class is rich too
    own = loads('name = "x"\n[[rules]]\nmatch = { type = "Class" }\nrich = true\n').rules
    assert rich_nodes(q, EXAMPLES["cursor"] + own) == ["f", "c", "c2"]


def test_snuggle_sides_corners_and_tab_widths(terrain):
    q = Query.start(terrain, "Function")
    sides = snuggle(q.offers(), per_side=3)
    assert len(sides["right"]) == 3 and all(o.step.direction == "out" for o in sides["right"])
    assert all(o.step.direction == "in" for o in sides["left"] + sides["top-left"])
    assert all(o.flag for o in sides["top"]) and all(not o.flag for o in sides["bottom"])
    outs = [o for o in q.offers() if o.kind == "step" and o.step.direction == "out"]
    assert len(sides["top-right"]) == len(outs) - 3
    w = tab_widths({"left": [10, 40], "right": [30], "top": [5], "bottom": [8, 9]})
    assert (
        w["left"] == [64, 64]
        and w["right"] == [64]
        and w["top"] == [33]
        and w["bottom"] == [33, 33]
    )
    own = tab_widths({"left": [10, 40]}, rule="each tab its own")
    assert own["left"] == [34, 64]


def test_outlines_by_label():
    assert [outline_of(x) for x in ("Function", "File", "External", "Field", "Class", "Odd")] == [
        "pill",
        "cylinder",
        "hexagon",
        "slanted",
        "box",
        "box",
    ]


def test_focus_change_steps_and_the_default_timeline():
    assert [k for k, *_ in STEPS][0] == "selected" and [k for k, *_ in STEPS][-1] == "done"
    assert set(HOLDABLE) <= {k for k, *_ in STEPS}
    phases = {p.step: p for p in timeline()}  # the owner's default: move + look, glide along
    assert phases["travel"].start == 0 and phases["glide"].start == 0
    assert phases["look"].end == phases["travel"].end == 800
    assert arrival(timeline()) == 800 and busy_ms(timeline()) == 900
    after = {p.step: p for p in timeline(WAYS[1], "glides after arrival")}
    assert after["look"].start == 800 and after["glide"].start == after["fade-in"].end
    assert busy_ms(timeline(WAYS[1], "glides after arrival")) == 800 + 400 + 250 + 900
    assert busy_ms(timeline(slow=10)) == 9000
    assert motion("glide").startswith("glide along")
    assert motion("look", WAYS[1]) == "cross-fade on arrival"
    assert motion("travel", WAYS[2]) == "none (pop)"


def test_preferences_default_to_the_owners_rulings():
    p = Preferences.read(lambda mwidget, key: None)
    assert p.way == "move and change look" and p.glide == "glides along"  # a
    assert p.revelations  # D68: revelations active by default
    assert p.pointing.startswith("callout")  # b
    assert p.rich == "cursor"  # c
    assert p.overview and p.tuning  # d: on, each can be turned off
    assert p.tuned("move") == 600 and p.tuned("glide") == 600  # D68: one pace
    assert p.tuned("morph") == 300 and p.tuned("card") == 1.0


def test_preferences_read_a_persons_values():
    kept = {
        (TUNING, "pointing"): 1,
        (OPTIONS, "overview"): False,
        (OPTIONS, "per_side"): 2,
        (TUNING, "pace"): 1000,
        (TUNING, "share:glide"): 1.5,
        (TUNING, "rich"): 99,
        (TUNING, "nodes"): 1,
    }
    p = Preferences.read(lambda m, k: kept.get((m, k)))
    assert p.pointing == "lens over it" and not p.overview and p.per_side == 8
    assert p.tuned("glide") == 1500 and p.rich == "cursor"  # out of range: the default
    assert p.way == WAYS[2]  # nodes jump: the way that pops


def test_the_cards_specs():
    s = specs()
    assert {x.place for x in s.values()} == {"bottom-left", "bottom-right", "top-left"}
    options = s[OPTIONS]
    assert [i.key for i in options.items][: len(CHOICES)] == [k for k, *_ in CHOICES]
    assert all(i.default is True for i in options.items if i.kind == "toggle")
    tuning = s[TUNING]
    assert tuning.item("pace").default == 600 and tuning.item("pace").look == "pace"
    assert tuning.item("steps").level == 3  # D67's Focus change card, folded into fine tuning
    assert {i.key for i in tuning.items if i.section == "Node Transition Behaviors"} >= {
        "revelations",
        "nodes",
        "look",
        "glide",
    }


def test_the_rich_channel_takes_true_or_false():
    from graphkit_core.perspective import PerspectiveError

    with pytest.raises(PerspectiveError, match="true or false"):
        loads('name = "x"\n[[rules]]\nmatch = { type = "Class" }\nrich = "yes"\n')
