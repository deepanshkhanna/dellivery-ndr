---
name: dellivery-backend-qa
description: Verify Dellivery NDR backend changes to API contracts, conversation decisions, TMS writes, safety, or latency. Skip UI and deployment work.
---

# Dellivery backend QA

Run from the project directory containing `app.py`, using its existing Python virtual environment. Reuse the repo's tests and scripts. Do not install third-party skills, plugins or code as part of this workflow. Do not read credential files or connect to live sandboxes, hosted services or public targets by default. Use local synthetic fixtures; external tests, staging and publication need separate authorization.

## Pick the smallest useful gate

1. **Targeted regression.** Run `python -m pytest -q` with the affected file(s): `tests/test_api_contract.py` for endpoint behavior, `tests/test_policy_invariants.py` for conversation rules, or `tests/test_resilience.py` and `tests/test_durability.py` for write recovery. For changed Python, use the configured Ruff checks if already available. Run `git diff --check`; do not auto-format unrelated files.
2. **Backend change.** Run the full `python -m pytest -q`. For a change to decision policy, multilingual handling, or the no-reply scheduler, also run `python -m scripts.eval_pack "<authorized local path to sample_conversations.jsonl>"` if the existing private pack is available. Report action and exact-field results separately. Skip the replay if there is no authorized local copy; don't download, copy into the repo, or print the pack.
3. **Latency change.** After correctness passes, run `python -m scripts.bench_backend --samples 120 --warmup 4 --concurrency 4 --ops-cases 100 --timeout 120`. Compare like-for-like runs and report p50/p95/p99 by scenario with outcome checks, sample count and artificial TMS delay. This is an in-process fixture, not a hosted latency claim.

For API changes, read [the backend contract](../../../docs/api.md). For release-risk decisions, read [the quality gates](../../../docs/quality-gates.md). Fail closed on any wrong or duplicate write, missing consent, or credential or transcript leakage. Preserve the exact evaluator shapes. Keep confirmation, current consent and stable idempotency under retries; never claim success before TMS acknowledgement. STOP takes precedence. Local intent classification may ask a clarification, not authorize or populate a write.

Report tests and scope actually run, failures/skips, and what remains unverified. Keep raw messages, credentials, private data, and customer URLs out of logs and artifacts. Do not count a successful sample replay, a mock TMS write, or a local speed run as evidence of production outcomes.
