# Demo 1: kill and drain

**After Mark's slide:** The developer reality
**Budget:** 8 minutes
**Claim:** An agent that loses its pod mid-thought does not lose its work, and
does not redo what it already did.

## Before you start

```bash
kubectl get pods -n agents          # ticket-agent 1/1 Running
kubectl get pods -n prj-14713606    # the sidecars Diagrid runs for each agent
```

Have a terminal following the agent's log, and the Diagrid Console open on the
ticket-agent workflow list.

```bash
kubectl logs -n agents -l app=ticket-agent -f
kubectl port-forward -n agents svc/ticket-agent 5001:80
```

## The run

Open the ticket. The agent classifies it, looks up the order, checks the
refund policy — that tool takes ten seconds on purpose — then drafts a reply.

```bash
curl -X POST http://127.0.0.1:5001/agent/run \
  -H "Content-Type: application/json" \
  -d '{"task":"Handle ticket T-1042","session_id":"reactor-demo-1"}'
```

The log prints a line per tool:

```
TOOL classify_ticket T-1042
TOOL look_up_order T-1042
TOOL check_refund_policy T-1042 (slow)
```

## The kill

While `check_refund_policy` is running — you have ten seconds, and the line is
on screen — delete the pod.

```bash
kubectl delete pod -n agents -l app=ticket-agent --grace-period=5
```

The curl connection dies. **Say so.** `POST /agent/run` holds the connection
until the workflow finishes, so killing the pod kills the response while the
work carries on. Someone in the audience will notice; it is better coming from
you, and it is the point: the caller's connection is not the unit of
durability.

## The recovery

A replacement pod starts, waits for the workflow backend to accept runs, and
picks the run up.

```bash
kubectl get pods -n agents -w
kubectl logs -n agents -l app=ticket-agent --tail=20
```

The new pod's log shows **one** line:

```
TOOL draft_reply T-1042
```

That is the demo. The three completed tools were replayed from history, not
re-executed. The model was not asked again, the order was not looked up twice,
and the customer gets one draft.

The run shows `completed` in the Console, with every step and which pod ran it.

## If someone asks

**"Did it just start over?"** No — and the log is the evidence. A restart that
redid the work would print four tool lines on the new pod. It printed one.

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

## If it goes wrong

- **No tool lines at all:** the pod is not ready yet. `/healthz/ready` answers
  200 only once a run can be created; wait for `1/1`.
- **The run fails rather than resuming:** check the sidecar is up
  (`kubectl get pods -n prj-14713606`) before blaming the agent.
- **You killed it too late** and all four tools ran: start another ticket.
  T-1041 and T-1043 behave the same way.
