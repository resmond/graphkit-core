"""MPanels' desk (D69): the whiteboard draft's acceptance checks, rewritten for production, and
what production adds (areas, shown or hidden, the store, the tools)."""

import pytest

from graphkit_core.mwidget import design as D
from graphkit_core.mwidget.desk import Desk, LayoutError, Rect, state
from graphkit_core.mwidget.tools import layout_tools


def desk() -> Desk:
    d = Desk()
    d.register("graph", "Graph", area="centre", family="graph")
    d.register("work", "Work items", area="left", family="work")
    d.register("lenses", "Lenses", area="right", shown=False, float_at=("top-left", 0.4, 0.9))
    d.register(
        "editor",
        "Editor",
        [[("entry", "Entry", 3), ("params", "Parameters"), ("tags", "Tags")]],
        area="bottom",
        context="entry",
    )
    d.register("console", "Console", area="bottom", float_at=("bottom-right", 0.4, 0.4))
    return d


def test_areas_share_the_desk_and_hidden_ones_give_their_room():
    d = desk()
    r = d.docked()
    assert set(r) == {"graph", "work", "editor", "console"}
    assert r["work"].x == 0 and r["graph"].x == pytest.approx(0.2)
    assert r["graph"].w == pytest.approx(0.8)  # no right panel shown: the centre takes it
    assert r["editor"].w == pytest.approx(0.5) and r["console"].x == pytest.approx(0.5)
    d.apply({"op": "show", "surface": "lenses"})
    assert d.rect("graph").w == pytest.approx(1 - 0.2 - 0.26)
    d.apply({"op": "hide", "surface": "work"})
    assert d.rect("graph").x == 0
    d.apply({"op": "area", "area": "bottom", "size": 0.4})
    assert d.rect("graph").h == pytest.approx(0.6)


def test_shrink_keeps_the_anchor_and_the_proportions():
    d = desk()
    d.apply({"op": "float", "surface": "console"})
    full = d.rect("console")
    d.apply({"op": "shrink", "surface": "console"})
    r = d.rect("console")
    assert r.w == pytest.approx(full.w * 0.8) and r.h == pytest.approx(full.h * 0.75)
    d.apply({"op": "grow", "surface": "console"})
    assert d.rect("console") == full


def test_first_float_stands_at_its_anchor_in_the_centre():
    d = desk()
    d.apply({"op": "float", "surface": "console"})
    c, r = d.centre(), d.rect("console")
    assert r.x + r.w == pytest.approx(c.x + c.w - 0.01, abs=1e-3)
    assert r.y + r.h == pytest.approx(c.y + c.h - 0.01, abs=1e-3)


def test_sections_fold_tear_put_beside_and_go_home():
    d = desk()
    d.apply({"op": "fold", "section": "tags"})
    assert d.sections["tags"].fold == "folded"
    d.apply({"op": "tear", "section": "params"})
    torn = d.surface("params~")
    assert torn.made and torn.columns == [["params"]] and d.away("params")
    d.apply({"op": "put", "section": "tags", "surface": "params~", "beside": True, "column": 1})
    assert torn.columns == [["params"], ["tags"]] and d.sections["tags"].fold == "open"
    lay = d.layouts()
    assert lay["editor"].away == {"params": "params~", "tags": "params~"}
    assert lay["params~"].order == ["editor/params", "editor/tags"]
    d.apply({"op": "home", "section": "params"})
    d.apply({"op": "home", "section": "tags"})
    assert d.surface("editor").columns == [["entry", "params", "tags"]]
    assert all(s.id != "params~" for s in d.surfaces)  # empty made surfaces go


def test_every_change_is_one_op_and_the_log_replays():
    d = desk()
    for op in (
        {"op": "float", "surface": "console"},
        {"op": "move", "surface": "console", "x": 0.1, "y": 0.1},
        {"op": "tear", "section": "params"},
        {"op": "font", "surface": "editor", "scale": 1.3},
        {"op": "zoom", "value": 0.5},
    ):
        d.apply(op)
    again = desk()
    again.replay(d.log)
    assert again.to_json() == d.to_json()
    with pytest.raises(LayoutError):
        d.apply({"op": "fly", "surface": "graph"})
    with pytest.raises(LayoutError):
        d.apply({"op": "dock", "surface": "params~"})  # torn out: no dock


