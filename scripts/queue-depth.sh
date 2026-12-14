#!/usr/bin/env bash
# The number beside the pod count. Run it in its own pane during demo 2.
set -euo pipefail
while true; do
  depth=$(az servicebus queue show -g rg-reactor-agents-demo \
    --namespace-name sb-reactor-agents -n tickets \
    --query "countDetails.activeMessageCount" -o tsv)
  pods=$(kubectl get pods -n agents -l app=ticket-consumer --no-headers 2>/dev/null | grep -c Running || true)
  agents=$(kubectl get pods -n agents -l app=ticket-agent --no-headers 2>/dev/null | grep -c Running || true)
  printf "queue %-4s consumers %-3s agents %-3s\n" "$depth" "$pods" "$agents"
  sleep 3
done
