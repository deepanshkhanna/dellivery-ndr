# Quality gates: accuracy, fallbacks, speed, security

Prioritize wrong-write prevention above automation rate. No finite suite establishes that a service cannot break. An unknown or ambiguous case should fail safely and leave enough evidence to recover.

| Gate | Test design | Pass condition |
| --- | --- | --- |
| Accuracy | Score the supplied 300 as visible regression, then run original contrastive cases by language, action and negation. Score end effects, exact slot/date/PIN and false writes separately from action coverage. | No false write in the independent safety set; no regression on supplied cases; report abstention/handoff instead of counting them as automatic resolution. |
| Fallbacks | Test ambiguous intent, unsupported requests, TMS 429/500, commit-before-disconnect, process restart, concurrent duplicate, correction and STOP during retry, and expired slots. | First clarify, use the same idempotency key for still-valid approved work, then hold for human readback if retries are exhausted or consent changes. Nothing says “confirmed” before the TMS acknowledges it. |
| Speed | Measure p50/p95/p99 for local no-write turns and independently timed real TMS writes, warm and concurrent. Record p50/p95/p99 by route and language, not one blended number. Track timeout and error rates, queue age, and successful/exact outcomes on the same workload. | Starting targets, not claims: healthy hosted no-write p95 under 1s; healthy confirmed-write p95 under 5s; report a separate slow-upstream case. Foreground reads, locks and retries aim to share a 20-second budget; background reconciliation does not extend the HTTP request. Python HTTP transport uses operation/socket timeouts, not a guaranteed wall-clock cancellation. |
| Security and privacy | Use our own local test fixtures only: verify role and tenant boundaries, unsupported inputs, encryption, generic errors, suppression across cases, and no credentials/message text in logs. | No cross-tenant/role leakage or raw context in logs; disabled eval hooks are not reachable; OPS access restricted; opt-out persisted before later outbound retries. No automatic inference can authorize a mutation. |

## Release evidence to preserve

- Record dependency/runtime versions, commit, fixture origin, language counts, and exact commands.
- Separate local benchmarks, supplied-set accuracy, independent fixture invariants, isolated vendor-integration smoke, and hosted measurements. None is a proxy for actual delivery or reduced RTO.
- Retain known limitations: 30 requests/minute per key; cold-start consent hydration cannot meet the 30-minute pilot target at full backlog; single-process locking; in-flight actions already accepted by TMS cannot be reversed by STOP; unknown external retry TTL; users cannot complete an actual payment in this chat.
- Do not expose sandbox keys, customer URLs, transcripts, or raw fixtures in a public build. Enforce the TLS/retention/logging controls on the host, in addition to app checks.
- Treat local Flask, shell and container-config checks as evidence about the code path only. A hosted release still needs a healthy image start, writable persistent-volume restart, verified HTTPS and hostname allowlist, preserved no-store/referrer headers, and redacted logs and traces. Measure real upstream and hosted latency percentiles separately before selecting production timeouts. Use separate sandbox tenants for evaluator and desk traffic; never use real customer data with non-expiring pilot chat URLs. See the [Railway release checks](railway.md).
- Use [OWASP ASVS](https://asvs.owasp.org/) to frame security verification, [Google SRE testing for reliability](https://sre.google/sre-book/testing-reliability/) to separate evidence by test layer, and [AWS timeout and retry guidance](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/) to plan bounded retries and hosted measurements. These references are not a claim of standards compliance or production readiness.

## Reviewer bonus release gates

- No change to the evaluator API, carrier writes, private ops auth, session limits, persisted schema or production dependencies.
- Check all four localized slot/period choices, dates around IST midnight and Sunday, no write on draft selection, and backend confirmation.
- Reconcile reason/disposition totals only for the complete synthetic session; no claims about fleet performance or delivered parcels.
- Verify human-only reply draft insertion, no overwrite of typed text, no promise before TMS evidence, STOP/closed/ownership changes, and explicit Send.
- Guided reviewer navigation is read-only until the reviewer explicitly acts; test actual fixture IDs, closure and stale/filtered state.
- Rollback target: verified reviewer app 872501d. Promote only after combined local checks, CI, and live synthetic/authorization verification.
