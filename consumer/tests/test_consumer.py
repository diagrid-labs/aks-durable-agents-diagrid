"""What the consumer must get right for demo 2 to be honest.

The queue depth is the demo's whole visual: KEDA reads it, and so does anyone
watching
the replica count beside it. Anything that settles a message before its work
is done makes the graph lie, and anything that starts a second run for a
redelivered message makes the agent lie.
"""

from __future__ import annotations

import pytest

from consumer import Outcome, process_one, session_id_for


class Message:
    def __init__(self, body: str, message_id: str, delivery_count: int = 1) -> None:
        self.body = body
        self.message_id = message_id
        self.delivery_count = delivery_count


def ok(_task: str, _session_id: str) -> dict:
    return {"type": "workflow_completed", "instance_id": "wf-1"}


def test_the_same_message_always_maps_to_the_same_session() -> None:
    """Service Bus redelivers, and the id has to be stable across deliveries.

    This pins the hash, not a deduplication guarantee: the runner mints its
    own workflow id per request, so a redelivered ticket is answered again
    from the start. What this buys is that both runs share a prefix, so they
    are visibly one ticket in the Console and in a log.
    """
    first = session_id_for(Message("T-1041", "m-7"))
    second = session_id_for(Message("T-1041", "m-7", delivery_count=4))
    assert first == second


def test_different_messages_get_different_sessions() -> None:
    assert session_id_for(Message("T-1041", "m-7")) != session_id_for(Message("T-1041", "m-8"))


def test_a_completed_run_settles_the_message() -> None:
    assert process_one(Message("T-1041", "m-1"), ok) is Outcome.COMPLETE


def test_a_failed_run_abandons_so_it_comes_back() -> None:
    def fails(_task, _session):
        return {"type": "workflow_failed", "error": "boom"}

    assert process_one(Message("T-1041", "m-2"), fails) is Outcome.ABANDON


def test_a_crashed_call_abandons_rather_than_losing_the_ticket() -> None:
    def explodes(_task, _session):
        raise ConnectionError("the agent pod went away")

    assert process_one(Message("T-1041", "m-3"), explodes) is Outcome.ABANDON


def test_a_poison_message_is_dead_lettered_not_retried_forever() -> None:
    """Past the queue's delivery limit, retrying only keeps the depth high and
    KEDA scaling for work that will never succeed."""

    def explodes(_task, _session):
        raise ConnectionError("still broken")

    message = Message("T-1041", "m-4", delivery_count=10)
    assert process_one(message, explodes, max_delivery_count=10) is Outcome.DEAD_LETTER


@pytest.mark.parametrize("attempts", [1, 3])
def test_rate_limiting_is_retried_in_process_not_abandoned(attempts: int) -> None:
    """A 429 from Azure OpenAI is a wait, not a failure. Abandoning on it
    returns the message to the queue, which raises the depth, which tells KEDA
    to add replicas, which asks the throttled model for more — the wrong way
    round."""
    calls = {"n": 0}

    def throttled_then_ok(task, session):
        calls["n"] += 1
        if calls["n"] <= attempts:
            raise RateLimited("429")
        return ok(task, session)

    assert process_one(Message("T-1041", "m-5"), throttled_then_ok, backoff_seconds=0) is Outcome.COMPLETE
    assert calls["n"] == attempts + 1


def test_rate_limiting_eventually_gives_up_and_abandons() -> None:
    def always_throttled(_task, _session):
        raise RateLimited("429")

    outcome = process_one(
        Message("T-1041", "m-6"), always_throttled, backoff_seconds=0, max_rate_limit_retries=2
    )
    assert outcome is Outcome.ABANDON


from consumer import RateLimited  # noqa: E402  - imported late so the test file reads top-down
