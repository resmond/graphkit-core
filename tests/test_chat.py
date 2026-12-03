"""The tool registry's plain runner (no Qt, no network)."""

from graphkit_core.tools import DirectTools, ToolOutcome, ToolSpec


def add(a: int, b: int) -> int:
    return a + b


def boom() -> None:
    raise ValueError("no")


ADD = ToolSpec("add", "Add two numbers.", add, {"type": "object"})


BOOM = ToolSpec("boom", "Always fails.", boom)


def test_direct_tools_run_handlers_and_report_errors():
    tools = DirectTools([ADD, BOOM])
    assert [s.name for s in tools.specs] == ["add", "boom"]
    assert tools.call("add", {"a": 2, "b": 3}) == ToolOutcome("5")
    assert tools.call("boom", {}) == ToolOutcome("ValueError: no", is_error=True)
    assert tools.call("nope", {}).is_error
    assert tools.call("add", {"a": 1}).is_error  # missing argument: an error, not a crash


def test_results_are_text_for_the_model():
    listing = ToolSpec("ids", "", lambda: ["a", "b"])
    nothing = ToolSpec("none", "", lambda: None)
    tools = DirectTools([listing, nothing])
    assert tools.call("ids", {}).content == '["a", "b"]'
    assert tools.call("none", {}).content == "ok"
