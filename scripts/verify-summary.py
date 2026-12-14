"""Summarise one run's verification, for demo 3 step 1.

`diagrid workflow get` prints the whole history, and the run's output field
alone is tens of thousands of characters of model metadata: on a projector it
scrolls for a page and a half and the line that matters goes past. Do not run
it bare in a live run, and do not grep it either — "status" matches inside the
payload as well as outside it.

The JSON has three top-level blocks: execution, history and verification.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    raw = sys.stdin.read()
    # The CLI prints a console link before the JSON, so start at the brace.
    start = raw.find("{")
    if start < 0:
        sys.exit("No JSON in that output — is the workflow id right?")
    run, _ = json.JSONDecoder().raw_decode(raw[start:])

    execution = run.get("execution", {})
    verification = run.get("verification", {})
    signed = int(verification.get("signedEventCount", 0))
    total = int(verification.get("eventCount", 0))

    print(f"  workflow:     {execution.get('workflowId', '?')}")
    print(f"  agent:        {execution.get('appId', '?')}")
    print(f"  status:       {execution.get('status', '?')}")
    print(f"  took:         {int(execution.get('executionTimeMs', 0)) / 1000:.1f}s")
    print(f"  verification: {verification.get('status', 'NOT SIGNED')}")
    print(f"  signed:       {signed} of {total} events")

    # An unsigned run cannot be signed later, so this is worth shouting about
    # before it is on a screen in front of people.
    if verification.get("status") != "verified" or signed != total:
        sys.exit("\n  This run is not fully verified. Do not use it for demo 3.")


if __name__ == "__main__":
    main()
