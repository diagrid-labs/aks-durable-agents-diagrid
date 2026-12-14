"""The consumer's process: one ticket at a time, per replica.

One at a time on purpose. The replica count is the demo's dial, so each
replica has to mean one ticket in flight — a consumer that pulled ten at once
would make the queue drain without the pod count moving, which is the opposite
of what the slide claims.
"""

from __future__ import annotations

import os
import sys

import httpx
from azure.identity import DefaultAzureCredential
from azure.servicebus import ServiceBusClient

from consumer import AGENT_URL, QUEUE_NAME, Outcome, RateLimited, process_one

NAMESPACE = os.environ.get("SB_NAMESPACE_FQDN", "")
# Workload identity is the better answer and the code below still prefers it:
# set SB_NAMESPACE_FQDN and leave SB_CONNECTION_STRING unset. It is not what
# this demo runs on, because creating the role assignment the identity needs
# was refused on this subscription (MissingSubscription on every form of
# `az role assignment create`, while reads worked). The federated credential
# for serviceaccount agents:ticket-consumer exists, so this is one role
# assignment away from being the no-secret path it should be.
CONNECTION_STRING = os.environ.get("SB_CONNECTION_STRING", "")
# Longer than any agent run: the HTTP call holds until the workflow finishes.
# Shorter than the queue's five-minute lock, so a hung call loses its lock
# while this process still knows about it.
AGENT_TIMEOUT_SECONDS = float(os.environ.get("AGENT_TIMEOUT_SECONDS", "240"))


def start_run(task: str, session_id: str) -> dict:
    """POST the ticket to the agent and wait for its run to finish."""
    response = httpx.post(
        AGENT_URL,
        json={"task": task, "session_id": session_id},
        timeout=AGENT_TIMEOUT_SECONDS,
    )
    if response.status_code == 429:
        raise RateLimited(response.text[:200])
    response.raise_for_status()
    return response.json()


def main() -> None:
    if CONNECTION_STRING:
        client = ServiceBusClient.from_connection_string(CONNECTION_STRING)
        print(f"CONSUMER: reading {QUEUE_NAME} with a scoped SAS key", flush=True)
    elif NAMESPACE:
        # No secret to rotate: the pod's own federated service account is what
        # Service Bus authorises.
        client = ServiceBusClient(NAMESPACE, DefaultAzureCredential())
        print(f"CONSUMER: reading {QUEUE_NAME} from {NAMESPACE} as a workload identity", flush=True)
    else:
        sys.exit("FATAL: set SB_CONNECTION_STRING or SB_NAMESPACE_FQDN. The consumer has no queue to read.")

    with client, client.get_queue_receiver(QUEUE_NAME, prefetch_count=0) as receiver:
        while True:
            for message in receiver.receive_messages(max_message_count=1, max_wait_time=5):
                ticket = str(message)
                print(f"TICKET {ticket} (delivery {message.delivery_count + 1})", flush=True)
                message.body = ticket
                message.message_id = str(message.message_id)
                message.delivery_count = message.delivery_count + 1

                outcome = process_one(message, start_run)
                print(f"TICKET {ticket} -> {outcome.value}", flush=True)

                if outcome is Outcome.COMPLETE:
                    receiver.complete_message(message)
                elif outcome is Outcome.DEAD_LETTER:
                    receiver.dead_letter_message(message, reason="too many deliveries")
                else:
                    receiver.abandon_message(message)


if __name__ == "__main__":
    main()