def test_text_size_is_per_surface_and_inherited_by_a_torn_section():
    d = desk()
    d.apply(d.font_step("editor", 2))
    assert d.font("editor") == pytest.approx(1.21)
    d.apply({"op": "tear", "section": "tags"})
    assert d.font("tags~") == pytest.approx(1.21)
    d.apply({"op": "font", "surface": "editor", "scale": 99})
    assert d.font("editor") == 3.0


def test_attention_person_over_guide_over_rule():
    d = desk()
    d.apply({"op": "float", "surface": "console"})
    d.apply({"op": "size", "surface": "console", "w": 0.5, "h": 0.7})
    d.apply({"op": "move", "surface": "console", "x": 0.2, "y": 0.0})
    assert d.covered("graph") > 0.3 and d.attention("graph") == "low"
    assert d.attention("graph", hovered="graph") == "medium"
    d.apply({"op": "guide_focus", "surfaces": ["graph"], "active": ["console"]})
    assert d.attention("graph") == "high" and d.attention("console") == "medium"
    assert d.attention("work") == "low"
    d.apply({"op": "attention", "surface": "work", "level": "high"})
    assert d.attention("work") == "high"
    d.apply({"op": "guide_clear"})
    assert d.guide is None and d.guide_active == []
    with pytest.raises(LayoutError):
        d.apply({"op": "attention", "surface": "work", "level": "shouting"})


def test_zoom_keeps_the_point_under_the_pointer_and_fit_shows_all():
    d = desk()
    before = d.to_desk(0.25, 0.75)
    d.apply({"op": "zoom", "value": 0.5, "at_x": 0.25, "at_y": 0.75})
    after = d.to_desk(0.25, 0.75)
    assert d.view["zoom"] == 0.5 and after == pytest.approx(before, abs=1e-3)
    d.apply({"op": "move", "surface": "console", "x": 1.5, "y": 0.2})
    d.apply({"op": "fit"})
    r = d.to_screen(d.rect("console"))
    assert r.x >= 0 and r.x + r.w <= 1.001 and d.view["zoom"] < 1
    d.apply({"op": "zoom", "value": 9})
    assert d.view["zoom"] == 2.0
    d.apply({"op": "standard"})
    assert d.at_home() and d.surface("console").placement == "docked"
    assert not d.surface("lenses").shown  # shown as at the start


def test_layout_is_kept_but_a_guide_step_is_not():
    d = desk()
    for op in (
        {"op": "density", "value": "compact"},
        {"op": "scheme", "value": "light"},
        {"op": "tone", "value": "one"},
        {"op": "subject", "item": "P26"},
        {"op": "tear", "section": "params"},
        {"op": "show", "surface": "lenses"},
        {"op": "zoom", "value": 0.7},
        {"op": "pref", "key": "console.wrap", "value": False},
        {"op": "guide_focus", "surfaces": ["graph"]},
    ):
        d.apply(op)
    again = desk()
    assert again.restore(d.to_json())
    assert again.look == {"density": "compact", "motion": "on"}
    assert again.theme == {"scheme": "light", "tone": "one"}
    assert again.subject == "P26" and again.guide is None and again.view["zoom"] == 0.7
    assert again.surface("params~").columns == [["params"]] and again.surface("lenses").shown
    assert again.prefs["console.wrap"] is False
    # the window's shape comes from registering, not from the file
    data = d.to_json()
    data["surfaces"][0]["title"] = "Renamed"
    third = desk()
    assert third.restore(data) and third.surface(data["surfaces"][0]["id"]).title != "Renamed"
    assert not desk().restore({"surfaces": []}) and not desk().restore(None)


def test_tones_name_a_scheme_per_attention_and_every_scheme_has_every_role():
    look = {"tone": "attention", "scheme": "dark"}
    assert [D.tone(look, a) for a in ("low", "medium", "high")] == ["dark", "medium", "light"]
    assert D.tone({"tone": "one", "scheme": "light"}, "low") == "light"
    assert D.opacity(look, "low") == D.TONE_LOW_OPACITY
    assert D.opacity({"tone": "one"}, "low") == 1.0  # one shade: nothing fades
    for s in D.SCHEMES:
        assert set(D.COLOURS[s]) == set(D.COLOURS["dark"])
        for fn in (D.chrome_qss, D.content_qss, D.app_qss):
            text = fn(s, "compact", 20)
            assert text.count("{") == text.count("}") and "#mpanel" in text or "QMenu" in text
    assert D.space(1, "compact") < D.space(1) and D.px(20, "title") == 23
    assert D.family("graph").startswith("#") and D.family("nothing") == ""


