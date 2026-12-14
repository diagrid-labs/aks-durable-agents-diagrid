"""Pull tickets off Azure Service Bus and run the agent on them.

Why this pulls from Service Bus itself, rather than taking a Dapr
subscription: a subscription drains the queue centrally and hands messages to
the app, so the queue depth KEDA scales on would sit near zero whatever the
backlog. The demo needs the depth to be the real backlog, which means the
thing that scales has to be the thing that holds the message.

A message is settled only when its run has finished. That is why the queue's
lock duration is five minutes: it has to outlast a whole agent run, including
a slow tool and a model that is thinking.
"""

from __future__ import annotations

import enum
import hashlib
import os
import time
from typing import Callable, Protocol

QUEUE_NAME = os.environ.get("SB_QUEUE", "tickets")
AGENT_URL = os.environ.get("AGENT_URL", "http://ticket-agent.agents.svc.cluster.local/agent/run")
# Matches the queue's maxDeliveryCount. Past it Service Bus dead-letters the
# message anyway; doing it deliberately keeps the queue depth honest.
MAX_DELIVERY_COUNT = int(os.environ.get("SB_MAX_DELIVERY_COUNT", "10"))
MAX_RATE_LIMIT_RETRIES = int(os.environ.get("MAX_RATE_LIMIT_RETRIES", "5"))
BACKOFF_SECONDS = float(os.environ.get("BACKOFF_SECONDS", "5"))


class RateLimited(RuntimeError):
    """Azure OpenAI said 429. A wait, not a failure."""


class Outcome(enum.Enum):
    COMPLETE = "complete"
    ABANDON = "abandon"
    DEAD_LETTER = "dead-letter"


class Message(Protocol):
    body: str
    message_id: str
    delivery_count: int


def session_id_for(message: Message) -> str:
    """A stable session id for this message, however often it is redelivered.

    The agent's workflow instance id is derived from the session id, so a
    redelivered message rejoins the run already in flight instead of starting
    a second one. Without this, one dropped lock becomes two agents working
    the same ticket — visible to the audience in the Console, and the kind of
    thing an enterprise buyer is in the room to ask about.
    """
    return "sb-" + hashlib.sha256(message.message_id.encode()).hexdigest()[:16]


def process_one(
    message: Message,
    start_run: Callable[[str, str], dict],
    *,
    max_delivery_count: int = MAX_DELIVERY_COUNT,
    max_rate_limit_retries: int = MAX_RATE_LIMIT_RETRIES,
    backoff_seconds: float = BACKOFF_SECONDS,
) -> Outcome:
    """Run one ticket and say what should happen to its message."""
    session_id = session_id_for(message)

    for attempt in range(max_rate_limit_retries + 1):
        try:
            result = start_run(message.body, session_id)
        except RateLimited:
            if attempt == max_rate_limit_retries:
                # Give the message back rather than hold a lock that will
                # expire anyway. The queue stays deep, which is the truth.
                return Outcome.ABANDON
            time.sleep(backoff_seconds * (2**attempt))
            continue
        except Exception:
            # Anything else — the pod went away mid-run, the agent refused —
            # means the ticket is not done. Give it back, unless it has come
            # back too often to be worth another replica's time.
            if message.delivery_count >= max_delivery_count:
                return Outcome.DEAD_LETTER
            return Outcome.ABANDON
        else:
            if result.get("type") == "workflow_completed":
                return Outcome.COMPLETE
            if message.delivery_count >= max_delivery_count:
                return Outcome.DEAD_LETTER
            return Outcome.ABANDON

    return Outcome.ABANDON
