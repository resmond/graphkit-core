"""Tool profiles: what Claude, the local chat and echo are offered."""

from graphkit_core import tool_profiles as tp


def test_engines():
    assert tp.engine_of("claude") == tp.CLAUDE
    assert tp.engine_of("llm:flash") == tp.LOCAL
    assert tp.engine_of("echo") == tp.ECHO
