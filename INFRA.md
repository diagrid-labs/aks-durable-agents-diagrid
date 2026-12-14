# Setting up the cloud infrastructure

Everything below creates the environment the three demos run in: an AKS
cluster, Diagrid installed into it, and the Azure services the agents use.
Start here; the demos themselves are in [docs/](docs/).

Allow about **40 minutes** the first time, most of it waiting for AKS and the
Diagrid region to come up.

## Before you start

### On Windows, read this first

The commands in this repo are written for bash. Most of them are single-line
calls to `az`, `kubectl` and `diagrid`, which behave the same in PowerShell;
where a command needs a different form, the PowerShell version is shown
beside it. Four things differ, and all four have bitten this setup:

- **`curl` is an alias for `Invoke-WebRequest`.** It does not take `-d` or
  `-X` the way you expect, and escaping JSON through `curl.exe` fails on the
  quoting. Use `Invoke-RestMethod`, shown wherever the docs post a ticket.
- **The `.sh` scripts need Git Bash, not `bash`.** On a machine with WSL,
  `bash` on PATH is `C:\Windows\system32\bash.exe`, which runs inside WSL
  where your `az`, `kubectl` and `diagrid` are not installed. Run them from a
  Git Bash prompt, or explicitly:

  ```powershell
  & "C:\Program Files\Git\bin\bash.exe" scripts/01-cluster.sh
  ```

- **The `diagrid` CLI needs `$env:HOME`.** PowerShell does not set it, and
  without it the CLI cannot find its credentials and fails with
  `missing organization id` even though you are logged in:

  ```powershell
  $env:HOME = $env:USERPROFILE
  ```

  Put that in your profile, or run it once per session before any `diagrid`
  command. It is not needed in Git Bash, which sets `HOME` itself.
- **Line continuation is a backtick,** not a backslash. The bash blocks below
  wrap with `\`; in PowerShell either join the line or use `` ` ``.

**Tools.** All of these must be on your PATH. The versions are what this was
built and run with, not floors — nothing here tests for a minimum:

| Tool | Checked with | Built with |
|------|--------------|-----------|
| Azure CLI | `az version` | 2.94.1 |
| kubectl | `kubectl version --client` | ships with the AKS install |
| Diagrid CLI | `diagrid version` | 1.149.0, logged in with `diagrid login` |
| uv | `uv --version` | 0.11.28 |

Helm is **not** needed. `diagrid region deploy` installs the chart itself —
this was deployed on a machine with helm on neither the Bash nor the
PowerShell PATH.

