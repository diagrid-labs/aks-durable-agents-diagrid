# Demo 3: the audit trail

**After Mark's slide:** Diagrid positioning
**Budget:** 4 minutes
**Claim:** You can prove what an agent did, to someone who does not trust you.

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

**Export it.** A signed archive, verified before it is written.

**Take the trust anchor.** The CA bundle for the project. From here on,
nothing needs a Diagrid account, a network connection, or any trust in us.

**Verify offline.** 45 events, 15 signatures, identity verified.

**Who signed it.** A short-lived SPIFFE certificate naming the project
namespace and the agent, issued by the Dapr sentry running in this cluster:

```
spiffe://.../ns/prj-14713606/ticket-agent
issuer: .../ns/root-dapr-system/dapr-sentry
not after: <one day later>
```

That certificate was valid for the run, not for the laptop showing it.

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
  another; do not improvise on stage.
- **Export fails:** the run is not terminal yet. Only completed, failed and
  terminated runs can be exported.
- **Never run `diagrid workflow get` bare.** It prints the entire history —
  the output field alone is tens of thousands of characters of model metadata,
  and it scrolls for a page and a half.
