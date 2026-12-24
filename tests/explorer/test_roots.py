import json

import pytest

from graphkit_core.explorer.roots import SWATCHES, Roots, RootsFile
from graphkit_core.mwidget.design import FAMILY_SWATCH
from graphkit_core.perspective.palette import palette


def of(*paths):
    roots = Roots()
    for p in paths:
        roots = roots.add(p)
    return roots


def test_order_is_the_owners_and_the_active_one_stays_where_it_is():
    roots = of("/x/a", "/x/b", "/x/c").activate("/x/c")
    assert roots.paths == ("/x/a", "/x/b", "/x/c")
    assert roots.move("/x/c", -1).paths == ("/x/a", "/x/c", "/x/b")
    assert roots.move("/x/a", -1) is roots and roots.move("/x/c", 1) is roots
    assert roots.remove("/x/c").active == "/x/a"
    assert roots.remove("/x/a").remove("/x/b").remove("/x/c").active == ""


def test_a_path_is_listed_once_also_through_a_link(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    roots = of(str(tmp_path / "real"))
    assert roots.add(str(tmp_path / "link")) is roots


def test_two_of_one_name_say_the_folder_above():
    roots = of("/h/src/drafts", "/h/projects/drafts", "/h/src/app")
    assert list(roots.names().values()) == ["drafts (src)", "drafts (projects)", "app"]
    assert roots.named("drafts (src)").path == "/h/src/drafts"
    assert roots.named("drafts") is None
    deep = of("/a/src/x", "/b/src/x")
    assert list(deep.names().values()) == ["x (a/src)", "x (b/src)"]


def test_colours_are_none_of_the_panels_and_the_least_used_comes_next():
    assert not set(SWATCHES) & set(FAMILY_SWATCH.values())
    assert all(palette().swatch(s) for s in SWATCHES)
    roots = of(*(f"/x/{n}" for n in range(9)))
    assert [r.colour for r in roots.items] == [*SWATCHES, "cyan"]
    roots = roots.remove("/x/2").add("/x/new")
    assert roots.get("/x/new").colour == "lime"
    assert roots.colour("/x/0", "gold").get("/x/0").colour == "gold"
    with pytest.raises(ValueError):
        roots.colour("/x/0", "azure")


def test_the_list_survives_a_restart(tmp_path):
    roots = of("/x/a", "/x/b\udcff").colour("/x/a", "olive").move("/x/a", 1).activate("/x/a")
    assert RootsFile(tmp_path / "data").save(roots)
    assert RootsFile(tmp_path / "data").load() == roots


@pytest.mark.parametrize("bad", ["{", "[]", '{"roots": [{"path": 3}]}', '{"roots": 4}', "\x00"])
def test_a_damaged_file_is_put_aside(tmp_path, bad):
    (tmp_path / "explorer.json").write_text(bad)
    f = RootsFile(tmp_path)
    assert f.load() == Roots()
    assert "explorer.json.bad" in f.problem
    assert (tmp_path / "explorer.json.bad").read_text() == bad
    assert f.save(of("/x/a")) and len(json.loads((tmp_path / "explorer.json").read_text())) == 3


def test_no_file_is_no_problem(tmp_path):
    f = RootsFile(tmp_path)
    assert f.load() == Roots() and not f.problem
