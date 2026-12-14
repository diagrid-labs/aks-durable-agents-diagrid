"""The ticket agent's tools, tested without a model or a workflow backend.

These are the three things the demo depends on and the model cannot be trusted
to give us: the same ticket always produces the same answer, one tool is slow
enough that a presenter can delete a pod while it runs, and the tools are
declared in the order the system prompt tells the model to call them.
"""

from __future__ import annotations

import time

import tools
from tools import TICKETS, TOOLS, check_refund_policy, look_up_order


def test_each_tool_is_deterministic_for_a_ticket_id() -> None:
    """A rerun after a crash must not produce a different answer."""
    assert look_up_order("T-1041") == look_up_order("T-1041")


def test_check_refund_policy_is_the_slow_one(monkeypatch) -> None:
    """Demo 1 deletes a pod while this tool runs, so it has to last.

    Patched to three seconds rather than the ten the demo uses: the point
    here is that the tool really waits, and a suite nobody wants to run is
    a suite nobody runs.
    """
    monkeypatch.setattr(tools, "SLOW_TOOL_SECONDS", 3.0)
    start = time.monotonic()
    check_refund_policy("T-1041")
    assert time.monotonic() - start >= 3.0


def test_the_slow_tool_is_configurable(monkeypatch) -> None:
    """The wait is configurable, for a rehearsal that does not need it."""
    monkeypatch.setattr(tools, "SLOW_TOOL_SECONDS", 0.0)
    start = time.monotonic()
    check_refund_policy("T-1041")
    assert time.monotonic() - start < 1.0


def test_tools_lists_all_four_in_call_order() -> None:
    """The prompt states the order; this is what it has to match."""
    assert [tool.__name__ for tool in TOOLS] == [
        "classify_ticket",
        "look_up_order",
        "check_refund_policy",
        "draft_reply",
    ]


def test_every_known_ticket_works_with_every_tool(monkeypatch) -> None:
    """The prompt lists TICKETS' keys, so none of them may raise."""
    monkeypatch.setattr(tools, "SLOW_TOOL_SECONDS", 0.0)
    for ticket_id in TICKETS:
        for tool in TOOLS:
            assert tool(ticket_id)

def test_the_default_slow_tool_wait_is_long_enough_to_kill_a_pod_in() -> None:
    """Demo 1 needs a window to delete the pod in, and the runbook promises
    ten seconds. The other slow-tool tests monkeypatch this value, so with
    SLOW_TOOL_SECONDS=0 exported the whole suite passes green while the demo
    window is gone."""
    assert tools.SLOW_TOOL_SECONDS >= 5


def test_draft_reply_is_deterministic() -> None:
    """The tool demo 3 depends on. Its draft id is what the tamper script
    searches the exported archive for, and what a replayed step has to agree
    with — so this is the one that must never come from a clock or a random
    number."""
    assert tools.draft_reply("T-1041") == tools.draft_reply("T-1041")
    assert "DRAFT-1041" in tools.draft_reply("T-1041")
