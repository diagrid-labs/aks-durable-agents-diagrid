"""Whether this pod can take traffic yet.

Readiness here means "the workflow backend will accept a run", not "the HTTP
port is open". Only trying to create a run answers that, so the probe
schedules a throwaway workflow ten years out, where no worker will ever pick
it up, and removes it again.

app.py runs probe_until_ready on a daemon thread and serves status_code from
GET /healthz/ready. The thread never blocks startup: the readiness it waits
for cannot happen until this app's port is already answering, so a probe
that waited inline would deadlock against its own precondition.
"""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta, timezone

# Seconds before the first probe. Probing before the handshake is not merely
# useless: the create blocks for about half a minute instead of failing fast.
FIRST_DELAY_SECONDS = 2.0
RETRY_SECONDS = 2.0
# After this many refusals the probe starts saying why, and repeats on that
# cadence. 15 x 2s is about half a minute: five times the longest healthy wait
# measured in the university-labs track (6.1s).
COMPLAIN_EVERY_ATTEMPTS = 15
# Seconds to let a terminate land before purging. terminate only enqueues a
# terminate message, and a purge is legal only on a terminal instance.
TIDY_TIMEOUT_SECONDS = 10


class Readiness:
    """The pod's readiness state, and the probe that decides it."""

    def __init__(self, workflow_name: str, pid: int | None = None) -> None:
        self.workflow_name = workflow_name
        # Random, not the pid. In a container the entrypoint is PID 1 on every
        # pod and every restart, so a pid-derived id is a constant -- and if a
        # pod dies between scheduling this probe and purging it, the leftover
        # instance is non-terminal, Dapr refuses to reuse its id, and every
        # later pod fails readiness forever. The pid is kept in the name only
        # to make a leftover traceable to the process that left it.
        self.probe_id = (
            f"readiness-probe-{pid if pid is not None else os.getpid()}-{uuid.uuid4().hex[:8]}"
        )
        self._ready = False

    @property
    def status_code(self) -> int:
        """200 once a run can be created, 503 until then.

        A startup gate, not a liveness check: this never returns to 503. If
        the sidecar connection dies later the pod stays in the Service and
        its POSTs hang until the caller gives up. Re-probing periodically
        would catch that, at the cost of a throwaway workflow per probe in
        the same list demos 1 and 3 read from; for a one-hour session the
        gate is the part that matters.
        """
        return 200 if self._ready else 503

    def probe_once(self, client) -> bool:
        """Try to create a throwaway run. Returns whether it worked."""
        try:
            client.schedule_new_workflow(
                self.workflow_name,
                instance_id=self.probe_id,
                start_at=datetime.now(timezone.utc) + timedelta(days=3650),
            )
        except Exception:  # noqa: BLE001 - any refusal means "not yet"
            return False
        # Ready first: the question is answered, and the tidy-up is this
        # thread's business, not the caller's.
        self._ready = True
        self._remove_probe(client)
        return True

    def probe_until_ready(
        self,
        client,
        retry_seconds: float = RETRY_SECONDS,
        first_delay_seconds: float = FIRST_DELAY_SECONDS,
    ) -> None:
        """Probe until a run can be created. Never gives up, never exits.

        A refusal that is not transient is an operator's to fix, and killing
        the pod would take the explanation off their screen -- so after about
        half a minute it starts printing what went wrong instead, and the
        readiness probe keeps the pod out of the Service meanwhile.
        """
        time.sleep(first_delay_seconds)
        attempts = 0
        while not self.probe_once(client):
            attempts += 1
            if attempts % COMPLAIN_EVERY_ATTEMPTS == 0:
                print(
                    f"STILL WAITING: the workflow backend has refused {attempts} "
                    f"attempts to start a run for {self.workflow_name}. The usual "
                    "causes are no agent of this name in the project, the wrong "
                    "project, or an expired login. Still trying.",
                    flush=True,
                )
            time.sleep(retry_seconds)

    def _remove_probe(self, client) -> None:
        """Delete the probe instance; a leftover is untidy, not unhealthy."""
        try:
            client.terminate_workflow(self.probe_id)
            try:
                client.wait_for_workflow_completion(
                    self.probe_id,
                    fetch_payloads=False,
                    timeout_in_seconds=TIDY_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                # The wait gives the purge its best chance; it does not get to
                # veto it. Purging without any wait loses the race every time.
                pass
            client.purge_workflow(self.probe_id)
        except Exception as error:  # noqa: BLE001
            print(
                f"NOTE: could not remove the readiness probe {self.probe_id}: "
                f"{error}. It is scheduled ten years out and will never run, but "
                "it will show up in the workflow list.",
                flush=True,
            )


def serve_readiness(readiness: Readiness, port: int) -> None:
    """Answer GET /healthz/ready on its own port, forever.

    Its own port because the Diagrid runner builds its FastAPI app inside
    serve() and never exposes it, so adding a route there would mean reaching
    into package internals that a version bump can move.
    """
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
            if self.path.rstrip("/") != "/healthz/ready":
                self.send_error(404)
                return
            code = readiness.status_code
            body = b"ready\n" if code == 200 else b"waiting for the workflow backend\n"
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            """Silence it: kubelet probes every few seconds and the demo
            reader of this log needs it."""

    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
