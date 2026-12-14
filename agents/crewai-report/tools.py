"""The report crew's three tools, as plain functions.

Same shape as the ticket agent's tools and for the same reasons: plain
functions so the framework can read their names, arguments and docstrings,
and every answer derived from the fixture so a replayed step and a fresh one
agree. Demo 1 drains the node under this crew mid-run, and the run has to
come back looking identical.
"""

from __future__ import annotations

import os
import time

# Demo 1 drains a node while read_background is in flight, so the default is
# long enough to do that by hand. Kept as a knob for the same reason as the
# ticket agent's: a demo that fans out cannot afford ten seconds a step.
SLOW_TOOL_SECONDS = float(os.environ.get("SLOW_TOOL_SECONDS", "10"))

# The topics the crew can report on. The system prompt lists these keys, so it
# can never name a topic the tools do not know.
TOPICS: dict[str, dict[str, str]] = {
    "R-201": {
        "title": "Durable execution for agent workloads",
        "sources": "3 papers, 2 vendor docs, 1 CNCF talk",
        "background": "Agent frameworks keep state in memory; a restart loses the run.",
    },
    "R-202": {
        "title": "Event-driven autoscaling on Kubernetes",
        "sources": "2 KEDA docs pages, 1 conference talk, 1 benchmark",
        "background": "Queue depth is the signal; replica count follows the backlog.",
    },
    "R-203": {
        "title": "Workload identity for AI agents",
        "sources": "1 SPIFFE spec, 2 platform docs, 1 incident write-up",
        "background": "An agent that calls tools needs an identity the tool can verify.",
    },
}


def _topic(topic_id: str) -> dict[str, str]:
    """Look a topic up, or say which ones exist."""
    try:
        return TOPICS[topic_id]
    except KeyError:
        known = ", ".join(sorted(TOPICS))
        raise KeyError(f"No topic {topic_id}. The topics on file are: {known}.")


def find_sources(topic_id: str) -> str:
    """Return what source material exists for the topic."""
    topic = _topic(topic_id)
    print(f"TOOL find_sources {topic_id}", flush=True)
    return f"{topic_id} ({topic['title']}): {topic['sources']}."


def read_background(topic_id: str) -> str:
    """Return the background reading. This one takes a while; that is normal."""
    topic = _topic(topic_id)
    print(f"TOOL read_background {topic_id} (slow)", flush=True)
    time.sleep(SLOW_TOOL_SECONDS)
    return f"Background for {topic_id}: {topic['background']}"


def draft_outline(topic_id: str) -> str:
    """File the report outline and return its draft ID."""
    topic = _topic(topic_id)
    print(f"TOOL draft_outline {topic_id}", flush=True)
    # From the topic ID, never a clock or a random number, so a replayed step
    # and a fresh one cannot disagree.
    outline_id = f"OUTLINE-{topic_id.removeprefix('R-')}"
    return f"Filed {outline_id} for {topic_id} ({topic['title']})."


TOOLS = [find_sources, read_background, draft_outline]
