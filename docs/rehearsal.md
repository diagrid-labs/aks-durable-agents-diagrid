# Rehearsal and run sheet

One hour, three demos, two people. Mark presents; Marc drives the screen.

## The budget

| Segment | Minutes |
|---------|---------|
| Mark's slides to "The developer reality" | as he needs |
| **Demo 1** kill and drain | 8 |
| Mark's slides to "Open source foundation" | — |
| **Demo 2** scale with KEDA | 5 |
| Mark's slides to "Diagrid positioning" | — |
| **Demo 3** audit trail | 4 |
| Handovers, three of them | 3 |

Seventeen minutes of demo and three of handover. The rest is Mark's.

## The day before

Run every demo once, end to end, on the real cluster. Not the scripts in
isolation — the whole sequence, in order, with the slides.

```bash
kubectl get pods -A | grep -E "cra-agent|dapr|postgres"   # the data plane is up
cd agents/langgraph-ticket && uv run pytest tests/ -q     # 13 passed
cd ../crewai-report && uv run pytest tests/ -q
cd ../../consumer && uv run pytest tests/ -q              # 9 passed
```

Check the Azure OpenAI deployment still has quota, and that the Diagrid region
reads `ready`:

```bash
diagrid region list
diagrid project get reactor-demos -o json | grep -i signing
```

## Thirty minutes before

Bring the cluster to a known state. Demo 2 leaves agents scaled up and demo 1
expects one pod.

```bash
# Pause the ScaledObjects FIRST. With minReplicaCount: 1 the agent deployment
# is under an HPA whose default scale-down window is five minutes, so a bare
# `kubectl scale` is reverted within a poll and the reset you think you ran
# did not run.
kubectl annotate scaledobject ticket-agent ticket-consumer -n agents \
  autoscaling.keda.sh/paused-replicas=1 --overwrite
kubectl scale deploy ticket-agent -n agents --replicas=1
kubectl scale deploy ticket-consumer -n agents --replicas=0

# Confirm the queue is actually empty — `send-tickets.py 0` would print
# "Sent 0 tickets" without looking, and leftovers from a rehearsal would
# have consumers running before demo 2 starts.
az servicebus queue show -g rg-reactor-agents-demo --namespace-name sb-reactor-agents \
  -n tickets --query "countDetails" -o json
```

Unpause before demo 2, or nothing will scale:

```bash
kubectl annotate scaledobject ticket-agent ticket-consumer -n agents \
  autoscaling.keda.sh/paused-replicas- --overwrite
```

Warm the path: run one ticket through so the first demo is not also the first
image pull of the day.

```bash
kubectl port-forward -n agents svc/ticket-agent 5001:80 &
curl -X POST http://127.0.0.1:5001/agent/run -H "Content-Type: application/json" \
  -d '{"task":"Handle ticket T-1041","session_id":"warmup"}'
```

## Screen layout

Three terminals, large font, nothing else visible. No Claude Code, no editor,
no notifications.

1. **Logs** — `kubectl logs -n agents -l app=ticket-agent -f --max-log-requests=20`
   The flag is not optional: `kubectl logs -l` follows at most five streams by
   default and demo 2 takes this deployment to eight or more pods, so without
   it the pane dies mid-demo with a concurrency error.
2. **Commands** — where you type
3. **Pods** — `kubectl get pods -n agents -w`

Browser: the Diagrid Console on the ticket-agent workflow list, and nothing
else in the window.

## Order of the demos

Do them in slide order, but note that demo 1 produces the run demo 3 uses.
Write its workflow id somewhere you can paste from.

## What to do when something breaks

**The rule: do not debug on stage.** Each demo has a fallback that costs
thirty seconds.

| If | Then |
|----|------|
| The agent pod will not start | Show the Console: the previous run's step graph makes the same point |
| The kill does not resume | Say so, show the Console entry, move on. It is worse to retry live |
| KEDA does not scale | Show `kubectl get scaledobject` and the queue depth, describe the shape, move to demo 3 |
| The queue will not drain | A consumer crash-loop has locked it. Skip to demo 3; do not wait |
| Verification fails on the demo run | Use a different completed run; `verify-summary.py` exits non-zero so you find out before the screen does |
| Azure OpenAI returns 429 | Unlikely at 3,000k TPM, but: fewer tickets, and say the quota is deliberately small |

Recorded fallbacks live in `recordings/`. If a demo cannot be rescued in one
attempt, play the recording and keep talking.

## Lines worth having ready

- The curl connection dies when the pod is killed. Say it before anyone asks:
  the caller's connection is not the unit of durability.
- The data plane is on these nodes. `kubectl get pods -A` is the proof, and it
  is worth showing once, early.
- Signing cannot be turned on afterwards. It is the one irreversible setting
  in the whole stack.
- Nothing in demo 2 is Diagrid-specific. That is the point of the slide it
  follows.

## After the session

```bash
kubectl annotate scaledobject ticket-agent ticket-consumer -n agents \
  autoscaling.keda.sh/paused-replicas=1 --overwrite
kubectl scale deploy ticket-agent -n agents --replicas=1
az aks stop -g rg-reactor-agents-demo -n aks-reactor-agents
```

Stopping the cluster keeps the Diagrid region and the project intact; starting
it again brings the data plane back. Delete the resource group only when the
recordings are safe somewhere else.
