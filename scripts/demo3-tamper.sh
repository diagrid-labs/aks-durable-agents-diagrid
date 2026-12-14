#!/usr/bin/env bash
# The other half of demo 3: change one character of the record and watch the
# proof collapse. Run ./scripts/demo3-audit.sh first.
set -euo pipefail

OUT_DIR="${1:-./audit}"

python - "$OUT_DIR" <<'PY'
import base64, json, pathlib, re, sys

out = pathlib.Path(sys.argv[1])
archive = json.loads((out / "receipt.json").read_text(encoding="utf-8"))

# Any event carrying a draft id will do. The point is that this is the agent's
# actual answer to a customer, in the record, and it is one short string.
for index, event in enumerate(archive["history"]):
    raw = base64.b64decode(event["rawBase64"])
    match = re.search(rb"DRAFT-\d{4}", raw)
    if match:
        print(f"Changing {match.group(0).decode()} to DRAFT-0000 in event {index}.")
        raw = raw[: match.start()] + b"DRAFT-0000" + raw[match.end() :]
        archive["history"][index]["rawBase64"] = base64.b64encode(raw).decode()
        break
else:
    sys.exit("No draft id in this archive — pass a run that reached draft_reply.")

(out / "tampered.json").write_text(json.dumps(archive), encoding="utf-8")
print(f"Wrote {out / 'tampered.json'}: one field different, everything else identical.")
PY

echo
echo "--- verifying the altered record ---"
# Expect: "events digest mismatch for range [N, M)" and a non-zero exit. The
# range is the block of events the broken signature covers, so the failure
# says where, not just that.
if diagrid workflow archive verify "$OUT_DIR/tampered.json" --trust-anchor "$OUT_DIR/trust.pem"; then
  echo "UNEXPECTED: the altered archive verified. Do not run this demo."
  exit 1
fi
echo
echo "Exit code 1, and it named the block. The signature covers the events, not the file."
