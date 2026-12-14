# Demo 1: kill and drain

**Runs for:** about 8 minutes
**Claim:** An agent that loses its pod mid-thought does not lose its work, and
does not redo what it already did.

## Where to look

Three surfaces, and every Console check has a CLI equivalent so you are never
stuck behind a browser:

| Surface | How to open it | What it tells you here |
|---------|----------------|------------------------|
| **The agent log** | `kubectl logs -n agents -l app=ticket-agent -f --max-log-requests=20` | one `TOOL` line per tool call. This is the evidence for the whole demo |
| **Pods** | `kubectl get pods -n agents -w` | the killed pod leaving and its replacement arriving |
| **Diagrid Console** | `diagrid web`, then the `reactor-demos` project and the `ticket-agent` agent | the run's step graph: every activity, its result, and the run ending `completed` |
| **Same thing, CLI** | `diagrid workflow list --id ticket-agent --project reactor-demos` | the run and its status, without a browser |

The Azure portal is not involved in this demo — no queue, no Service Bus.

## Before you start

This demo deletes a pod. Confirm which cluster that will happen on:

```bash
kubectl config current-context     # aks-reactor-agents
```

If it says anything else, `kubectl config use-context aks-reactor-agents`
before going further. Then:

```bash
kubectl get pods -n agents
kubectl get pods -n prj-14713606
```

The first lists your own pods; expect `ticket-agent` and `report-crew` at
`1/1 Running`. The second is the namespace Diagrid created for the project,
holding one sidecar per registered agent — the names are numeric ids, not the
agent names:

```
sidecar-14713606-14713619-cf54b6979-hbk4c    1/1   Running
sidecar-14713606-14713622-67b5485f6c-mjp8v   1/1   Running
```

Two pods at `1/1`, one per agent. The app connects out to its sidecar, so if
these are missing the agent will start and then fail every run.

Now open the log and the port-forward, each in its own pane:

```bash
kubectl logs -n agents -l app=ticket-agent -f --max-log-requests=20
kubectl port-forward -n agents svc/ticket-agent 5001:80
```

The port-forward prints `Forwarding from 127.0.0.1:5001 -> 5001` and then
stays silent. Leave it running.

## The run

Open the ticket. The agent classifies it, looks up the order, checks the
refund policy — that tool takes ten seconds on purpose — then drafts a reply.

```bash
curl -X POST http://127.0.0.1:5001/agent/run \
  -H "Content-Type: application/json" \
  -d '{"task":"Handle ticket T-1042","session_id":"demo-1"}'
```

PowerShell — `curl` there is an alias for `Invoke-WebRequest` and will not do
this:

```powershell
$body = @{ task = "Handle ticket T-1042"; session_id = "demo-1" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5001/agent/run `
  -ContentType application/json -Body $body -TimeoutSec 300
```

The log prints a line per tool:

```
TOOL classify_ticket T-1042
TOOL look_up_order T-1042
TOOL check_refund_policy T-1042 (slow)
```

Left alone, the run finishes in about fifteen seconds and curl returns JSON
containing `"type": "workflow_completed"` and the drafted reply. You are not
going to leave it alone.

## The kill

**Kill it the moment the `(slow)` line appears, not at the end of the ten
seconds.** The line prints and *then* the tool sleeps, so the whole window is
ahead of you — and the pod gets five more seconds after SIGTERM to finish what
it is doing. Kill it late and the dying pod completes the ticket inside that
grace period, the replacement has nothing to pick up, and the demo looks like
it did nothing. Kill it early and there is real work left.

```bash
kubectl delete pod -n agents -l app=ticket-agent --grace-period=5
```

The curl connection dies. **Say so.** `POST /agent/run` holds the connection
until the workflow finishes, so killing the pod kills the response while the
work carries on. Someone watching will notice; it is better coming from
you, and it is the point: the caller's connection is not the unit of
durability.

## The recovery

A replacement pod starts, waits for the workflow backend to accept runs, and
picks the run up.

```bash
kubectl get pods -n agents -w
kubectl logs -n agents -l app=ticket-agent --tail=20
```

The watch pane shows the old pod go `Terminating` and a new one walk through
`Pending` → `ContainerCreating` → `Running` → `1/1`. The gap between `Running`
and `1/1` is the readiness probe: the pod does not report ready until it has
proved it can create a workflow run, so `1/1` means the whole chain is up.

The new pod's log shows **two** lines:

```
TOOL check_refund_policy T-1042 (slow)
TOOL draft_reply T-1042
```

That is the demo, and the two lines say different things. `check_refund_policy`
was in flight when the pod died, so it is **retried** — an interrupted activity
has no result to replay. `draft_reply` had not started yet.

**The proof is what is missing.** `classify_ticket` and `look_up_order` had
already completed, and they do not appear at all: replayed from history, not
re-executed. The model was not asked about them again, the order was not looked
up twice, and the customer gets one draft.

Confirm it finished, in whichever surface you prefer:

- **Console** — `diagrid web`, open the `reactor-demos` project and the
  `ticket-agent` agent. The run is top of the list at `completed`, and opening
  it shows the step graph: four tool activities, the three from before the
  kill marked complete, and the whole thing stitched across two pods.
- **CLI** — `diagrid workflow list --id ticket-agent --project reactor-demos`,
  which prints a row per run:

  ```
  APP ID          WORKFLOW ID                       NAME                                 START AT
  ticket-agent    graph-demo-1-cf7e6da3             dapr.langgraph.TicketAgent.workflow  2026-12-14T17:33:20Z
  ```

## If someone asks

**"Did it just start over?"** No — and the log is the evidence. A restart that
redid the work would print four tool lines on the new pod. It printed two, and
the two it skipped are the two that had already finished.

**"What if the tool had side effects?"** Within a run, a completed activity is
never re-run; an activity interrupted mid-flight is retried, so tools have to
be idempotent. Be precise about the boundary: that guarantee is per run. A
ticket redelivered by the queue in demo 2 starts a *new* run — the runner
mints its own instance id per request — so a tool with real side effects needs
its own idempotency key. The session id in `consumer/consumer.py` is the id to
build one from.

**"Where is the state?"** In the PostgreSQL that Diagrid installed in this
cluster: `kubectl get pods -n shared-postgresql`. It never leaves.

## Keep this run

Demo 3 is stronger on the run that survived the kill than on a clean one.
Write down the workflow id.

```bash
diagrid workflow list --id ticket-agent --project reactor-demos | tail -3
```

Copy the `WORKFLOW ID` of the run you just did — the `graph-demo-1-...` one.
Demo 3 takes it as its argument.

## If it goes wrong

- **No tool lines at all:** the pod is not ready yet. `/healthz/ready` answers
  200 only once a run can be created; wait for `1/1`.
- **The run fails rather than resuming:** check the sidecar is up
  (`kubectl get pods -n prj-14713606`) before blaming the agent.
- **The replacement logs nothing at all:** you killed it too late. The pod
  has five seconds after SIGTERM, and if less than that was left it finished
  the ticket on its way out. The run still shows `completed`, which is correct
  but proves nothing on screen. Start another ticket and kill it as the
  `(slow)` line appears. T-1041 and T-1043 behave the same way.
- **The port-forward dies when you kill the pod.** It is bound to the pod, not
  the Service. Restart it before running another ticket, or the next curl hangs
  against a closed tunnel.
