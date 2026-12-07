"""Who is driving a work item: an advisory lease, renewed, refused to others, out of git."""

import datetime as dt

import pytest
import yaml

from graphkit_core.tools import DirectTools
from graphkit_core.work_items import WorkItemStore
from graphkit_core.work_items.driving import FILE, GITIGNORE_LINE, Driving, DrivingError
from graphkit_core.work_items.tools import work_item_tools


@pytest.fixture
def item(tmp_path):
    store = WorkItemStore(tmp_path / ".work-items")
    return store, store.create("CSG import", author="Ada").item_id


def test_claim_renew_refuse_take_over_release(item):
    store, iid = item
    d = Driving(store.root)
    assert d.current(iid) is None
    a = d.claim(iid, "agent A", "reproduce  #31390\n")
    assert a.intent == "reproduce #31390" and d.current(iid) == a
    again = d.claim(iid, "agent A", "write tests", minutes=30)
    assert again.since == a.since and again.intent == "write tests"  # renewed, same start
    with pytest.raises(DrivingError, match="agent A is driving"):
        d.claim(iid, "agent B", "something else")
    with pytest.raises(DrivingError, match="not agent B"):
        d.release(iid, "agent B")
    assert d.claim(iid, "agent B", "take it", take_over=True).who == "agent B"
    assert d.release(iid, "agent B") and d.current(iid) is None
    assert not d.release(iid, "agent B")
    assert GITIGNORE_LINE in (store.root / ".gitignore").read_text().splitlines()
    assert [i.id for i in store.items()] == [iid]  # the marker is not a version file


def test_an_expired_or_broken_claim_is_nobodys(item):
    store, iid = item
    d = Driving(store.root)
    past = (dt.datetime.now().astimezone() - dt.timedelta(minutes=1)).isoformat()
    (store.root / iid / FILE).write_text(
        yaml.safe_dump({"who": "A", "intent": "x", "since": past, "until": past})
    )
    assert d.current(iid) is None
    assert d.claim(iid, "B", "mine now").who == "B"  # no take_over needed
    (store.root / iid / FILE).write_text("not: [yaml")
    assert d.current(iid) is None
    with pytest.raises(DrivingError, match="no work item"):
        d.claim("nope", "B", "x")
    with pytest.raises(DrivingError, match="minutes"):
        d.claim(iid, "B", "x", minutes=0)


def test_tools_show_and_claim_with_the_backend_and_session(item):
    store, iid = item
    tools = DirectTools(work_item_tools(lambda: store, lambda: "Ada", lambda: "claude-code"))
    out = tools.call("claim_work_item", {"id": iid, "intent": "tests", "session": "wt"})
    assert not out.is_error, out.content
    listed = tools.call("list_work_items", {}).content
    assert '"who": "claude-code - wt"' in listed and '"intent": "tests"' in listed
    assert '"who": "claude-code - wt"' in tools.call("read_work_item", {"id": iid}).content
    other = DirectTools(work_item_tools(lambda: store, lambda: "Bo", lambda: ""))
    refused = other.call("claim_work_item", {"id": iid, "intent": "mine"})
    assert refused.is_error and "claude-code - wt is driving" in refused.content
    assert (
        '"released": true' in tools.call("release_work_item", {"id": iid, "session": "wt"}).content
    )
    specs = {s.name: s for s in tools.specs}
    assert specs["claim_work_item"].side_effect == "write"
    assert not specs["claim_work_item"].needs_approval  # a marker, not a change to the work
