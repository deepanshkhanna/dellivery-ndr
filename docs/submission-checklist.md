# Submission and reviewer quick start

- [Public source](https://github.com/deepanshkhanna/dellivery-ndr)
- [Live desk](https://endearing-reverence-production-89b9f4af.up.railway.app/)
- [Live health](https://endearing-reverence-production-89b9f4af.up.railway.app/health)
- [GitHub Actions](https://github.com/deepanshkhanna/dellivery-ndr/actions)
- [AI assistance log](ai-usage-log.md), [architecture/data model/trade-offs](architecture.md), [walkthrough](walkthrough.md)

The public live URL opens a no-login interactive reviewer demo. Each visitor gets isolated fictional shipments and can inspect or exercise the workflows without changing the live TMS. Dark mode starts by default; light mode remains available and the selected theme is remembered. The private ops desk remains token-protected. Automated evaluators use their own isolated sandbox tenant key and that tenant's AWB, at the original evaluator endpoints.

Release checked December 25: bonus application d2303eb, all three [CI jobs](https://github.com/deepanshkhanna/dellivery-ndr/actions/runs/51816304779) passed, 28 hosted HTTP/asset/isolation checks passed and all four workflows passed independent live Chrome validation. See [deployment record](railway.md).

## Offline setup and example

From a fresh repo checkout on Windows with Python 3.12:

~~~powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt
& $py -m pytest -q
& $py -m scripts.local_demo
~~~

The demo prints a loopback address, temporary ops token and date-aware example prompts. It uses an isolated temporary database and synthetic TMS; no sandbox credential or real customer data is required. Stop with Ctrl+C. For live sandbox configuration and evaluator requests, see the [README](../README.md) and [Railway runbook](railway.md).

## Verification map

| Feature | Evidence / how to verify |
| --- | --- |
| Discovery, scope, targets | [Discovery note](discovery.md); client baselines and pilot targets are not measurements. |
| TMS pagination, rate limits, retry | tests/test_tms.py, tests/test_resilience.py, tests/test_interactive_budget.py. |
| Four-language recovery, confirmation | tests/test_conversation.py, tests/test_policy_invariants.py, tests/test_eval_pack.py. Fresh synthetic case; choose valid date and slot; confirm after verifying displayed values. |
| Exact evaluator APIs and acknowledgement | tests/test_api_contract.py, tests/test_release_tms.py; [request examples](../README.md#exact-evaluator-contract). |
| Durable restart and retry | tests/test_durability.py, tests/test_release_state.py; synthetic commit-before-response-loss fixture, same key, one applied action. |
| Ops list, filters, chat, handoff, metrics | tests/ui/README.md; GitHub Actions runs integrated API/Flask checks; real Chrome checks were run separately. |
| Safety, consent, STOP, privacy | tests/test_release_privacy.py, tests/test_release_policy.py, tests/test_policy_invariants.py. |
| Optional classifier | tests/test_intent_model.py; no classifier-based shipment mutation. |

Run the base CI checks with python -m scripts.backend_qa. Supplied-corpus replay is documented in the README; retain the pilot archive outside Git. Use live isolated sandbox smoke only with known sandbox data; do not infer organizer results or actual deliveries from local tests.

## Bonus feature checks

| Feature | Verification |
| --- | --- |
| Localized slot picker | tests/ui/slot-picker.test.mjs; actual Chrome checked four languages, keyboard and narrow viewport; 12 locale/slot parser combinations, Sunday and IST midnight boundaries, zero writes on selection. |
| Exception worklist | tests/ui/worklist.test.mjs; seven-case scoped count, filters/incomplete pages, unknown reasons, no false delivery claim, confirmed synthetic action updates count, private desk hidden. |
| Operator draft starters | tests/ui/reply-starters.test.mjs; four-language drafts, preserve unsent text, zero POST on insertion, explicit Send, STOP/closed/ownership/uncertain guard, carrier evidence. |
| Guided scenarios | tests/ui/guides.test.mjs; exact fictional cases, closed/stale/filtered guards, three actual Chrome navigation paths, no automatic send or reset. |

Combined local verification: 250 backend tests and 73 subtests, 16 UI/API tests (including Flask integration), lint and formatting passed. Each bonus also had isolated Chrome functional checks. No extra dependency, database migration, or live TMS call is required.

## Manual walkthrough

1. Show the ops desk and a fresh synthetic reattempt case. On Dec 25-27 IST, Monday Dec 28 evening is a valid example; Sunday is intentionally rejected.
2. Show exact customer confirmation before any write; then confirm and inspect the verified TMS timeline.
3. Explain the synthetic lost-response/restart fixture: two calls, one applied reattempt. Separate live sandbox smoke verifies repeat-key deduplication, not a live lost response.
4. Show human takeover and STOP on fresh synthetic cases. Explain limits and safeguards.
5. Explain actual AI assistance candidly using the [retrospective log](ai-usage-log.md).

Submission and personal walkthrough follow the [official rules](https://acciojob.com/aiopen/rules).
