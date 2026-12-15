# Durable agents on AKS, with Diagrid in the cluster

Three demos of durable AI agents on Kubernetes: an agent that survives losing
its pod, a queue that scales agents with KEDA, and a run you can prove nobody
altered.

Everything runs on your own AKS cluster. Diagrid's data plane — the agent, a
Dapr control plane, the sidecars, the gateway and the PostgreSQL holding
workflow state — runs on your nodes. Diagrid operates only the control plane
the in-cluster agent dials out to. `kubectl get pods -A` shows the lot.

```mermaid
flowchart LR
    subgraph yours["Your AKS cluster"]
        apps["Agent pods<br/>LangGraph ticket agent<br/>CrewAI report crew"]
        sidecars["Dapr sidecars<br/>one per agent"]
        dapr["Dapr control plane<br/>operator, placement, scheduler"]
        store[("PostgreSQL<br/>workflow history")]
        bus[("Kafka")]
        cra["Diagrid agent"]
    end
    ctl["Diagrid control plane<br/>operated by Diagrid"]

    apps -->|"connects out to"| sidecars
    sidecars --> dapr
    dapr --> store
    dapr --> bus
    cra -.->|"mTLS, outbound only"| ctl
```

Note which way the arrows point. The app connects **out** to its sidecar, and
the Diagrid agent dials **out** to the control plane. Nothing reaches into
your cluster, and the workflow history never leaves it — which is what makes
demo 3's signatures worth anything.

| # | Demo | What you see | Walkthrough |
|---|------|------------------------|--------|
| 1 | Kill and drain | A ticket is half-answered, the pod is deleted, another pod finishes the ticket without redoing the work | [docs/demo-1-kill-and-drain.md](docs/demo-1-kill-and-drain.md) |
| 2 | Scale with KEDA | 60 tickets land on a queue, pods multiply, the queue drains, pods go away | [docs/demo-2-scale-with-keda.md](docs/demo-2-scale-with-keda.md) |
| 3 | Audit trail | The run is exported, verified offline, then altered by one field and rejected | [docs/demo-3-audit-trail.md](docs/demo-3-audit-trail.md) |

## What the agents do

Two agents, two frameworks, one project. Both run under the `diagrid`
package's workflow runners, so every model turn and every tool call is a
workflow activity, and both appear in the Diagrid Console with their step
graphs.

The **LangGraph ticket agent** handles customer support. Give it a ticket id
and it classifies the request, looks up the order behind it, checks which
policy applies, then files a draft reply: four tools, one at a time, each
step built on the answer before it.

```bash
curl -X POST http://127.0.0.1:5001/agent/run \
  -H "Content-Type: application/json" \
  -d '{"task":"Handle ticket T-1042","session_id":"demo"}'
```

```
TOOL classify_ticket T-1042
TOOL look_up_order T-1042
TOOL check_refund_policy T-1042 (slow)
TOOL draft_reply T-1042
```

About fifteen seconds, and the response carries `"type":
"workflow_completed"` with the draft id and a sentence on what the agent
decided. Demo 2 removes the curl: tickets land on an Azure Service Bus queue,
and a consumer posts them to the agent, one in flight per replica.

**There is no support system behind this.**
`agents/langgraph-ticket/tools.py` holds three tickets — a damaged order, a
wrong size, a double charge — and every tool answer is derived from that
fixture. Two consequences, both deliberate and both load-bearing:

- **The tools are deterministic.** Called twice with the same ticket, a tool
  answers the same way. That is what makes demo 1 checkable by eye: a step
  replayed from history and a step that runs fresh agree, so anything that
  reappears in the log is work being redone.
- **`check_refund_policy` sleeps ten seconds.** It is the window you delete
  the pod in, and it is what paces demo 2 — sixty tickets at that speed fill
  the segment.

Swap the fixture for a real API and nothing else about the demos changes.

The **CrewAI report crew** is the second framework, not a third demo: a
research writer that finds sources, reads background and drafts an outline.
No demo drives it. It is deployed and registered so you can see one project
running a LangGraph graph and a CrewAI loop side by side, each with its own
step graph in the Console.

## What makes it durable

The agents are ordinary LangGraph and CrewAI. The runner is what changes:

```python
runner = DaprWorkflowGraphRunner(graph=build_graph(), name="ticket-agent")
runner.serve(port=5001)
```

Each node becomes an activity, and a finished step is written to workflow
history before the next one starts. Lose the process and a replacement replays
the history, skips what is already done, and continues from the step that was
in flight. That is demo 1, and it is the same mechanism demo 3 proves was not
tampered with.

## Build it

Setting up the cluster, Diagrid and the Azure services is its own page:
**[INFRA.md](INFRA.md)**. It covers the prerequisites, what everything costs
and how to stop it, the three setup scripts, the five secrets, and the two
subscription-level constraints that will stop you if yours differs from ours.

About forty minutes end to end, most of it waiting.

## Run a demo

Once [INFRA.md](INFRA.md) is done and the smoke test passes, start with
[docs/running-the-demos.md](docs/running-the-demos.md) — the order to run
them in, the terminal layout and the pre-flight. Each demo then has its own
page, linked in the table above: what to run, what you should see, the
questions it tends to raise, and what to do when one fails.

## Things worth knowing before you copy this

Each of these cost an hour to find.

- **Compile the graph.** `DaprWorkflowGraphRunner` accepts an uncompiled
  `StateGraph` without complaint and then runs exactly one superstep: the
  model asks for a tool, nothing executes it, and the run reports `completed`.
  It reads as success.
- **Workflow history signing is set at project creation and never after.**
  There is no way to sign a run that was not signed when it happened.
- **Readiness means "the backend accepts runs", not "the port is open".** The
  agent's HTTP port answers before Diagrid has finished wiring it up, and a
  pod that reports ready too early gets real Service traffic. See
  `agents/langgraph-ticket/readiness.py`.
- **CrewAI needs a writable `$HOME`** and `provider="litellm"` on its `LLM`,
  or it dies at import in a non-root container. `is_litellm=True` is not the
  same thing.
- **KEDA's Service Bus scaler needs `Manage` claims** to read queue length.
  A Listen+Send key gets a 401 that surfaces only as "Triggers defined in
  ScaledObject are not working correctly".
- **Scripts that reach Azure declare their own dependencies.**
  `scripts/send-tickets.py` carries a PEP 723 block, so `uv run
  scripts/send-tickets.py 60` works on a clean machine. A bare `python` fails
  with `ModuleNotFoundError: No module named 'azure'`, which is a confusing
  way to start a demo.
- **A long queue lock is a trap.** At five minutes, one crash-looping consumer
  locked an entire backlog and the queue served nothing for five minutes while
  every reading said it was full: `activeMessageCount` counts locked messages,
  and `peek` reports message state, not lock state. Short lock, renewed in the
  background.

## Repository

```
agents/langgraph-ticket/   the ticket agent: tools, readiness, app, tests
agents/crewai-report/      the report crew, same shape
consumer/                  pulls tickets off Service Bus, one per replica
k8s/                       deployments, services, KEDA ScaledObjects
scripts/                   build the environment, drive the demos
docs/                      one page per demo, plus how to run them
```

Run the tests with `uv run pytest tests/ -q` in any of the three Python
folders. They cover tool determinism, the readiness state machine, and what
the consumer does with a redelivered, failed or rate-limited ticket.
