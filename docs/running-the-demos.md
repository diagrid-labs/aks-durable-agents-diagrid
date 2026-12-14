# Running the demos

Three demos, about twenty minutes of running time if you talk through them.
They work as a sequence or on their own, with one dependency: **demo 1
produces the workflow run demo 3 inspects**, so if you only want demo 3, run
demo 1 first or point the audit script at any completed run.

| | Demo | Runs for |
|---|---|---|
| 1 | [Kill and drain](demo-1-kill-and-drain.md) | 8 min |
| 2 | [Scale with KEDA](demo-2-scale-with-keda.md) | 5 min |
| 3 | [Audit trail](demo-3-audit-trail.md) | 4 min |

[INFRA.md](../INFRA.md) builds the environment. Everything below assumes it is
up and its smoke test passed.

**On Windows**, read [the PowerShell notes in
INFRA.md](../INFRA.md#on-windows-read-this-first) first. The short version:
run `$env:HOME = $env:USERPROFILE` once per session or the `diagrid` CLI
cannot find its credentials; use `Invoke-RestMethod`, not `curl`; run the
`.sh` scripts from Git Bash, because `bash` on PATH is WSL; and continue
lines with a backtick instead of `\`.

## The day before

Run every demo once, end to end, on the real cluster — not the scripts in
isolation, the whole sequence in order. Most of what goes wrong goes wrong
once, and finding it the day before costs you nothing.

```bash
kubectl config current-context                            # aks-reactor-agents
kubectl get pods -A | grep -E "cra-agent|dapr|postgres"   # the data plane is up
cd agents/langgraph-ticket && uv run pytest tests/ -q     # 15 passed
cd ../crewai-report && uv run pytest tests/ -q            # 15 passed
cd ../../consumer && uv run pytest tests/ -q              # 9 passed
```

Check the Azure OpenAI deployment still has quota, and that the Diagrid region
reads `ready`:

```bash
diagrid region list
diagrid project get reactor-demos -o json | grep -i signing   # true
```

## Half an hour before

**Check the context first.** Everything below, and demo 1's `kubectl delete
pod`, runs against whatever context is current — and a laptop that has touched
another cluster today is pointing at it:

```bash
kubectl config current-context     # must say aks-reactor-agents
kubectl config use-context aks-reactor-agents   # if it does not
```

Bring the cluster to a known state. Demo 2 leaves the agents scaled up; demo 1
expects one pod.

```bash
# Pause each ScaledObject AT the replica count you want. The annotation pins
# the deployment there, so this replaces `kubectl scale` rather than preceding
# it -- a bare `kubectl scale` is reverted within a poll, because the agent
# deployment is under an HPA whose default scale-down window is five minutes.
#
# Note the two different values. paused-replicas pins the deployment at the
# number you give, so pausing the consumer at 1 leaves a consumer running and
# the queue is not quiet.
kubectl annotate scaledobject ticket-agent -n agents autoscaling.keda.sh/paused-replicas=1 --overwrite
kubectl annotate scaledobject ticket-consumer -n agents autoscaling.keda.sh/paused-replicas=0 --overwrite

# Confirm the queue is actually empty. `send-tickets.py 0` would print
# "Sent 0 tickets" without looking, and messages left from an earlier run
# would have consumers working before demo 2 starts.
az servicebus queue show -g rg-reactor-agents-demo --namespace-name sb-reactor-agents -n tickets --query countDetails -o json
```

Unpause before demo 2, or nothing will scale:

```bash
kubectl annotate scaledobject ticket-agent ticket-consumer -n agents autoscaling.keda.sh/paused-replicas- --overwrite
```

Warm the path, so the first demo is not also the first image pull:

```bash
kubectl port-forward -n agents svc/ticket-agent 5001:80 &
curl -X POST http://127.0.0.1:5001/agent/run -H "Content-Type: application/json" \
  -d '{"task":"Handle ticket T-1041","session_id":"warmup"}'
```

```powershell
Start-Process kubectl -ArgumentList "port-forward -n agents svc/ticket-agent 5001:80"
$body = @{ task = "Handle ticket T-1041"; session_id = "warmup" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5001/agent/run -ContentType application/json -Body $body -TimeoutSec 300
```

## Screen layout

Three terminals, large font, nothing else visible — no editor, no
notifications.

1. **Logs** — `kubectl logs -n agents -l app=ticket-agent -f --max-log-requests=20`
   The flag is not optional: `kubectl logs -l` follows at most five streams by
   default and demo 2 takes this deployment to eight or more pods, so without
   it the pane dies partway through with a concurrency error.
2. **Commands** — where you type.
3. **Pods** — `kubectl get pods -n agents -w`

In the browser, two tabs and nothing else in the window:

- **The Diagrid Console** — `diagrid web` opens it against the org you are
  logged into. Navigate to the `reactor-demos` project and the `ticket-agent`
  agent; its run list is what demos 1 and 3 refer back to.
- **The Azure portal**, on the `tickets` queue
  (`sb-reactor-agents` → Entities → Queues → tickets). Only demo 2 needs it,
  but it is the one surface that is better than the terminal, so have it ready
  rather than hunting for it mid-demo.

Every Console check in the demo pages has a CLI equivalent beside it. If the
browser is the thing that fails, you lose nothing.

Demo 1 produces the run demo 3 reads. Write its workflow id somewhere you can
paste from.

Two things about demo 1 that are easy to get wrong under pressure: kill the
pod as the `(slow)` line appears, not at the end of the ten seconds — the pod
gets five more seconds after SIGTERM and will finish the ticket if you leave
it little enough to do — and restart the port-forward afterwards, because it
dies with the pod it was bound to.

## When something breaks

**The rule: do not debug it live.** Each demo has a fallback that costs about
thirty seconds and still makes the point.

| If | Then |
|----|------|
| The agent pod will not start | Show the Console: a previous run's step graph makes the same point |
| The kill does not resume | Say so, show the Console entry, move on. Retrying live is worse |
| KEDA does not scale | Show `kubectl get scaledobject` and the queue depth, describe the shape, move to demo 3 |
| The queue will not drain | A consumer crash-loop has locked it. Skip to demo 3; do not wait it out |
| Verification fails on the run you picked | Use a different completed run. `verify-summary.py` exits non-zero, so you find out before the screen does |
| Azure OpenAI returns 429 | Unlikely at 3,000k TPM, but: send fewer tickets, and say the quota is deliberately small |

If you have recordings in `recordings/` and a demo cannot be rescued in one
attempt, play the recording and keep talking.

## Points worth having ready

- **The HTTP connection dies when the pod is killed, and the work does not.**
  Say it before anyone asks: the caller's connection is not the unit of
  durability.
- **The data plane is on these nodes.** `kubectl get pods -A` is the proof,
  and it is worth showing once, early.
- **Signing cannot be turned on afterwards.** It is the one irreversible
  setting in the stack.
- **Nothing in demo 2 is Diagrid-specific.** KEDA scales the pods; what
  Diagrid contributes is that a pod dying mid-ticket costs nothing.
- **A redelivered ticket is answered again, not resumed.** Durability is
  per run. Across a redelivery you need idempotent tools, which is why these
  tools derive every answer from fixture data.

## When you are done

```bash
kubectl annotate scaledobject ticket-agent -n agents autoscaling.keda.sh/paused-replicas=1 --overwrite
kubectl annotate scaledobject ticket-consumer -n agents autoscaling.keda.sh/paused-replicas=0 --overwrite
az aks stop -g rg-reactor-agents-demo -n aks-reactor-agents
```

Stopping the cluster keeps the Diagrid region and the project intact; starting
it brings the data plane back. See [Tearing it
down](../INFRA.md#tearing-it-down) to remove it all.