def test_tools_read_and_change_the_desk():
    d = desk()
    tools = {t.name: t for t in layout_tools(lambda: d, d.apply)}
    assert tools["layout_state"].side_effect == "read" and tools["layout_op"].side_effect == "view"
    got = tools["layout_op"].handler(ops=[{"op": "show", "surface": "lenses"}, {"op": "fit"}])
    assert got["done"] == 2 and any(s["id"] == "lenses" and s["shown"] for s in got["surfaces"])
    st = state(d)
    assert {"surfaces", "view", "look", "ops"} <= set(st) and "zoom" in st["ops"]
    assert Rect(0, 0, 1, 1).overlap(Rect(0.5, 0, 1, 1)) == pytest.approx(0.5)


def test_a_surface_whose_only_section_is_away_hides_until_it_comes_home():
    d = Desk()
    d.register("graph", "Graph")
    d.register("cypher", "Cypher", area="bottom")
    d.register("console", "Console", area="bottom")
    d.apply({"op": "put", "section": "console", "surface": "cypher", "column": 1, "beside": True})
    assert not d.surface("console").shown and "console" not in d.docked()
    assert d.surface("cypher").columns == [["cypher"], ["console"]]
    assert d.docked()["cypher"].w == 1.0  # the bottom row is the cypher panel's alone
    d.apply({"op": "home", "section": "console"})
    assert d.surface("console").shown and d.surface("console").columns == [["console"]]


def test_intent_is_said_in_closed_words_and_the_theme_stays_apart():
    """The boundary (2026-12-19): intent never names a colour, a scheme or a tone."""
    from graphkit_core.mwidget.desk import ATTENTION, EMPHASIS, LOOK, PLACEMENTS

    d = desk()
    d.apply({"op": "scheme", "value": "light"})
    for s in d.surfaces:
        i = d.intent(s.id)
        assert i["placement"] in PLACEMENTS and i["attention"] in ATTENTION
        assert i["density"] in LOOK["density"] and i["motion"] in LOOK["motion"]
        assert not {"scheme", "tone"} & set(i)
        assert not any(isinstance(v, str) and v.startswith("#") for v in i.values())
    assert "scheme" not in d.look and d.theme["scheme"] == "light"
    assert d.emphasis("A") == "plain"
    d.apply({"op": "subject", "item": "A"})
    assert [d.emphasis(x, {"B"}) for x in "ABC"] == ["subject", "related", "faded"]
    assert set(D.EMPHASIS_ROLE) == set(EMPHASIS)
    for s in D.SCHEMES:
        assert all(D.emphasis_colour(s, e).startswith("#") for e in EMPHASIS)


def test_a_layout_kept_before_the_split_keeps_its_scheme_and_tone():
    d = desk()
    data = d.to_json()
    data.pop("theme")
    data["look"] = {"density": "compact", "motion": "on", "scheme": "medium", "tone": "one"}
    again = desk()
    assert again.restore(data)
    assert again.look == {"density": "compact", "motion": "on"}
    assert again.theme == {"scheme": "medium", "tone": "one"}


def test_no_colour_is_spelt_on_the_intent_side():
    """Hex colours, rgb() and colour role names stay in design.py and the palette."""
    import re
    from pathlib import Path

    import graphkit_core.mwidget as mw

    here = Path(mw.__file__).parent
    for name in ("desk.py", "layout.py", "state.py", "spec.py", "tools.py", "unfolding.py"):
        text = (here / name).read_text()
        assert not re.search(r"#[0-9a-fA-F]{6}\b|rgba?\(", text), name


def test_a_panel_bar_is_plain_and_every_panel_has_the_same_shade():
    """Owner, 2026-12-24 (qt-graphkit D79): it replaces the tinted bar of 2026-12-19."""
    assert desk().theme["tone"] == "one"
    for s in D.SCHEMES:
        text = D.chrome_qss(s)
        bar = text[text.index("QWidget#mpanel-bar") :].split("}")[0]
        assert "background: transparent" in bar and "border: none" in bar


def test_a_layout_kept_with_tones_by_attention_gets_the_one_shade_once():
    d = desk()
    data = d.to_json()
    data.pop("style")  # kept before the change
    data["theme"] = {"scheme": "light", "tone": "attention"}
    again = desk()
    assert again.restore(data) and again.theme == {"scheme": "light", "tone": "one"}
    again.apply({"op": "tone", "value": "attention"})  # chosen by the person since: kept
    third = desk()
    assert third.restore(again.to_json()) and third.theme["tone"] == "attention"


