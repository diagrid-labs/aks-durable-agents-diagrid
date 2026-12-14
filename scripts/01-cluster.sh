#!/usr/bin/env bash
# Create the Azure side of the demo environment: AKS, a container registry,
# Azure OpenAI and a Service Bus queue. Safe to re-run; each step skips what
# already exists.
#
# Owner on the resource group is enough. The Terraform reference deployment
# needs Owner on the subscription, which is why this uses `diagrid region
# deploy` later instead — see 02-region.sh.
set -euo pipefail

RG="${RG:-rg-reactor-agents-demo}"
LOCATION="${LOCATION:-eastus2}"
CLUSTER="${CLUSTER:-aks-reactor-agents}"
ACR="${ACR:-acrreactoragents}"
AOAI="${AOAI:-aoai-reactor-agents}"
DEPLOYMENT="${DEPLOYMENT:-gpt-4.1}"
MODEL_VERSION="${MODEL_VERSION:-2025-04-14}"
# Thousands of tokens per minute.
MODEL_CAPACITY="${MODEL_CAPACITY:-3000}"
SB_NAMESPACE="${SB_NAMESPACE:-sb-reactor-agents}"
SB_QUEUE="${SB_QUEUE:-tickets}"

# Not Standard_D4s_v5: that SKU is not allowed in every subscription in
# eastus2, and the failure arrives only after the cluster create is accepted.
# Check with: az vm list-skus -l "$LOCATION" --size Standard_D4
NODE_SIZE="${NODE_SIZE:-Standard_D4ads_v7}"
# Three nodes minimum: demo 1 drains one, and the pod needs somewhere to go.
NODE_COUNT="${NODE_COUNT:-3}"

echo "==> resource group $RG"
az group create -n "$RG" -l "$LOCATION" -o none

echo "==> container registry $ACR"
az acr show -n "$ACR" -g "$RG" -o none 2>/dev/null ||
  az acr create -g "$RG" -n "$ACR" --sku Basic -l "$LOCATION" -o none

echo "==> AKS $CLUSTER ($NODE_COUNT x $NODE_SIZE)"
# Regional vCPU quota is the real ceiling, not the per-family quota: check it
# before raising NODE_COUNT, because demo 2 scales into whatever is left.
#   az vm list-usage -l "$LOCATION" -o tsv --query "[].[localName,currentValue,limit]"
az aks show -g "$RG" -n "$CLUSTER" -o none 2>/dev/null ||
  az aks create -g "$RG" -n "$CLUSTER" --location "$LOCATION" \
    --node-count "$NODE_COUNT" --node-vm-size "$NODE_SIZE" \
    --enable-keda --enable-workload-identity --enable-oidc-issuer \
    --enable-managed-identity --attach-acr "$ACR" --generate-ssh-keys -o none

echo "==> Azure OpenAI $AOAI with deployment $DEPLOYMENT"
az cognitiveservices account show -n "$AOAI" -g "$RG" -o none 2>/dev/null ||
  az cognitiveservices account create -n "$AOAI" -g "$RG" -l "$LOCATION" \
    --kind AIServices --sku S0 --custom-domain "$AOAI" --yes -o none
# gpt-4.1 rather than gpt-4.1-mini: the mini has no standard TPM quota in
# eastus2 on this subscription, only finetune rows. Check what you can deploy:
#   az cognitiveservices usage list -l "$LOCATION" -o table
az cognitiveservices account deployment show -n "$AOAI" -g "$RG" \
  --deployment-name "$DEPLOYMENT" -o none 2>/dev/null ||
  az cognitiveservices account deployment create -n "$AOAI" -g "$RG" \
    --deployment-name "$DEPLOYMENT" --model-name "$DEPLOYMENT" \
    --model-version "$MODEL_VERSION" --model-format OpenAI \
    --sku-name GlobalStandard --sku-capacity "$MODEL_CAPACITY" -o none

echo "==> Service Bus $SB_NAMESPACE queue $SB_QUEUE"
az servicebus namespace show -g "$RG" -n "$SB_NAMESPACE" -o none 2>/dev/null ||
  az servicebus namespace create -g "$RG" -n "$SB_NAMESPACE" -l "$LOCATION" --sku Standard -o none
# One minute, not five. The consumer settles a message only when its run
# finishes, so the lock must outlast a run — but it is also how long the
# backlog stays invisible after a consumer dies holding it. At PT5M one
# crash-looping consumer locked all thirty tickets and the queue served
# nothing for five minutes while still reporting every message as active.
# The consumer renews its lock in the background instead (AutoLockRenewer),
# which covers a slow run without that cost.
az servicebus queue show -g "$RG" --namespace-name "$SB_NAMESPACE" -n "$SB_QUEUE" -o none 2>/dev/null ||
  az servicebus queue create -g "$RG" --namespace-name "$SB_NAMESPACE" -n "$SB_QUEUE" \
    --max-delivery-count 10 --lock-duration PT1M -o none

# Two rules, both scoped to this one queue. The app may listen and send;
# KEDA needs Manage, because reading a queue's length needs claims that Listen
# and Send do not carry — with the app's key the scaler gets a 401 that
# surfaces only as "Triggers defined in ScaledObject are not working
# correctly" while the queue fills and nothing scales.
az servicebus queue authorization-rule show -g "$RG" --namespace-name "$SB_NAMESPACE" \
  --queue-name "$SB_QUEUE" -n listen-send -o none 2>/dev/null ||
  az servicebus queue authorization-rule create -g "$RG" --namespace-name "$SB_NAMESPACE" \
    --queue-name "$SB_QUEUE" -n listen-send --rights Listen Send -o none
az servicebus queue authorization-rule show -g "$RG" --namespace-name "$SB_NAMESPACE" \
  --queue-name "$SB_QUEUE" -n keda-manage -o none 2>/dev/null ||
  az servicebus queue authorization-rule create -g "$RG" --namespace-name "$SB_NAMESPACE" \
    --queue-name "$SB_QUEUE" -n keda-manage --rights Manage Listen Send -o none

echo
echo "Done. Next: ./scripts/02-region.sh"
echo "  cluster:  $(az aks show -g "$RG" -n "$CLUSTER" --query provisioningState -o tsv)"
echo "  registry: $(az acr show -g "$RG" -n "$ACR" --query loginServer -o tsv)"
echo "  openai:   $(az cognitiveservices account show -n "$AOAI" -g "$RG" --query properties.endpoint -o tsv)"
