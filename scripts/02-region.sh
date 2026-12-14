#!/usr/bin/env bash
# Install Diagrid into the AKS cluster as a self-managed region.
#
# This is the evaluation path, not a production install: the chart brings its
# own PostgreSQL inside the cluster and Diagrid provisions the region's domain
# and TLS. Check Diagrid's own docs before standing this up for real -- a
# production install has different requirements, and nothing here was tested
# against them.
#
# What this gives you is what the demo claims: the data plane — the Diagrid
# agent, a Dapr control plane, the sidecars, the gateway and the workflow state
# — runs on your nodes. Diagrid runs only the control plane the agent dials out
# to over mTLS.
set -euo pipefail

RG="${RG:-rg-reactor-agents-demo}"
CLUSTER="${CLUSTER:-aks-reactor-agents}"
REGION="${REGION:-aks-reactor}"

# kubectl and the Diagrid CLI are the prerequisites. This deliberately does
# NOT gate on helm: the region was deployed on a machine with helm on neither
# PATH, so `diagrid region deploy` does not need it on yours either. If a
# future CLI version does, it will say so itself -- better than a gate here
# that stops a setup which would have worked.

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
