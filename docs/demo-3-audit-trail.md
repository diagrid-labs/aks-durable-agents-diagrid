# Demo 3: the audit trail

**Runs for:** about 4 minutes
**Claim:** You can prove what an agent did, to someone who does not trust you.

## Where to look

This demo lives entirely in the terminal, and that is the point: the proof has
to stand up without a console, an account, or a network connection.

| Surface | How to open it | What it tells you here |
|---------|----------------|------------------------|
| **The script's output** | `./scripts/demo3-audit.sh <workflow-id>` | all five steps below, in order, each one printing its own result |
| **Diagrid Console** | `diagrid web`, then the `reactor-demos` project and the `ticket-agent` agent | the same run, and that it is signed — useful for showing the run is real before you take it offline |
| **Nothing else** | — | no Azure portal, and after the trust anchor is downloaded, no Diagrid either |

## Before you start

Use the run from demo 1 — the one that survived losing its pod. "It finished
after I killed it" and "here is the proof nothing was altered" are much
stronger together.

```bash
./scripts/demo3-audit.sh <workflow-id>
```

With no id it picks the most recent completed run.

## What it shows

**Diagrid says it is verified.** Six lines, not the whole history:

```
  status:       completed
  verification: verified
  signed:       45 of 45 events
```

**Export it.** A signed archive, verified as it is written:

```
identity: verified
```

The file is around 200 KB for a run this size — it holds every event, not a
summary.

**Take the trust anchor.** The CA bundle for the project is written to
`audit/trust.pem` and the script confirms the path:

```
wrote ./audit/trust.pem
```

It holds two certificates — the agent's issuer chain, which step 5 shows.
From here on, nothing needs a Diagrid account, a network connection, or any
trust in us.

**Verify offline.** The archive is checked against the trust anchor alone,
with nothing contacted:

```
Archive verified
  instance:   graph-demo-1-...
  app ID:     ticket-agent
  events:     45
  signatures: 15
  identity:   verified
```

Exit code 0. Say what just happened: that command would have worked with the
network unplugged and the Diagrid account deleted.

**Watch that last line.** `identity: verified` only appears because the script
passes `-a ticket-agent --namespace prj-14713606`. Without them the signatures
are still checked, but the output reads `identity: not checked` — the archive
is proved intact without proving *who* signed it, which is a weaker claim than
this demo makes out loud. If anyone asks how you know it was this agent, that
flag pair is the answer.

**Who signed it.** A short-lived SPIFFE certificate naming the project
namespace and the agent, issued by the Dapr sentry running in this cluster:

```
  SPIFFE ID: spiffe://.../ns/prj-14713606/ticket-agent
    issuer:               O=spiffe://prj-root.trust.diagrid.io/ns/root-dapr-system/dapr-sentry
    not after:            2026-12-15T14:44:21Z
    URI SANs:             spiffe://.../ns/prj-14713606/ticket-agent
```

Read the identity right to left: `ticket-agent`, in namespace
`prj-14713606`, signed by the Dapr sentry in `root-dapr-system` — all of it
inside this cluster. The certificate expired about a day after the run, so it
was valid for the work, not for the laptop showing it.

The `spiffe://...` host is truncated by the script on purpose: in full it
carries the Diagrid org prefix and a tenant GUID, which are readable in a
recording and add nothing to the point. `DEMO_FULL_SPIFFE=1` prints the whole
thing if you ever need it.

## Then break it

```bash
./scripts/demo3-tamper.sh
```

It changes one draft id in one event — the agent's actual answer to a
customer — and verifies again:

```
Archive verification failed: signature chain verification failed:
signature 12: events digest mismatch for range [36, 39)
```

Exit code 1, and it names the block of events the broken signature covers. The
signature is over the events, not the file, so there is nowhere to hide an
edit.

## If someone asks

**"Could Diagrid forge this?"** The signing key is a short-lived SPIFFE
certificate issued inside your cluster, and the trust anchor is yours. This is
the argument for running the data plane where you are.

**"Can I turn it on for runs I already have?"** No, and this is the one thing
to get right before you build anything: signing is set when the project is
created and can never be added afterwards. An unsigned run cannot be signed
later.

**"Fifteen signatures for forty-five events?"** Signatures cover blocks of
events, chained: each signs the digest of its events together with the
previous signature's digest. Altering one event breaks its block and every
block after it.

## If it goes wrong

- **`verify-summary.py` exits non-zero:** that run is not fully verified. Pick
  another; do not improvise mid-run.
- **Export fails:** the run is not terminal yet. Only completed, failed and
  terminated runs can be exported.
- **Never run `diagrid workflow get` bare.** It prints the entire history —
  the output field alone is tens of thousands of characters of model metadata,
  and it scrolls for a page and a half.