**Access.** Everything here was created with Owner on the resource group, not
on the subscription. The one thing that needs more is creating a role
assignment, which is why the consumer uses a SAS key — see [Known
constraints](#known-constraints-on-our-subscription).

**Entitlement.** Your Diagrid org must be able to create a self-managed
region. `diagrid region list` shows what you have today; if the deploy in step
2 is refused, that is the thing to ask about.

## What it costs

This is not a free-tier setup. Running it leaves three nodes, a Service Bus
namespace and a container registry billing by the hour, plus Azure OpenAI by
the token.

Stop the cluster when you are not using it. The Diagrid region and the project
survive a stop and come back when you start it:

```bash
az aks stop  -g rg-reactor-agents-demo -n aks-reactor-agents
az aks start -g rg-reactor-agents-demo -n aks-reactor-agents
```

When you are finished for good, see [Tearing it down](#tearing-it-down).

## What gets created

| Resource | Name | Why |
|----------|------|-----|
| Resource group | `rg-reactor-agents-demo` | everything below lives here |
| AKS cluster | `aks-reactor-agents` | 3 × `Standard_D4ads_v7`, KEDA add-on, workload identity, OIDC issuer |
| Container registry | `acrreactoragents` | attached to the cluster, so no image pull secret |
| Azure OpenAI | `aoai-reactor-agents` | one `gpt-4.1` deployment on GlobalStandard |
| Service Bus | `sb-reactor-agents` | Standard, with a `tickets` queue |
| Diagrid region | `aks-reactor` | self-managed, installed into the cluster |
| Diagrid project | `reactor-demos` | **with workflow history signing** |

Every name is an environment variable in the scripts, so
`RG=rg-mine ./scripts/01-cluster.sh` works. If you change them, change them in
`k8s/*.yaml` too — the manifests name the registry and the project's
namespace directly.

## The order, and why it is that order

```mermaid
flowchart TD
    s1["01-cluster.sh<br/>AKS, ACR, Azure OpenAI, Service Bus"]
    s2["02-region.sh<br/>Diagrid data plane into the cluster"]
    s3["03-project.sh<br/>project with history signing<br/>both agents registered"]
    sec["The five secrets<br/>in the agents namespace"]
    img["az acr build<br/>three images, one tag"]
    dep["kubectl apply, then kubectl set image"]

    s1 --> s2
    s2 --> s3
    s3 --> sec
    sec --> dep
    s1 --> img
    img --> dep
    s3 -. "agent connection tokens" .-> sec
    s1 -. "Azure OpenAI and Service Bus keys" .-> sec
```

The dotted arrows are the reason the order is not negotiable: three of the
five secrets are read out of what the earlier steps created, and the
deployments mount all five. Apply the manifests first and the pods sit in
`CreateContainerConfigError` until you catch up.

## Step 1: the Azure side

```bash
./scripts/01-cluster.sh
```

Creates the resource group, ACR, the cluster, Azure OpenAI with its model
deployment, and the Service Bus namespace, queue and two authorization rules.
It is idempotent: each step skips what already exists, so re-run it after a
failure rather than starting over.

**Two things that differ between subscriptions**, both of which will stop this
script if yours differs from ours:

- **The VM size.** `Standard_D4s_v5` is not allowed in every subscription in
  every region, and the failure arrives *after* the create is accepted, as
  `BadRequest: The VM size ... is not allowed in your subscription`. Check
  what you can use, then set `NODE_SIZE`:

  ```bash
  az vm list-skus -l eastus2 --size Standard_D4 --query "[].name" -o tsv
  ```

- **The model quota.** `gpt-4.1-mini` has no standard TPM quota in East US 2
  on our subscription — only finetune rows — which is why the demos run on
  `gpt-4.1`. Check yours before changing `DEPLOYMENT`:

  ```bash
  az cognitiveservices usage list -l eastus2 -o table | grep -i gpt
  ```

Also worth knowing: the real ceiling on cluster size is **Total Regional
vCPUs**, not the per-family quota. Ours is 65, which is about sixteen nodes at
four vCPUs each, and that — not the model's tokens — is what bounds demo 2.

```bash
az vm list-usage -l eastus2 -o tsv --query "[].[localName,currentValue,limit]"
```

**Verify before moving on:**

```bash
az aks show -g rg-reactor-agents-demo -n aks-reactor-agents --query provisioningState -o tsv   # Succeeded
az cognitiveservices account deployment list -n aoai-reactor-agents -g rg-reactor-agents-demo -o table
```

Both of these go through `az`, not `kubectl` — at this point you have a
cluster but no credentials for it, so `kubectl` is still pointing wherever it
pointed before.

### Point kubectl at the cluster

`02-region.sh` does this for you, but do it now so the checks in the rest of
this page work, and so you know the command:

```bash
az aks get-credentials -g rg-reactor-agents-demo -n aks-reactor-agents --overwrite-existing
```

That writes the cluster into `~/.kube/config` **and makes it the current
context**. `--overwrite-existing` replaces an entry of the same name rather
than erroring, which is what you want when you have recreated the cluster.

Check it landed, and that you are on it:

```bash
kubectl config current-context     # aks-reactor-agents
kubectl get nodes                  # 3 nodes, Ready
```

**This matters more than it looks.** Every `kubectl` command in this repo —
including `kubectl apply -f k8s/` and the `kubectl delete pod` that demo 1 is
built on — runs against whatever context is current. A developer machine
typically has several:

```
$ kubectl config get-contexts
CURRENT   NAME                 CLUSTER
*         aks-reactor-agents   aks-reactor-agents
          kind-kind            kind-kind
          minikube             minikube
```

If you have been working elsewhere, switch back before you run anything:

```bash
kubectl config use-context aks-reactor-agents
```

## Step 2: Diagrid into the cluster

```bash
./scripts/02-region.sh
```

This re-runs `az aks get-credentials` (harmless if you already did) and then
`diagrid region deploy`, which installs
the Diagrid data plane into the cluster: the Diagrid agent, a Dapr control
plane, the sidecars, a gateway with a managed domain and TLS, and self-hosted
PostgreSQL and Kafka. It takes a few minutes and prints a LoadBalancer address
when the gateway is up.

What you end up with is the thing the demos claim: **the data plane is on your
nodes.** Diagrid runs only the control plane that the in-cluster agent dials
out to over mTLS. Your workflow state and its signatures never leave.

**Verify:**

```bash
diagrid region list                      # aks-reactor, Self-hosted, ready
kubectl get pods -n cra-agent            # agent, gateway, management, piko
kubectl get pods -n root-dapr-system     # operator, placement, scheduler
kubectl get pods -n shared-postgresql    # where workflow state lives
```

## Step 3: the project and the agents

```bash
./scripts/03-project.sh
```

Creates the project and registers both agents.

> **Read this before you run it.** Workflow history signing is set **when a
> project is created and never afterwards.** There is no way to sign a run
> that was not signed when it happened, so a project created without
> `--enable-workflow-history-signing` cannot be used for demo 3 — the only
> fix is to delete it and start again. The script passes the flag; do not
> remove it.

**Verify the flag actually took:**

```bash
diagrid project get reactor-demos -o json | grep -i signing   # true
```

Registering each agent is also what makes it appear in the Diagrid Console
with its step graph, which demos 1 and 3 both read from.

## Step 4: secrets, then images, then deploy

Order matters: the deployments mount the secrets, so create those first or the
pods sit in `CreateContainerConfigError` until you do.

### The five secrets

Each value is read at the moment it is needed and passed straight into
`kubectl`. None of them is ever written to a file, and none belongs in this
repo.

```bash
NS=agents
RG=rg-reactor-agents-demo
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -

# 1. Azure OpenAI, shared by both agents.
kubectl create secret generic azure-openai -n "$NS" \
  --from-literal=endpoint="$(az cognitiveservices account show -n aoai-reactor-agents -g "$RG" --query properties.endpoint -o tsv)" \
  --from-literal=key="$(az cognitiveservices account keys list -n aoai-reactor-agents -g "$RG" --query key1 -o tsv)"

# 2 and 3. One connection token per agent, from its Diagrid registration.
for agent in ticket-agent report-crew; do
  kubectl create secret generic "${agent}-connection" -n "$NS" \
    --from-literal=token="$(diagrid agent get "$agent" --project reactor-demos -o json |
      python -c 'import json,sys; print(json.load(sys.stdin)["status"]["appIds"][0]["status"]["apiToken"])')"
done

# 4. The consumer's queue key: listen and send, nothing more.
kubectl create secret generic servicebus-tickets -n "$NS" \
  --from-literal=connection="$(az servicebus queue authorization-rule keys list -g "$RG" \
    --namespace-name sb-reactor-agents --queue-name tickets -n listen-send \
    --query primaryConnectionString -o tsv)"

# 5. KEDA's own key. Reading a queue's LENGTH needs Manage claims, which
#    Listen and Send do not carry — with the app's key the scaler gets a 401
#    that surfaces only as "Triggers defined in ScaledObject are not working
#    correctly" while the queue fills and nothing scales.
kubectl create secret generic servicebus-keda -n "$NS" \
  --from-literal=connection="$(az servicebus queue authorization-rule keys list -g "$RG" \
    --namespace-name sb-reactor-agents --queue-name tickets -n keda-manage \
    --query primaryConnectionString -o tsv)"
```

<details>
<summary><b>The same five secrets in PowerShell</b></summary>

Same rule: each value goes straight from `az` or `diagrid` into `kubectl`,
and is never printed or written to a file. `$env:HOME` must be set first or
the `diagrid` calls fail.

```powershell
$env:HOME = $env:USERPROFILE
$NS = "agents"
$RG = "rg-reactor-agents-demo"
kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f -

# 1. Azure OpenAI, shared by both agents.
kubectl create secret generic azure-openai -n $NS `
  --from-literal=endpoint="$(az cognitiveservices account show -n aoai-reactor-agents -g $RG --query properties.endpoint -o tsv)" `
  --from-literal=key="$(az cognitiveservices account keys list -n aoai-reactor-agents -g $RG --query key1 -o tsv)"

# 2 and 3. One connection token per agent, from its Diagrid registration.
foreach ($agent in @("ticket-agent", "report-crew")) {
  $token = (diagrid agent get $agent --project reactor-demos -o json |
    ConvertFrom-Json).status.appIds[0].status.apiToken
  kubectl create secret generic "$agent-connection" -n $NS --from-literal=token=$token
}

# 4. The consumer's queue key: listen and send, nothing more.
kubectl create secret generic servicebus-tickets -n $NS `
  --from-literal=connection="$(az servicebus queue authorization-rule keys list -g $RG --namespace-name sb-reactor-agents --queue-name tickets -n listen-send --query primaryConnectionString -o tsv)"

# 5. KEDA's own key, which needs Manage claims to read the queue's length.
kubectl create secret generic servicebus-keda -n $NS `
  --from-literal=connection="$(az servicebus queue authorization-rule keys list -g $RG --namespace-name sb-reactor-agents --queue-name tickets -n keda-manage --query primaryConnectionString -o tsv)"
```

`ConvertFrom-Json` replaces the `python -c` one-liner in the bash version —
the token stays in a variable for one statement and is never echoed.

</details>

### Build the images and deploy

Build all three with one tag and tell the deployments to use it. Do not copy a
version number out of prose — it goes stale the first time anyone rebuilds.

```bash
TAG=$(git rev-parse --short HEAD)

az acr build -r acrreactoragents --platform linux/amd64 -t "ticket-agent:$TAG"    agents/langgraph-ticket
az acr build -r acrreactoragents --platform linux/amd64 -t "report-crew:$TAG"     agents/crewai-report
az acr build -r acrreactoragents --platform linux/amd64 -t "ticket-consumer:$TAG" consumer

kubectl apply -f k8s/

REG=acrreactoragents.azurecr.io
kubectl set image -n agents deploy/ticket-agent    agent="$REG/ticket-agent:$TAG"
kubectl set image -n agents deploy/report-crew     agent="$REG/report-crew:$TAG"
kubectl set image -n agents deploy/ticket-consumer consumer="$REG/ticket-consumer:$TAG"
```

<details>
<summary><b>The same build and deploy in PowerShell</b></summary>

```powershell
$TAG = git rev-parse --short HEAD

az acr build -r acrreactoragents --platform linux/amd64 -t "ticket-agent:$TAG"    agents/langgraph-ticket
az acr build -r acrreactoragents --platform linux/amd64 -t "report-crew:$TAG"     agents/crewai-report
az acr build -r acrreactoragents --platform linux/amd64 -t "ticket-consumer:$TAG" consumer

kubectl apply -f k8s/

$REG = "acrreactoragents.azurecr.io"
kubectl set image -n agents deploy/ticket-agent    agent="$REG/ticket-agent:$TAG"
kubectl set image -n agents deploy/report-crew     agent="$REG/report-crew:$TAG"
kubectl set image -n agents deploy/ticket-consumer consumer="$REG/ticket-consumer:$TAG"
```

</details>

**Verify:**

```bash
kubectl get pods -n agents          # ticket-agent and report-crew 1/1 Running
kubectl get scaledobject -n agents  # both READY=True
```

A pod reaching `1/1` means more than it usually does here: readiness only
answers 200 once the agent has successfully created a workflow run, so a Ready
pod has proved the whole chain — app to sidecar to workflow backend. A pod
stuck at `0/1` is that chain, not the container.

## Smoke test

One ticket, end to end:

```bash
kubectl port-forward -n agents svc/ticket-agent 5001:80 &
curl -X POST http://127.0.0.1:5001/agent/run \
  -H "Content-Type: application/json" \
  -d '{"task":"Handle ticket T-1041","session_id":"smoke"}'
```

In PowerShell, `curl` is an alias for `Invoke-WebRequest` and escaping the
JSON through `curl.exe` does not survive argument parsing. Use
`Invoke-RestMethod`:

```powershell
Start-Process kubectl -ArgumentList "port-forward -n agents svc/ticket-agent 5001:80"
$body = @{ task = "Handle ticket T-1041"; session_id = "smoke" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5001/agent/run `
  -ContentType application/json -Body $body -TimeoutSec 180
```

Expect `"type":"workflow_completed"` and four `TOOL` lines in
`kubectl logs -n agents -l app=ticket-agent`.

Then go to [docs/running-the-demos.md](docs/running-the-demos.md).

## Known constraints on our subscription

Three things we hit that you may not, recorded so nobody re-diagnoses them:

- **`az role assignment create` is refused** with `MissingSubscription` in
  every form, while role assignment *reads* work. That is why the consumer
  uses a scoped SAS key rather than workload identity. The federated
  credential for `serviceaccount agents:ticket-consumer` already exists and
  `consumer/main.py` still prefers the identity path, so on a subscription
  where you can create role assignments, this is all it takes:

  ```bash
  az role assignment create --assignee <identity-client-id> \
    --role "Azure Service Bus Data Receiver" \
    --scope "$(az servicebus namespace show -g rg-reactor-agents-demo -n sb-reactor-agents --query id -o tsv)"
  ```

  Then drop `SB_CONNECTION_STRING` from the consumer's manifest and set
  `SB_NAMESPACE_FQDN` instead.

- **`Standard_D4s_v5` is not available**, so the pool runs `Standard_D4ads_v7`.
- **`gpt-4.1-mini` has no standard TPM quota** in East US 2, so the model is
  `gpt-4.1`.

## Tearing it down

```bash
# Keeps the cluster and the data; stops the compute bill.
az aks stop -g rg-reactor-agents-demo -n aks-reactor-agents

# Removes everything in Azure, including the Diagrid region's data plane.
az group delete -n rg-reactor-agents-demo --yes --no-wait
diagrid region delete aks-reactor
```

Delete the resource group only once the recordings and any exported archives
are somewhere else — the signed archives in `audit/` cannot be regenerated
after the project is gone.
