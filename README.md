# Durable agents on AKS, with Diagrid in the cluster

Three demos for a Microsoft Reactor session: an AI agent that survives losing
its pod, a queue that scales agents with KEDA, and a run you can prove nobody
altered.

Everything runs on your own AKS cluster. Diagrid's data plane — the agent, a
Dapr control plane, the sidecars, the gateway and the PostgreSQL holding
workflow state — runs on your nodes. Diagrid operates only the control plane
the in-cluster agent dials out to. `kubectl get pods -A` shows the lot.

| # | Demo | What the audience sees | Script |
|---|------|------------------------|--------|
| 1 | Kill and drain | A ticket is half-answered, the pod is deleted, another pod finishes the ticket without redoing the work | [docs/demo-1-kill-and-drain.md](docs/demo-1-kill-and-drain.md) |
| 2 | Scale with KEDA | 60 tickets land on a queue, pods multiply, the queue drains, pods go away | [docs/demo-2-scale-with-keda.md](docs/demo-2-scale-with-keda.md) |
| 3 | Audit trail | The run is exported, verified offline, then altered by one field and rejected | [docs/demo-3-audit-trail.md](docs/demo-3-audit-trail.md) |

Two agents, two frameworks, one project: a **LangGraph** ticket agent and a
**CrewAI** report crew. Both run under the `diagrid` package's workflow
runners, so every model turn and every tool call is a workflow activity, and
both appear in the Diagrid Console with their step graphs.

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

Three scripts, in order. They are idempotent; re-running skips what exists.

```bash
./scripts/01-cluster.sh    # AKS, ACR, Azure OpenAI, Service Bus
./scripts/02-region.sh     # install Diagrid into the cluster
./scripts/03-project.sh    # the project, with history signing, and both agents
```

Then build and deploy the agents:

```bash
az acr build -r acrreactoragents -t ticket-agent:v2 agents/langgraph-ticket
az acr build -r acrreactoragents -t report-crew:v5 agents/crewai-report
az acr build -r acrreactoragents -t ticket-consumer:v3 consumer
kubectl apply -f k8s/
```

The manifests expect three secrets in the `agents` namespace. Create them with
the values read at the moment they are needed, never written to a file:

```bash
kubectl create secret generic azure-openai -n agents \
  --from-literal=endpoint="https://aoai-reactor-agents.cognitiveservices.azure.com/" \
  --from-literal=key="$(az cognitiveservices account keys list -n aoai-reactor-agents -g rg-reactor-agents-demo --query key1 -o tsv)"

kubectl create secret generic ticket-agent-connection -n agents \
  --from-literal=token="$(diagrid agent get ticket-agent --project reactor-demos -o json | python -c 'import json,sys; print(json.load(sys.stdin)["status"]["appIds"][0]["status"]["apiToken"])')"

kubectl create secret generic servicebus-keda -n agents \
  --from-literal=connection="$(az servicebus queue authorization-rule keys list -g rg-reactor-agents-demo --namespace-name sb-reactor-agents --queue-name tickets -n keda-manage --query primaryConnectionString -o tsv)"
```

Do the same for `report-crew-connection`, and for `servicebus-tickets` — but
that one takes the **`listen-send`** rule, not `keda-manage`. The app listens
and sends; only KEDA needs Manage claims, and only to read the queue's length.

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
docs/                      one page per demo, plus the rehearsal
```

Run the tests with `uv run pytest tests/ -q` in any of the three Python
folders. They cover tool determinism, the readiness state machine, and what
the consumer does with a redelivered, failed or rate-limited ticket.
