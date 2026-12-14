# Demo 2: scale with KEDA

**After Mark's slide:** Open source foundation
**Budget:** 5 minutes
**Claim:** Durable agents are ordinary Kubernetes workloads. They scale the
way everything else on the cluster scales.

## Before you start

Two panes. Left: the pod count. Right: the queue depth beside it.

```bash
kubectl get pods -n agents -w
./scripts/queue-depth.sh
```

Start from quiet: consumers at 0, one agent, queue empty.

## The run

```bash
python scripts/send-tickets.py 60
```

Measured with 30 tickets, the shape was:

| Time | Queue | Consumers | Agents |
|------|-------|-----------|--------|
| t+20s | 30 | 0 | 1 |
| t+40s | 29 | 4 | 4 |
| t+60s | 19 | 15 | 8 |
| t+80s | 2 | 15 | 8 |
| t+100s | 0 | 15 | 8 |
| t+120s | 0 | 0 | 8 |

**Send 60, not 30.** Thirty drains in about a hundred seconds, which is faster
than you can talk about it. Sixty gives you the two minutes the segment needs.

## What to say while it scales

Two things are scaling, and they are different. A **consumer** replica is one
ticket in flight: it holds the Service Bus lock until its run finishes, which
is what keeps the queue depth equal to the real backlog. An **agent** replica
is the worker capacity those runs execute on. Both have a ScaledObject on the
same trigger, because scaling only one moves the pod count without moving the
throughput.

Nothing here is Diagrid-specific. It is KEDA, a Service Bus queue, and a
Deployment. The durable part is what each pod is doing, not how it is scaled —
and every one of those runs is checkpointed, so a pod lost during the scale
down does not lose a ticket.

## If someone asks

**"Why not a Dapr subscription?"** Because it would drain the queue centrally
and hand messages to the app, so the depth KEDA scales on would sit near zero
whatever the backlog. The thing that scales has to be the thing that holds the
message.

**"What is the ceiling?"** Here, the node pool: three nodes, and regional vCPU
quota caps this subscription at about sixteen. Not the model — the deployment
has 3,000k TPM, far more headroom than this cluster can use.

**"What happens to a ticket if a consumer dies?"** Its lock expires and the
message comes back. The queue lock is one minute, renewed in the background
while a run is in flight, so a crash costs a minute at worst and nothing is
lost. A redelivered message is answered again from the start, not resumed: the
runner mints a new workflow id per request. Every tool answer comes from
fixture data, so the second run reaches the same draft — which is the honest
version of this answer, and the reason the tools are written that way.

## If it goes wrong

- **Pods scale but the queue does not move:** the consumers cannot reach the
  agent. `kubectl logs -n agents -l app=ticket-consumer | tail`.
- **Nothing scales at all:** KEDA cannot read the queue. Check
  `kubectl get scaledobject -n agents` for READY=False, then the operator log
  for a 401 — that means it is using a key without `Manage` claims.
- **The queue sits full and delivers nothing:** a consumer crash-loop has
  locked the backlog. Wait out the lock (a minute) or scale consumers to 0 and
  back.
