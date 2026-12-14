#!/usr/bin/env bash
# Install Diagrid into the AKS cluster as a self-managed region.
#
# This is the evaluation path, not a production install: the chart brings its
# own PostgreSQL inside the cluster and Diagrid provisions the region's domain
# and TLS. A production deployment uses the Terraform reference architecture in
# diagridio/charts, which needs Owner on the subscription and a domain you
# delegate to Azure DNS.
#
# What this gives you is what the demo claims: the data plane — the Diagrid
# agent, a Dapr control plane, the sidecars, the gateway and the workflow state
# — runs on your nodes. Diagrid runs only the control plane the agent dials out
# to over mTLS.
set -euo pipefail

RG="${RG:-rg-reactor-agents-demo}"
CLUSTER="${CLUSTER:-aks-reactor-agents}"
REGION="${REGION:-aks-reactor}"

# Helm and kubectl are the only local prerequisites beyond the Diagrid CLI.
command -v helm >/dev/null || {
  echo "helm is not on PATH. On Windows, winget installs it under" >&2
  echo "  %LOCALAPPDATA%\\Microsoft\\WinGet\\Packages\\Helm.Helm_*\\windows-amd64" >&2
  exit 1
}

echo "==> kubeconfig for $CLUSTER"
az aks get-credentials -g "$RG" -n "$CLUSTER" --overwrite-existing

echo "==> deploying Diagrid region $REGION"
# Re-running upgrades in place, so this is safe after a failed attempt.
# To run the same thing against a local kind cluster instead — the fallback if
# AKS is unavailable — swap --context for --create-cluster.
diagrid region deploy "$REGION" --context "$CLUSTER"

echo
echo "==> what landed on the cluster"
kubectl get pods -A | grep -E "cra-agent|dapr|postgres" || true

echo
echo "Done. Next: ./scripts/03-project.sh"
