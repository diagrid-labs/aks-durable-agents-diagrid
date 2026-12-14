"""The consumer's process: one ticket at a time, per replica.

One at a time on purpose. The replica count is the demo's dial, so each
replica has to mean one ticket in flight — a consumer that pulled ten at once
would make the queue drain without the pod count moving, which is the opposite
of what demo 2 claims.
"""

from __future__ import annotations

import os
import sys
import time

import httpx
from azure.identity import DefaultAzureCredential
from azure.servicebus import AutoLockRenewer, ServiceBusClient

from consumer import AGENT_URL, QUEUE_NAME, Outcome, RateLimited, process_one

# Enough that a broker outage does not become a hot loop, short enough that a
# transient blip costs one ticket's worth of delay.
RECEIVE_ERROR_BACKOFF_SECONDS = float(os.environ.get("RECEIVE_ERROR_BACKOFF_SECONDS", "3"))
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
# It is NOT bounded by the queue's lock any more — the lock is a minute and is
# renewed underneath this call — but it is bounded by MAX_LOCK_RENEWAL_SECONDS
# below, which has to cover this timeout plus the rate-limit backoff ladder.
AGENT_TIMEOUT_SECONDS = float(os.environ.get("AGENT_TIMEOUT_SECONDS", "240"))
# Renew the lock in the background for up to this long, so the queue's lock
# duration no longer has to be as long as the slowest ticket.
# 240s for one attempt plus 155s of rate-limit backoff is already past five
# minutes, and past the renewal window the renewer gives up silently and the
# settle call raises MessageLockLostError. Ten minutes covers the worst path.
MAX_LOCK_RENEWAL_SECONDS = float(os.environ.get("MAX_LOCK_RENEWAL_SECONDS", "600"))


class Ticket:
    """What process_one needs, read off the Service Bus message.

    An adapter rather than the message itself: ServiceBusReceivedMessage
    exposes body, message_id and delivery_count as read-only properties, so
    assigning to them raises AttributeError at the first ticket. The unit
    tests could not catch that — their fake message is a plain object with
    writable attributes, which is the shape this class now guarantees.
    """

    def __init__(self, message) -> None:
        self.body = str(message)
        self.message_id = str(message.message_id)
        # Service Bus counts deliveries from zero; the queue's
        # maxDeliveryCount counts from one.
        self.delivery_count = (message.delivery_count or 0) + 1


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

    # A short lock, renewed while the run is in flight, rather than a long one.
    # The queue's lock duration is how long a message stays invisible after a
    # consumer dies holding it: at five minutes, one crash-looping consumer
    # locks the whole backlog and the queue serves nothing for five minutes
    # while still reporting every message as active. Measured, not guessed —
    # it happened here, and in a live run it would have looked like KEDA scaling
    # pods against a queue that never drains.
    renewer = AutoLockRenewer(max_lock_renewal_duration=MAX_LOCK_RENEWAL_SECONDS)

    with client, renewer, client.get_queue_receiver(QUEUE_NAME, prefetch_count=0) as receiver:
        while True:
            # Nothing in here may end the process. A consumer that exits takes
            # its unsettled message's lock with it and comes back as a crash
            # loop; with enough replicas that is a queue which serves nothing
            # while reporting itself full. Settling can fail on its own
            # (MessageLockLostError is raised client-side once the lock has
            # expired), so even the tidy-up is inside the guard.
            try:
                for message in receiver.receive_messages(max_message_count=1, max_wait_time=5):
                    renewer.register(receiver, message)
                    ticket = Ticket(message)
                    print(f"TICKET {ticket.body} (delivery {ticket.delivery_count})", flush=True)

                    outcome = process_one(ticket, start_run)
                    print(f"TICKET {ticket.body} -> {outcome.value}", flush=True)

                    try:
                        if outcome is Outcome.COMPLETE:
                            receiver.complete_message(message)
                        elif outcome is Outcome.DEAD_LETTER:
                            receiver.dead_letter_message(message, reason="too many deliveries")
                        else:
                            receiver.abandon_message(message)
                    except Exception as error:  # noqa: BLE001
                        # The lock is gone, so Service Bus will redeliver it
                        # regardless. Saying so is more useful than dying.
                        print(f"NOTE: could not settle {ticket.body}: {error}", flush=True)
            except KeyboardInterrupt:
                raise
            except Exception as error:  # noqa: BLE001
                print(f"NOTE: receive loop error, continuing: {error}", flush=True)
                time.sleep(RECEIVE_ERROR_BACKOFF_SECONDS)


if __name__ == "__main__":
    main()
