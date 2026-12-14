#!/usr/bin/env bash
# Demo 3: the run is signed, and anyone can check it without us.
#
# Run it with a workflow id, or with none to pick the most recent completed
# one:  ./scripts/demo3-audit.sh [workflow-id]
#
# The strong version of this demo uses the run from demo 1 — the one that
# survived losing its pod. "It finished after I killed it" and "here is the
# proof nothing was altered" are better together than apart.
set -euo pipefail

PROJECT="${PROJECT:-reactor-demos}"
AGENT="${AGENT:-ticket-agent}"
OUT_DIR="${OUT_DIR:-./audit}"
# The project namespace in the cluster; the sidecars live here too.
NAMESPACE="${NAMESPACE:-prj-14713606}"

WORKFLOW_ID="${1:-}"
if [[ -z "$WORKFLOW_ID" ]]; then
  WORKFLOW_ID=$(diagrid workflow list --id "$AGENT" --project "$PROJECT" -o json |
    python -c '
import json, sys
items = json.load(sys.stdin)
items = items if isinstance(items, list) else items.get("items", [])
done = [w for w in items if w.get("status", "").lower() == "completed"]
if not done:
    sys.exit("No completed run for this agent yet. Run a ticket through it first.")
# Most recent, not merely the first the API returned.
done.sort(key=lambda w: w.get("endAt") or w.get("startAt") or "", reverse=True)
print(done[0]["workflowId"])
')
fi

mkdir -p "$OUT_DIR"
echo "==> run $WORKFLOW_ID"

# 1. What the Console shows, in the terminal: the verification section.
echo
echo "--- 1. Diagrid says this run is verified ---"
# Summarised by a script, not grepped: "status" matches inside the payload,
# and the payload is tens of thousands of characters. See verify-summary.py.
diagrid workflow get "$WORKFLOW_ID" --id "$AGENT" --project "$PROJECT" -o json 2>/dev/null |
  python "$(dirname "$0")/verify-summary.py"

# 2. The receipt. --verify checks it before writing, so a bad export fails
#    here rather than in the middle of a live run.
echo
echo "--- 2. Export it as a signed archive ---"
diagrid workflow archive export "$WORKFLOW_ID" --id "$AGENT" --project "$PROJECT" \
  --verify --out "$OUT_DIR/receipt.json"

# 3. The CA bundle. Everything after this point works with no Diagrid account,
#    no network and no trust in us — which is the claim being made.
echo
echo "--- 3. Take the trust anchor ---"
diagrid workflow archive trust-anchor --project "$PROJECT" > "$OUT_DIR/trust.pem"
echo "wrote $OUT_DIR/trust.pem"

echo
echo "--- 4. Verify offline ---"
# -a and --namespace are what make this assert WHO signed it. Without them the
# signatures are checked but the output says "identity: not checked", which is
# a weaker claim than the one this demo makes out loud.
diagrid workflow archive verify "$OUT_DIR/receipt.json" --trust-anchor "$OUT_DIR/trust.pem" \
  -a "$AGENT" --namespace "$NAMESPACE"

echo
echo "--- 5. Who signed it ---"
# The SPIFFE ID names the project namespace and the agent, and the issuer is
# the Dapr sentry running in this cluster. The certificate is short-lived:
# it was valid for the run, not for the laptop showing it.
# The full SPIFFE ID embeds the Diagrid org prefix, the region and a tenant
# GUID, none of which the demo needs and all of which is readable in a
# recording. Truncate the host part and keep the tail, which is the part that
# makes the point: this run was signed by THIS agent in THIS namespace.
# Set DEMO_FULL_SPIFFE=1 if you ever need the whole thing for support.
diagrid workflow archive print-certs "$OUT_DIR/receipt.json" |
  grep -iE "spiffe|issuer|not after" | head -4 |
  if [ "${DEMO_FULL_SPIFFE:-0}" = "1" ]; then cat; else
    sed -E 's|spiffe://[^/[:space:]]*\.private\.diagrid\.io/|spiffe://.../|g'
  fi

echo
echo "Next: ./scripts/demo3-tamper.sh $OUT_DIR"
