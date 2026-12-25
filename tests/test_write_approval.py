"""Every write tool needs approval, unless it is listed here (Approved writes, the owner,
2026-12-22).

A tool whose effect is ``write`` or ``run`` changes files or stores, or runs code: a model may
call it only after the person said yes (the app's dialog, or Claude Code's prompt for
``host-agent``). The scan reads every ``ToolSpec(...)`` in graphkit-core's source, so a new write
tool without approval fails here before it is wired anywhere.
"""

from __future__ import annotations

import ast
from pathlib import Path

import graphkit_core

# Write tools that need no approval, and why.
UNAPPROVED = {
    "claim_work_item": "the who-is-driving marker itself: an advisory lease file",
    "release_work_item": "the who-is-driving marker itself: an advisory lease file",
}
SRC = Path(graphkit_core.__file__).parent


def literal(node: ast.AST | None):
    return node.value if isinstance(node, ast.Constant) else ...


def tool_specs():
    """(file:line, name, effect, needs_approval) of every ToolSpec call in the package."""
    for path in sorted(SRC.rglob("*.py")):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call):
                continue
            f = call.func
            if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) != "ToolSpec":
                continue
            kw = {k.arg: k.value for k in call.keywords}
            name = literal(call.args[0]) if call.args else literal(kw.get("name"))
            approval = (
                literal(call.args[4])
                if len(call.args) > 4
                else literal(kw.get("needs_approval", ast.Constant(False)))
            )
            effect = literal(kw.get("effect", ast.Constant("")))
            yield f"{path.relative_to(SRC)}:{call.lineno}", name, effect, approval


def test_the_scan_finds_the_tools():
    names = {name for _, name, _, _ in tool_specs()}
    assert {"create_work_item", "publish_view", "exhibit_comment", "claim_work_item"} <= names
    assert len(names) > 50


def test_every_write_tool_needs_approval_unless_listed():
    bad, unread = [], []
    for where, name, effect, approval in tool_specs():
        if ... in (effect, approval):  # not a literal: the scan cannot tell
            unread.append(f"{where} {name}")
            continue
        writes = effect in ("write", "run") or (not effect and approval)
        if writes and not approval and name not in UNAPPROVED:
            bad.append(f"{where} {name} (effect {effect!r})")
    assert not unread, f"effect and needs_approval must be literals: {unread}"
    assert not bad, f"write tools without needs_approval: {bad}"


def test_the_listed_ones_are_still_write_tools_without_approval():
    found = {name: (effect, approval) for _, name, effect, approval in tool_specs()}
    for name in UNAPPROVED:
        assert found[name] == ("write", False), name  # else take it off the list


def test_every_tool_that_asks_says_what_it_does():
    """A question is put in words (``ToolSpec.words``), never as a name and its arguments."""
    without = []
    for path in sorted(SRC.rglob("*.py")):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call) or getattr(call.func, "id", "") != "ToolSpec":
                continue
            kw = {k.arg: k.value for k in call.keywords}
            if literal(kw.get("needs_approval", ast.Constant(False))) and "words" not in kw:
                without.append(f"{path.relative_to(SRC)}:{call.lineno} {literal(call.args[0])}")
    assert not without, f"tools that need approval without words: {without}"
