# /// script
# requires-python = ">=3.11"
# dependencies = ["azure-servicebus"]
# ///
"""Fill the queue for demo 2.

Reads the connection string from Azure at the moment it is needed and never
writes it anywhere:

    uv run scripts/send-tickets.py 60

Run it with `uv run`, not bare `python`. The dependency block above lets uv
fetch azure-servicebus into a throwaway environment; a bare `python` fails
with `ModuleNotFoundError: No module named 'azure'` unless you happen to have
it installed globally.

Sixty, because it saturates the scalers: KEDA goes to its ceiling of 20
consumers and 10 agents, where thirty only reached 15 and 8. It does not buy
much time -- thirty drained in about 100 seconds and sixty in 104, since the
scaler absorbs the extra work -- so do not send more hoping for a longer
demo. What you get for the extra thirty is both deployments visibly maxed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

from azure.servicebus import ServiceBusClient, ServiceBusMessage

RG = "rg-reactor-agents-demo"
NAMESPACE = "sb-reactor-agents"
QUEUE = "tickets"
# The three fixture tickets, cycled. Every answer is derived from fixture data,
# so a replayed step and a fresh one agree.
TICKETS = ["T-1041", "T-1042", "T-1043"]


def connection_string() -> str:
    # shutil.which, because on Windows `az` is az.cmd and subprocess will not
    # find a bare "az" without a shell — and passing shell=True here would put
    # the connection string through a command line.
    az = shutil.which("az")
    if az is None:
        sys.exit("FATAL: the Azure CLI is not on PATH.")

    return subprocess.run(
        [
            az, "servicebus", "queue", "authorization-rule", "keys", "list",
            "-g", RG, "--namespace-name", NAMESPACE, "--queue-name", QUEUE,
            "-n", "listen-send", "--query", "primaryConnectionString", "-o", "tsv",
        ],
        capture_output=True, text=True, check=True, shell=False,
    ).stdout.strip()


def main() -> None:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 60

    with ServiceBusClient.from_connection_string(connection_string()) as client:
        with client.get_queue_sender(QUEUE) as sender:
            # In batches, or forty round trips make the queue climb in steps
            # slow enough that KEDA reacts to the sending rather than the
            # backlog.
            sender.send_messages(
                [ServiceBusMessage(f"Handle ticket {TICKETS[i % len(TICKETS)]}") for i in range(count)]
            )

    print(f"Sent {count} tickets to {QUEUE}.")
    print("Watch it with:  kubectl get pods -n agents -w")


if __name__ == "__main__":
    main()
