"""The findings probe over a source's Findings and Measures tables (no database)."""

from __future__ import annotations

from graphkit_core.findings_tools import findings_report, findings_text, findings_tools
from graphkit_core.model import Node
from graphkit_core.node_text import NoText, TableSpec, TableText, Texts

FINDINGS = TableSpec(frozenset({"Function"}), "Findings", ("Line", "Rule"), "$key", "Some lag.")
MEASURES = TableSpec(frozenset({"Function", "File"}), "Measures", ("Measure", "Value"), "$key")
FN = Node("Function:f1", "Function", "Feature::execute")


def rows(spec, key):
    if spec.title == "Measures":
        return [{"Measure": "Lines", "Value": 40}, {"Measure": "Complexity (cc)", "Value": 9}]
    if key == "f1":
        return [
            {"section": "new", "Line": 12, "Tool": "clang-tidy", "Rule": "a", "Level": "warning",
             "Seen": "2026-12-21", "Message": "m1"},
            *[{"section": "unchanged", "Line": 20 + i, "Tool": "clang-tidy", "Rule": "b",
               "Level": "warning", "Seen": "2026-12-20", "Message": f"m{i}"} for i in range(4)],
        ]  # fmt: skip
    return []


TEXT = Texts([TableText([FINDINGS, MEASURES], rows)])


def test_a_report_counts_lists_new_first_and_says_what_it_cannot_see():
    r = findings_report(TEXT, FN, shown=2)
    assert r["measures"] == {"Lines": 40, "Complexity (cc)": 9}
    assert r["findings_total"] == 5 and r["not_shown"] == 3
    assert r["by_state"] == {"new": 1, "unchanged": 4} and r["by_tool"] == {"clang-tidy": 5}
    assert r["top_rules"] == {"b": 4, "a": 1}
    assert [f["state"] for f in r["findings"]] == ["new", "unchanged"]
    assert r["not_seen"] == ["Some lag."]
    text = findings_text(r)
    assert "5 findings (1 new, 4 unchanged)" in text and "... 3 more" in text
    assert "Not seen: Some lag." in text


def test_a_file_with_measures_only_and_a_node_with_neither():
    f = findings_report(TEXT, Node("File:a.cpp", "File", "a.cpp"))
    assert f["findings_total"] == 0 and f["measures"]["Lines"] == 40
    none = findings_report(TEXT, Node("Class:c", "Class", "C"))
    assert "no findings or measures for a Class" in none["none"]
    assert findings_text(none).startswith("Class:c: ")


def test_the_tool_finds_the_node_and_says_why_not():
    shown = {FN.id: FN}
    (tool,) = findings_tools(lambda: TEXT, shown.get)
    assert tool.name == "findings_for" and tool.group == "node-text"
    assert tool.side_effect == "read" and not tool.needs_approval
    assert tool.handler(FN.id, show=1)["findings"][0]["rule"] == "a"
    assert tool.handler("Function:gone")["none"] == "not shown in the view"
    (bare,) = findings_tools(lambda: None, shown.get)
    assert bare.handler(FN.id)["none"] == "the open source has no tables of node text"
    (plain,) = findings_tools(lambda: NoText(), shown.get)
    assert plain.handler(FN.id)["none"] == "the open source has no tables of node text"

    def broken(spec, key):
        raise RuntimeError("database gone")

    (down,) = findings_tools(lambda: Texts([TableText([FINDINGS], broken)]), shown.get)
    assert "not read: Findings: RuntimeError: database gone" in down.handler(FN.id)["none"]
