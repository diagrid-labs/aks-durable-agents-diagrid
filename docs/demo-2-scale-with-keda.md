# Demo 2: scale with KEDA

**Runs for:** about 5 minutes
**Claim:** Durable agents are ordinary Kubernetes workloads. They scale the
way everything else on the cluster scales.

## Where to look

This is the one demo where the Azure portal earns its place — a queue draining
is far better as a live graph than as a number in a terminal.

| Surface | How to open it | What it tells you here |
|---------|----------------|------------------------|
| **Pods** | `kubectl get pods -n agents -w` | consumer and agent replicas appearing and going away |
| **Queue depth** | `./scripts/queue-depth.sh` | the backlog, beside both pod counts, every 3 seconds |
| **Azure portal** | portal.azure.com → the `sb-reactor-agents` Service Bus namespace → **Entities → Queues → tickets** | the same backlog as a chart. The queue's Overview blade graphs incoming and outgoing messages, which reads better on a shared screen than a terminal |
| **Diagrid Console** | `diagrid web`, then `reactor-demos` → `ticket-agent` | dozens of runs starting at once, each with its own step graph. Worth a glance at the end: every one of those is checkpointed |
| **KEDA itself** | `kubectl get scaledobject -n agents` | `READY=True` on both, and `ACTIVE` flipping to `True` while the queue has work |

## Before you start

Two panes. Left: the pod count. Right: the queue depth beside it.

```bash
kubectl get pods -n agents -w
./scripts/queue-depth.sh
```

`queue-depth.sh` reprints a line every three seconds, all three numbers
together:

```
queue 0    consumers 0   agents 1
```

That line is also the "start from quiet" check: queue at 0, consumers at 0,
one agent. If it says anything else, go back to the reset in
[running-the-demos.md](running-the-demos.md) before you send anything.

Both ScaledObjects must be ready, or nothing will scale no matter how full the
queue gets:

```bash
kubectl get scaledobject -n agents
```

```
NAME              MIN   MAX   READY   ACTIVE   PAUSED
ticket-agent      1     10    True    False    False
ticket-consumer   0     20    True    False    False
```

`PAUSED` must read `False` on both. The reset in
[running-the-demos.md](running-the-demos.md) leaves them paused, so if you
ran it, unpause before sending anything:

```bash
kubectl annotate scaledobject ticket-agent ticket-consumer -n agents \
  autoscaling.keda.sh/paused-replicas- --overwrite
```

## The run

```bash
uv run scripts/send-tickets.py 60
```

Use `uv run`, not `python` — the script declares its own dependency and uv
fetches it; a bare `python` fails with `ModuleNotFoundError: No module named
'azure'`. It prints:

```
Sent 60 tickets to tickets.
```

Measured end to end with 60 tickets, sampled every 20 seconds:

| Time | Queue | Consumers | Agents |
|------|-------|-----------|--------|
| t+0s | 60 | 0 | 1 |
| t+20s | 59 | 4 | 8 |
| t+41s | 55 | 8 | 10 |
| t+61s | 31 | 20 | 10 |
| t+82s | 11 | 20 | 10 |
| t+104s | 0 | 20 | 10 |
| t+124s | 0 | 0 | 10 |
| t+266s | 0 | 0 | 10 |

Both deployments hit their ceilings — 20 consumers, 10 agents — and the queue
is empty inside two minutes.

**The interesting number is that it is not slower than thirty.** Thirty
tickets drained in about 100 seconds; sixty drained in 104. Doubling the work
did not double the time, because the scaler absorbed it: at thirty, KEDA
settled at 15 consumers and 8 agents, and at sixty it went to the ceiling of
both. What bounds this demo is `maxReplicaCount` and the node pool, not the
size of the backlog. That is worth saying out loud while the numbers move —
it is the whole argument for scaling on queue depth.

**The agents stay at 10 long after the queue is empty.** The last row is not a
mistake: `minReplicaCount: 1` means KEDA never scales this deployment to zero,
so coming back down is the HPA's job, under its default five-minute scale-down
window. The consumers, which may go to zero, were gone by t+124s. Do not wait
for the agents on screen, and do not try to `kubectl scale` them back — see
the reset in [running-the-demos.md](running-the-demos.md), which pauses the
ScaledObject first.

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