# ---- docking where it is let go (D83) ----------------------------------------------------------
def sides():
    d = Desk()
    d.register("graph", "Graph")
    d.register("explorer", "Explorer", area="left")
    d.register("items", "Work items", area="left")
    d.register("chat", "Chat", area="bottom")
    d.register("lenses", "Lenses", area="right", shown=False)
    return d


def test_a_panel_docks_at_an_empty_edge_and_goes_back_where_it_was_docked_last():
    d = sides()
    d.apply({"op": "float", "surface": "chat"})
    op, place = d.landing("chat", 0.99, 0.4)
    assert (op["area"], op["before"]) == ("right", "") and place.x == pytest.approx(0.74)
    assert d.surface("chat").placement == "floating" and d.surface("chat").area == "bottom"  # asked
    d.apply(op)
    assert d.rect("chat") == place
    d.apply({"op": "float", "surface": "chat"})
    assert d.landing("chat", 0.5, 0.4) is None  # over the graph: it floats
    assert d.landing("chat", 1.2, 0.4)[0]["area"] == "right"  # past the edge is at the edge
    d.apply({"op": "zoom", "value": 0.5})
    assert d.landing("chat", 1.2, 0.4) is None  # zoomed out there is room to park there
    d.apply({"op": "view"})
    d.apply({"op": "dock", "surface": "chat"})
    assert d.surface("chat").area == "right"
    d.apply({"op": "standard"})
    assert d.surface("chat").area == "bottom"


def test_over_a_docked_panel_it_goes_before_or_after_it():
    d = sides()
    d.apply({"op": "float", "surface": "chat"})
    first, _ = d.landing("chat", 0.1, 0.1)
    assert (first["area"], first["before"]) == ("left", "explorer")
    middle, place = d.landing("chat", 0.1, 0.4)
    assert middle["before"] == "items" and place.h == pytest.approx(1 / 3)
    last, _ = d.landing("chat", 0.1, 0.9)
    assert last["before"] == ""
    d.apply(middle)
    assert d.beside("left") == ["explorer", "chat", "items"]


def test_the_line_between_two_neighbours_moves_and_leaves_the_others():
    d = sides()
    d.apply({"op": "dock", "surface": "chat", "area": "left"})
    h = d.docked()["chat"].h
    d.apply({"op": "split", "surface": "explorer", "after": "items", "share": 0.75})
    r = d.docked()
    assert r["explorer"].h == pytest.approx(0.5) and r["items"].h == pytest.approx(1 / 6)
    assert r["chat"].h == pytest.approx(h)
    d.apply({"op": "split", "surface": "explorer", "after": "items", "share": 0.0})
    assert d.docked()["explorer"].h == pytest.approx(2 / 3 * 0.15)  # never squeezed away
    with pytest.raises(LayoutError, match="one after the other"):
        d.apply({"op": "split", "surface": "explorer", "after": "chat", "share": 0.5})


def test_the_graph_keeps_the_centre():
    d = sides()
    assert d.landing("graph", 0.99, 0.4) is None
    for op in ({"surface": "graph", "area": "left"}, {"surface": "chat", "area": "centre"}):
        with pytest.raises(LayoutError):
            d.apply({"op": "dock", **op})
    with pytest.raises(LayoutError, match="not docked at the left"):
        d.apply({"op": "dock", "surface": "chat", "area": "left", "before": "lenses"})


def test_where_panels_were_docked_is_kept_and_an_older_layout_still_fits():
    d = sides()
    d.apply({"op": "dock", "surface": "chat", "area": "left", "before": "items"})
    d.apply({"op": "split", "surface": "explorer", "after": "chat", "share": 0.6})
    kept = d.to_json()
    again = sides()
    assert again.restore(kept) and again.docked() == d.docked()
    old = {k: v for k, v in kept.items() if k != "stand"}
    for s in old["surfaces"]:
        s.pop("weight"), s.pop("home_area")
    again = sides()
    assert again.restore(old) and again.surface("chat").area == "bottom"


def test_the_text_of_all_of_it_is_one_size_apart_from_the_zoom():
    d = desk()
    d.apply(d.text_step(2))
    assert d.text == 1.2 and d.view["zoom"] == 1
    d.apply({"op": "standard"})
    assert d.text == 1.2  # a look, as the density is: not where things stand
    again = desk()
    assert again.restore(d.to_json()) and again.text == 1.2
    d.apply({"op": "text", "scale": 9})
    assert d.text == 2.0
    d.apply({"op": "text"})
    assert d.text == 1.0
