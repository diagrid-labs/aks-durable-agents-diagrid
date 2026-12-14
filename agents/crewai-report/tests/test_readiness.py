"""Readiness: the pod must not take traffic before the backend takes runs.

The agent's HTTP port answers as soon as uvicorn binds it, but Diagrid only
finishes wiring the app connection once that port answers, and the workflow
backend only accepts new runs once that wiring is done. Posting in the gap
returns HTTP 500 "failed to create workflow instance: context canceled" —
measured on every first POST in the university-labs track, nine times out of
nine.

On Kubernetes that gap is worse than a bad first POST: a Service with a
ready pod behind it sends real traffic into it. So readiness is not "the
port is open", it is "a run can be created", and only trying to create one
can answer that.

These tests exercise the state machine, not the HTTP route — the route is
one line in app.py that reads this state.
"""

from __future__ import annotations

import pytest

from readiness import Readiness


class FakeClient:
    """A workflow client that refuses a given number of times, then accepts."""

    def __init__(self, refusals: int = 0) -> None:
        self.refusals = refusals
        self.scheduled: list[str] = []
        self.terminated: list[str] = []
        self.purged: list[str] = []

    def schedule_new_workflow(self, name, instance_id=None, start_at=None):
        if self.refusals > 0:
            self.refusals -= 1
            raise RuntimeError("failed to create workflow instance: context canceled")
        self.scheduled.append(instance_id)
        return instance_id

    def terminate_workflow(self, instance_id):
        self.terminated.append(instance_id)

    def wait_for_workflow_completion(self, instance_id, **kwargs):
        return None

    def purge_workflow(self, instance_id):
        self.purged.append(instance_id)


def test_not_ready_before_any_probe() -> None:
    assert Readiness("wf").status_code == 503


def test_ready_once_a_run_can_be_created() -> None:
    readiness = Readiness("wf")
    readiness.probe_once(FakeClient())
    assert readiness.status_code == 200


def test_a_refused_probe_leaves_it_not_ready() -> None:
    readiness = Readiness("wf")
    readiness.probe_once(FakeClient(refusals=1))
    assert readiness.status_code == 503


def test_the_probe_instance_is_removed_again() -> None:
    """A probe left behind sits in `diagrid workflow list` beside real runs."""
    client = FakeClient()
    readiness = Readiness("wf")
    readiness.probe_once(client)
    assert client.purged == client.scheduled


def test_a_probe_that_cannot_be_removed_still_reports_ready() -> None:
    """Untidy is not unhealthy: the run can be created, so the pod is ready."""
    client = FakeClient()
    client.purge_workflow = lambda instance_id: (_ for _ in ()).throw(RuntimeError("nope"))
    readiness = Readiness("wf")
    readiness.probe_once(client)
    assert readiness.status_code == 200


def test_the_probe_id_differs_between_pods() -> None:
    """A probe left behind by an earlier pod must not block this one.

    The old version of this test injected a different pid and asserted the
    ids differed, which would pass against any implementation: in a container
    the entrypoint is PID 1 on every pod and every restart, so a pid-derived
    id is a constant. If a pod dies between scheduling the probe and purging
    it, the leftover instance is non-terminal, Dapr refuses to reuse its id,
    and every later pod fails readiness forever — restarting does not help,
    because the next pod picks the same id.
    """
    same_pid = [Readiness("wf", pid=1).probe_id for _ in range(5)]
    assert len(set(same_pid)) == 5, "two pods with PID 1 would collide"


@pytest.mark.parametrize("refusals", [0, 3])
def test_probe_until_ready_keeps_trying(refusals: int) -> None:
    readiness = Readiness("wf")
    readiness.probe_until_ready(FakeClient(refusals=refusals), retry_seconds=0, first_delay_seconds=0)
    assert readiness.status_code == 200
