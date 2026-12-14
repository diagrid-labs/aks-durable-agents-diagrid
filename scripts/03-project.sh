#!/usr/bin/env bash
# Create the project the demos run in, and register both agents.
#
# READ THIS BEFORE RUNNING: workflow history signing can only be switched on
# when a project is created. It cannot be added later, an unsigned run can
# never be signed retroactively, and demo 3 is nothing without it. If this
# script is edited to drop the flag, the only fix is deleting the project and
# starting again.
set -euo pipefail

REGION="${REGION:-aks-reactor}"
PROJECT="${PROJECT:-reactor-demos}"
TICKET_AGENT="${TICKET_AGENT:-ticket-agent}"
REPORT_CREW="${REPORT_CREW:-report-crew}"

echo "==> project $PROJECT in region $REGION, with history signing"
diagrid project get "$PROJECT" -o json >/dev/null 2>&1 ||
  diagrid project create "$PROJECT" --region "$REGION" \
    --enable-workflow-history-signing --wait

diagrid project use "$PROJECT"

# Registering each agent is what puts it in the Diagrid Console with its step
# graph, which demos 1 and 3 both read from.
for agent in "$TICKET_AGENT" "$REPORT_CREW"; do
  echo "==> agent $agent"
  diagrid agent get "$agent" --project "$PROJECT" -o json >/dev/null 2>&1 ||
    diagrid agent create "$agent" --project "$PROJECT" --wait
done

echo
echo "==> confirm signing is really on before building anything on this project"
echo "Start one run, then:"
echo "  diagrid workflow get <workflow-id> --id $TICKET_AGENT --project $PROJECT"
echo "Expect a verification section with status: verified and a certificates[].spiffeId."
echo "If it says unsigned, the project was created without the flag — delete it and re-run."
