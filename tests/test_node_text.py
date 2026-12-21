"""Node text (the read-only text viewer): source text at a revision, as numbered Markdown."""

import json
import subprocess

import pytest

from graphkit_core import node_text
from graphkit_core.graph_tools import graph_tools
from graphkit_core.model import Graph, Node
from graphkit_core.node_text import (
    NONE,
    NoText,
    SourceFields,
    SourceText,
    TableSpec,
    TableText,
    Texts,
    TextState,
    TextUnavailable,
    cell,
    code_markdown,
    commit_of,
    fence,
    table_markdown,
)
from graphkit_core.source_config import ConfigError, load_config
from graphkit_core.sources import MappingError
from graphkit_core.sources.mapping_file import FORMAT, mapping_from_dict
from graphkit_core.sources.presets import CODEGRAPH
from graphkit_core.tools import DirectTools

FIRST = "int a()\n{\n    return 1;\n}\n\nint b()\n{\n    return 2;\n}\n"


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A checkout with one commit; the working copy then moves on."""
    root = tmp_path / "checkout"
    (root / "src").mkdir(parents=True)
    git(root, "init", "-q")
    (root / "src" / "f.cpp").write_text(FIRST)
    git(root, "add", ".")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-qm", "one")
    sha = git(root, "rev-parse", "--short=10", "HEAD")
    (root / "src" / "f.cpp").write_text("// changed since\n" + FIRST)
    (root / "src" / "new.cpp").write_text("int c();\n")
    return root, sha


def fn(name, line, end, file="src/f.cpp", project="p", type="Function"):
    props = {"file": file, "line": line, "end": end, "project": project}
    return Node(f"{type}:{name}", type, name, props)


def test_text_is_read_at_the_graphs_revision(repo):
    root, sha = repo
    text = SourceText({"p": root}, lambda project: f"weekly-1-2-g{sha}")
    b = fn("b", 6, 9)
    assert text.state(b).available
    t = text.text(b)
    assert t.lines == 4 and t.where == f"src/f.cpp:6-9 @ {sha}"
    assert t.markdown == (
        f"**b**  \n`src/f.cpp:6-9 @ {sha}`\n\n"
        "```cpp\n6  int b()\n7  {\n8      return 2;\n9  }\n```\n"
    )  # the working copy has a line more at the top: not what is shown


def test_without_a_revision_the_working_copy_is_read_and_says_so(repo):
    root, _ = repo
    t = SourceText({"*": root}).text(fn("b", 7, 10, project=""))
    assert "int b()" in t.markdown and "working copy" in t.where


def test_states_say_why_text_is_missing(repo):
    root, sha = repo
    text = SourceText({"p": root}, lambda project: sha, SourceFields(frozenset({"Function"})))
    assert text.state(Node("x", "Function", "x")) is NONE  # no file, no line: no option at all
    assert text.state(fn("k", 1, 2, type="Class")) is NONE  # not a type with text
    missing = text.state(fn("c", 1, 1, file="src/new.cpp"))  # added after the revision
    assert not missing.available and missing.offered and sha in missing.reason
    other = text.state(fn("a", 1, 4, project="q"))
    assert other.reason == "no checkout set for project q"
    with pytest.raises(TextUnavailable):
        text.text(fn("c", 1, 1, file="src/new.cpp"))


def test_the_revision_is_asked_once_per_project_and_failures_mean_working_copy(repo):
    root, _ = repo
    asked = []

    def revision(project):
        asked.append(project)
        raise RuntimeError("database gone")

    text = SourceText({"p": root}, revision)
    assert "working copy" in text.text(fn("a", 2, 5)).where
    text.text(fn("b", 7, 10))
    assert asked == ["p"]


def test_whole_file_text_for_files_and_modules(repo, monkeypatch):
    root, sha = repo
    fields = SourceFields(frozenset({"Function"}), whole=(("File", "path"),))
    text = SourceText({"p": root}, lambda project: sha, fields)
    f = Node("File:f", "File", "f.cpp", {"path": "src/f.cpp", "project": "p"})
    assert text.state(f).available
    t = text.text(f)
    assert t.lines == 9 and t.where == f"src/f.cpp @ {sha}"  # the file at the revision, no span
    assert "1  int a()" in t.markdown and "9  }" in t.markdown and "changed" not in t.markdown
    monkeypatch.setattr(node_text, "WHOLE_LINES", 4)  # a long file: its first lines, said so
    t = text.text(f)
    assert t.lines == 4 and t.where == f"src/f.cpp @ {sha}, first 4 of 9 lines"
    assert text.state(Node("File:x", "File", "x", {"project": "p"})) is NONE  # no path
    assert text.state(Node("File:x", "File", "x", {"path": "src/new.cpp", "project": "p"})).offered


def test_markdown_helpers():
    assert commit_of("weekly-2026.12.02-17-gcbe00e709f") == "cbe00e709f"
    assert commit_of("v0.6.44") == "v0.6.44" and commit_of("feature-gone") == "feature-gone"
    assert fence("a ``` b") == "````"
    md = code_markdown("f", ["x"] * 12, 95, "python")
    assert "\n 95  x\n" in md and "\n106  x\n" in md  # numbers right-aligned to the widest


def test_several_providers_and_none():
    class Fixed:
        def __init__(self, state):
            self.s = state

        def state(self, node):
            return self.s

        def text(self, node):
            return self.s.reason

    n = Node("n", "T", "n")
    assert NoText().state(n) is NONE
    texts = Texts([Fixed(TextState(False, "no checkout")), Fixed(TextState(True, "second"))])
    assert texts.state(n).available and texts.text(n) == "second"
    assert Texts([Fixed(TextState(False, "a")), NoText()]).state(n).reason == "a"


def test_mapping_text_section():
    base = {"format": FORMAT, "name": "t", "labels": [{"label": "Fn", "key": "id"}]}
    m = mapping_from_dict({**base, "text": {"types": ["Fn"], "line": "start"}})
    assert m.text.fields.types == {"Fn"} and m.text.fields.line == "start"
    with pytest.raises(MappingError, match="not node types"):
        mapping_from_dict({**base, "text": {"types": ["Nope"]}})
    with pytest.raises(MappingError, match="column rev"):
        mapping_from_dict({**base, "text": {"revision": "MATCH (r) RETURN r"}})
    with pytest.raises(MappingError, match="unknown keys"):
        mapping_from_dict({**base, "text": {"lines": "x"}})
    m = mapping_from_dict({**base, "text": {"types": ["Fn"], "whole": {"Fn": "path"}}})
    assert m.text.fields.whole == (("Fn", "path"),)
    with pytest.raises(MappingError, match="not node types"):
        mapping_from_dict({**base, "text": {"whole": {"Nope": "path"}}})
    with pytest.raises(MappingError, match="file property"):
        mapping_from_dict({**base, "text": {"whole": {"Fn": 3}}})
    assert {"Function", "PyFunc", "Enum", "Field"} <= CODEGRAPH.text.fields.types
    assert dict(CODEGRAPH.text.fields.whole) == {"File": "path", "PyModule": "file"}
    assert "$project" in CODEGRAPH.text.revision


def test_config_checkouts(tmp_path, repo):
    root, sha = repo
    cfg = tmp_path / "sources.toml"
    head = '[sources.cg]\nuri = "bolt://x:1"\npreset = "codegraph"\nauth_command = "true"\n'
    cfg.write_text(head + f'checkouts = {{ p = "{root}" }}\n')
    entry = load_config(cfg)["cg"]

    class Source:
        def revision(self, project):
            return sha

    text = entry.text(Source())
    assert text.state(fn("b", 6, 9)).available
    cfg.write_text(head)  # no checkout, and a source with no text tables: no text
    assert load_config(cfg)["cg"].text(Source()) is None
    cfg.write_text(head + 'checkout = "/a"\ncheckouts = { p = "/b" }\n')
    with pytest.raises(ConfigError, match="not both"):
        load_config(cfg)


class TextView:
    """The view methods the text tools use."""

    def __init__(self, provider, graph):
        self.text, self.graph, self.open = provider, graph, []

    def text_state(self, node_id):
        return self.text.state(self.graph.node(node_id))

    def node_text(self, node_id):
        return self.text.text(self.graph.node(node_id))

    def show_text(self, *ids, inside=None):
        self.inside = inside
        refused = {}
        for i in ids:
            s = self.text_state(i)
            if s.available:
                self.open.append(i)
            else:
                refused[i] = s.reason or "no text"
        return refused

    def hide_text(self, *ids):
        self.open = [i for i in self.open if ids and i not in ids]


def test_text_tools(repo):
    root, sha = repo
    g = Graph()
    for n in (fn("b", 6, 9), Node("plain", "T", "plain")):
        g.add_node(n)
    view = TextView(SourceText({"p": root}, lambda p: sha), g)
    t = DirectTools(graph_tools(view))
    got = json.loads(t.call("read_text", {"node_id": "Function:b"}).content)
    assert got["lines"] == 4 and "return 2;" in got["markdown"]
    assert t.call("read_text", {"node_id": "plain"}).is_error
    got = json.loads(t.call("show_text", {"node_ids": ["Function:b", "plain"]}).content)
    assert got == {"shown": ["Function:b"], "not_shown": {"plain": "no text"}}
    assert view.inside is None
    t.call("show_text", {"node_ids": ["Function:b"], "inside": True})
    assert view.inside is True
    t.call("hide_text", {})
    assert view.open == []


def test_tables_for_built_text():
    assert cell("a|b\\c") == "a\\|b\\\\c" and cell("x\n  y") == "x y"
    assert cell("z" * 200).endswith("...") and len(cell("z" * 200)) == 120
    md, lines = table_markdown(
        "Pad",
        ["Property", "Value"],
        [("Base", [("Label", "Pad")]), ("Empty", []), ("Pad", [("Length", "10 mm", "extra")])],
        "Body/Pad",
    )
    assert md.splitlines() == [
        "**Pad**  ",
        "`Body/Pad`",
        "",
        "*Base*",
        "",
        "| Property | Value |",
        "|---|---|",
        "| Label | Pad |",
        "",
        "*Pad*",
        "",
        "| Property | Value |",
        "|---|---|",
        "| Length | 10 mm |",  # cells past the columns are dropped
    ]
    assert lines == 14


def test_tables_from_a_source_query():
    spec = TableSpec(frozenset({"Type"}), "Properties", ("Property", "Type"), "MATCH ... $key")
    asked = []

    def rows(s, key):
        asked.append(key)
        if key == "Broken":
            raise RuntimeError("database gone")
        if key == "Bare":
            return []
        return [
            {"section": "Pad", "Property": "Length", "Type": "App::PropertyLength"},
            {"section": "Pad", "Property": "Note", "Type": None},
            {"section": "Feature", "Property": "Label", "Type": "App::PropertyString"},
        ]

    text = TableText([spec], rows)
    pad = Node("Type:PartDesign::Pad", "Type", "PartDesign::Pad")
    assert text.state(pad).available and asked == []  # state asks nothing of the source
    assert text.state(Node("x", "Other", "x")) is NONE
    lines = text.text(pad).markdown.splitlines()
    assert asked == ["PartDesign::Pad"]  # the key: the id after its type
    assert lines[:2] == ["**PartDesign::Pad**  ", "`Type`"]
    assert lines.index("*Pad*") < lines.index("*Feature*")
    assert "| Note |  |" in lines
    bare = text.text(Node("Type:Bare", "Type", "Bare")).markdown
    assert bare.endswith("None.")
    with pytest.raises(TextUnavailable, match="database gone"):
        text.text(Node("Type:Broken", "Type", "Broken"))


def test_mapping_text_tables():
    base = {"format": FORMAT, "name": "t", "labels": [{"label": "Fn", "key": "id"}]}
    table = {"types": ["Fn"], "columns": ["A"], "cypher": "MATCH (n {id: $key}) RETURN 1 AS A"}
    m = mapping_from_dict({**base, "text": {"tables": [table]}})
    assert m.text.tables[0].columns == ("A",) and m.text.tables[0].types == {"Fn"}
    with pytest.raises(MappingError, match="must use \\$key"):
        mapping_from_dict({**base, "text": {"tables": [{**table, "cypher": "RETURN 1"}]}})
    with pytest.raises(MappingError, match="not node types"):
        mapping_from_dict({**base, "text": {"tables": [{**table, "types": ["X"]}]}})
    assert "DocumentObjectType" in CODEGRAPH.text.tables[0].types


def test_tables_follow_the_source_text_and_carry_their_note():
    class Source:
        def state(self, node):
            return TextState(True)

        def text(self, node):
            return node_text.NodeText(node.id, node.label, "```\n1 code\n```", 3, "a.cpp:1-1")

    spec = TableSpec(frozenset({"Fn"}), "Findings", ("Rule",), "$key", note="Only some files.")

    def rows(s, key):
        if key == "broken":
            raise RuntimeError("database gone")
        return [{"section": "new", "Rule": "r1"}]

    texts = Texts([Source(), TableText([spec], rows)])
    fn = Node("Fn:f", "Fn", "f")
    out = texts.text(fn)
    assert out.markdown.startswith("```\n1 code\n```\n\n**Findings**")
    assert out.markdown.endswith("*Only some files.*") and out.where == "a.cpp:1-1"
    assert out.lines == len(out.markdown.splitlines())
    assert [r["Rule"] for _, rs in texts.tables(fn) for r in rs] == ["r1"]
    broken = texts.text(Node("Fn:broken", "Fn", "broken")).markdown
    assert broken.startswith("```") and "Not read: Findings: RuntimeError: database gone" in broken
    other = Node("X:x", "X", "x")
    assert texts.text(other).markdown.startswith("```") and texts.tables(other) == []


def test_a_mapping_table_may_have_a_note():
    base = {"format": FORMAT, "name": "t", "labels": [{"label": "Fn", "key": "id"}]}
    table = {"types": ["Fn"], "columns": ["A"], "cypher": "RETURN $key AS A", "note": " Some. "}
    assert mapping_from_dict({**base, "text": {"tables": [table]}}).text.tables[0].note == "Some."


def test_codegraph_has_findings_and_measures_for_functions_and_files():
    titles = {t.title: t for t in CODEGRAPH.text.tables}
    for title in ("Findings", "Measures"):
        assert titles[title].types == {"Function", "PyFunc", "File"} and titles[title].note
