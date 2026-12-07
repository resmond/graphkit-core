"""Tool profiles: what Claude, the local chat and echo are offered."""

from graphkit_core import tool_profiles as tp
from graphkit_core.tools import ToolSpec


def test_engines():
    assert tp.engine_of("claude") == tp.CLAUDE
    assert tp.engine_of("llm:flash") == tp.LOCAL
    assert tp.engine_of("echo") == tp.ECHO


def spec(name, group="graph", **kw):
    return ToolSpec(name, name, lambda: None, group=group, **kw)


def test_explore_mode_offers_only_tools_that_read_or_change_the_view():
    specs = [
        spec("node"),
        spec("show", effect="view"),
        spec("save_part", group="parts", needs_approval=True),
        spec("publish_view", group="viewer", effect="write"),
        spec("run_job", effect="run"),
        spec("fill_job_step", group="job-draft", effect="view"),
    ]
    every = ["node", "show", "save_part", "publish_view", "run_job"]
    assert tp.profile(specs, tp.CLAUDE) == every  # author: all but the builder's tools
    assert tp.profile(specs, tp.CLAUDE, explore=True) == ["node", "show"]
    assert tp.profile(specs, tp.CLAUDE, True, explore=True) == ["node", "show", "fill_job_step"]
    assert tp.profile(specs, tp.LOCAL) == ["node", "show"]  # local chat: explore, always
    assert tp.profile(specs, tp.ECHO, explore=True) == ["node", "show"]
