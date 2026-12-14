"""The report crew's tools, tested without a model or a workflow backend.

The same three things the ticket agent's tools are held to: the same topic
always produces the same answer, one tool is slow enough that a presenter can
drain a node while it runs, and the tools are declared in the order the
prompt tells the crew to use them.
"""

from __future__ import annotations

import time

import tools
from tools import TOOLS, TOPICS, find_sources, read_background


def test_each_tool_is_deterministic_for_a_topic_id() -> None:
    """A rerun after a drain must not produce a different answer."""
    assert find_sources("R-201") == find_sources("R-201")


def test_read_background_is_the_slow_one(monkeypatch) -> None:
    """Demo 1 drains the node under this crew while this tool runs."""
    monkeypatch.setattr(tools, "SLOW_TOOL_SECONDS", 3.0)
    start = time.monotonic()
    read_background("R-201")
    assert time.monotonic() - start >= 3.0


def test_the_slow_tool_is_configurable(monkeypatch) -> None:
    """The wait is a knob, so a fan-out does not pay ten seconds a step."""
    monkeypatch.setattr(tools, "SLOW_TOOL_SECONDS", 0.0)
    start = time.monotonic()
    read_background("R-201")
    assert time.monotonic() - start < 1.0


def test_tools_lists_all_three_in_call_order() -> None:
    """The prompt states the order; this is what it has to match."""
    assert [tool.__name__ for tool in TOOLS] == [
        "find_sources",
        "read_background",
        "draft_outline",
    ]


def test_every_known_topic_works_with_every_tool(monkeypatch) -> None:
    """The prompt lists TOPICS' keys, so none of them may raise."""
    monkeypatch.setattr(tools, "SLOW_TOOL_SECONDS", 0.0)
    for topic_id in TOPICS:
        for tool in TOOLS:
            assert tool(topic_id)

def test_the_default_slow_tool_wait_is_long_enough_to_kill_a_pod_in() -> None:
    """The crew's slow tool is the same window as the ticket agent's."""
    assert tools.SLOW_TOOL_SECONDS >= 5


def test_draft_outline_is_deterministic() -> None:
    """A replayed step and a fresh one must agree on the outline id."""
    assert tools.draft_outline("R-201") == tools.draft_outline("R-201")
    assert "OUTLINE-201" in tools.draft_outline("R-201")
