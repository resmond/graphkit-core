"""The Explorer's Perspectives and Work items (projection.sections)."""

import pytest

from graphkit_core.perspective import PerspectiveStore, parse
from graphkit_core.projection.perspectives import PerspectivesPanel
from graphkit_core.projection.sections import PERSPECTIVES, WORK_ITEMS, Sections, plain
from graphkit_core.projection.session import SessionState
from graphkit_core.projection.tree import escape
from graphkit_core.projection.work_items import WorkItemsPanel
from graphkit_core.work_items import WorkItemStore
from graphkit_core.work_items.materials import Materials


class Made:
    def __init__(self, tmp_path):
        self.store = WorkItemStore(tmp_path / "FreeCAD" / ".work-items")
        self.looks = PerspectiveStore(self.store.root / "perspectives")
        self.now = None
        self.owner = "FreeCAD"
        self.sections = Sections(
            PerspectivesPanel(
                lambda: self.looks, lambda: None, lambda: False, lambda *a, **k: None
            ),
            WorkItemsPanel(
                lambda: self.store,
                lambda: Materials(self.store.root),
                SessionState(self.store.root, tmp_path / "state"),
            ),
            lambda: self.now,
            lambda: self.owner,
        )

    def lines(self, which):
        v = self.sections.views()[which]
        return [" ".join(t.text for t in r.left if t.text) for r in (v.head, *v.rows)]

    def row(self, which, name):
        return next(r for r in self.sections.views()[which].rows if r.left[0].text == name)


@pytest.fixture
def made(tmp_path):
    return Made(tmp_path)


def test_folded_each_is_one_line_with_a_fact_and_whose_it_is(made):
    assert made.lines(0) == ["Perspectives FreeCAD · Plain look"]
    assert made.lines(1) == ["Work items FreeCAD · none"]
    made.store.create("Pad crash", author="Ada")
    made.now = "Planes"
    assert made.lines(0) == ["Perspectives FreeCAD · Planes (not saved)"]
    assert made.lines(1) == ["Work items FreeCAD · 1"]
    made.owner = ""
    assert made.lines(1) == ["Work items 1"]


def test_perspectives_mark_the_one_in_use_and_a_click_shows_one(made):
    made.looks.save(parse({"name": "Planes", "tags": ["test bed"]}))
    (made.looks.root / "broken.toml").write_text("name = 3")
    assert made.sections.do("unfold", (PERSPECTIVES,))
    assert made.lines(0) == [
        "Perspectives FreeCAD",
        "Plain look",
        "broken cannot be read",
        "Planes test bed",
    ]
    assert made.row(0, "Plain look").icon == "branch:on"
    planes = made.row(0, "Planes")
    assert (planes.click.what, planes.click.args) == ("show-perspective", ("planes",))
    assert made.row(0, "broken").click is None and made.row(0, "broken").tip
    made.now = "Planes"
    assert made.row(0, "Planes").icon == "branch:on"
    assert made.row(0, "Plain look").icon == "branch"
    made.now = "By a model"
    assert made.lines(0)[2] == "By a model not saved"
    head = made.sections.views()[0].head
    assert [a.what for a in head.acts] == ["save-view"] and head.stay


def test_a_work_item_unfolds_and_a_click_opens_it(made):
    pad = made.store.create("Pad crash", author="Ada").item_id
    v = made.store.add_iteration(pad, "First look.\n", author="Ada")
    m = Materials(made.store.root).add(pad, "Crash log", "Segfault\n", "log", "log")
    made.sections.do("unfold", (WORK_ITEMS,))
    row = made.row(1, "Pad crash")
    assert (row.click.what, row.click.args) == ("open-item", (pad,))
    assert (row.fold.what, row.fold.args) == ("unfold", (f"item:{pad}",))
    assert [a.what for a in row.acts] == ["open-job"]
    for node in (f"item:{pad}", f"iterations:{pad}", f"materials:{pad}", f"category:{pad}:logs"):
        assert made.sections.do("unfold", (node,))
    said = [line.split(" ")[0] for line in made.lines(1)]
    assert said == ["Work", "Pad", "Charter", "Iterations", v.ref, "Materials", "Logs", "Crash"]
    assert made.row(1, "Charter").click.args == (pad, "")
    assert made.row(1, v.ref).click.args == (pad, v.ref)
    log = made.row(1, "Crash log")
    assert log.click.args == (pad, m.id) and log.right[0].text == "private"
    folder = made.row(1, "Logs")
    assert folder.click == folder.fold
    assert not made.sections.do("open-item", (pad,))  # the host's


def test_a_tooltip_is_shown_as_its_words():
    assert plain(escape("a_b *c* \\d [x](y)")) == "a_b *c* \\d [x](y)"
