"""The ticket agent's four tools, as plain functions.

They are plain functions on purpose: LangChain reads each one's name,
arguments and docstring to build the tool the model calls, and the CrewAI
copy of this demo can import the same module unchanged.

Every answer is derived from TICKETS, so a tool called twice with the same
ticket gives the same answer. That is what makes a resumed run look right
on screen: the steps replayed from history match the steps that ran.
"""

from __future__ import annotations

import os
import time

# How long check_refund_policy takes. Ten seconds gives a presenter room to
# delete a pod while the tool is in flight, which is demo 1, and it is also
# what paces demo 2: sixty tickets at this speed takes the two minutes that
# segment needs. Both manifests set it to 10; a test pins the default, because
# exporting SLOW_TOOL_SECONDS=0 would otherwise leave the suite green and the
# demo window gone.
SLOW_TOOL_SECONDS = float(os.environ.get("SLOW_TOOL_SECONDS", "10"))

# The fixture the whole demo is built on. Every answer below is derived from
# it rather than generated, so a step replayed from workflow history and a
# fresh one agree -- which is what demo 1 rests on, and what makes a ticket
# redelivered in demo 2 reach the same draft the second time.
TICKETS: dict[str, dict[str, str]] = {
    "T-1041": {
        "subject": "Order arrived damaged",
        "category": "refund",
        "order": "ORD-55120, shipped 2026-12-02, delivered 2026-12-09",
        "policy": "Refundable within 30 days of delivery. Damage reported: eligible.",
    },
    "T-1042": {
        "subject": "Wrong size delivered",
        "category": "exchange",
        "order": "ORD-55148, shipped 2026-12-04, delivered 2026-12-10",
        "policy": "Exchange within 30 days. One free return label per order.",
    },
    "T-1043": {
        "subject": "Charged twice for one order",
        "category": "billing",
        "order": "ORD-55163, two authorisations on 2026-12-05",
        "policy": "Duplicate authorisation is released after 7 days, or refunded on request.",
    },
}


def _ticket(ticket_id: str) -> dict[str, str]:
    """Look a ticket up, or say which ones exist."""
    try:
        return TICKETS[ticket_id]
    except KeyError:
        known = ", ".join(sorted(TICKETS))
        raise KeyError(f"No ticket {ticket_id}. The tickets on file are: {known}.")


def classify_ticket(ticket_id: str) -> str:
    """Return what kind of request the ticket is: refund, exchange or billing."""
    ticket = _ticket(ticket_id)
    print(f"TOOL classify_ticket {ticket_id}", flush=True)
    return f"{ticket_id} is a {ticket['category']} request: {ticket['subject']}."


def look_up_order(ticket_id: str) -> str:
    """Return the order behind the ticket, with its shipping dates."""
    ticket = _ticket(ticket_id)
    print(f"TOOL look_up_order {ticket_id}", flush=True)
    return f"{ticket_id} concerns {ticket['order']}."


def check_refund_policy(ticket_id: str) -> str:
    """Return the policy that applies. This one takes a while; that is normal."""
    ticket = _ticket(ticket_id)
    print(f"TOOL check_refund_policy {ticket_id} (slow)", flush=True)
    time.sleep(SLOW_TOOL_SECONDS)
    return f"Policy for {ticket_id}: {ticket['policy']}"


def draft_reply(ticket_id: str) -> str:
    """File the drafted reply and return its draft ID."""
    ticket = _ticket(ticket_id)
    print(f"TOOL draft_reply {ticket_id}", flush=True)
    # Derived from the ticket ID, never from a clock or a random number, so a
    # replayed step and a fresh one cannot disagree.
    draft_id = f"DRAFT-{ticket_id.removeprefix('T-')}"
    return f"Filed {draft_id} for {ticket_id} ({ticket['category']})."


TOOLS = [classify_ticket, look_up_order, check_refund_policy, draft_reply]
