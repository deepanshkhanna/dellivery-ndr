# Dispatch Ledger v2: local release checks

This is evidence for the Windows UI build on the redesign branch, not the public submission. The pages run against the existing Flask backend; no Railway deployment, evaluator run, real customer contact or live carrier write is implied.

| Check run | Result and boundary |
| --- | --- |
| Backend lock | No diff in app.py, conversation.py, intent_model.py, tms.py or requirements.txt against backend-locked-v1. |
| Backend QA | Ruff checks and formatting passed; 248 Python tests and 73 subtests passed against local fixtures. |
| Default UI gate | Seven Node test cases passed: six client contract cases and one multi-step real Flask HTTP workflow. Pages and assets served successfully. Takeover, Tamil text, manual replies, STOP and authentication verified. |
| Lost carrier acknowledgement | The synthetic carrier applied the first request and returned no acknowledgement. The desk did not count recovery. A read-only review made no write. Explicit retry resulted in two requests, one effect and one acknowledgement in the timeline. |
| Installed Chrome | The new desk, mobile customer and motion suites passed. Covered search/filter/Back, evidence, takeover, error, lock, four languages, retry and STOP, no horizontal overflow at tested widths, focus and reduced motion. Screenshots alone do not attest to movement. |
| Release hygiene | No tracked raw pilot ZIP/JSONL, private-key files, database or .env file found in the checked path categories. No matches for common private-key, GitHub, OpenAI and AWS secret formats in the scanned static assets, UI tests and docs. This is a limited scan, not a security certification. |

Use [the current UI gate instructions](../tests/ui/README.md). The obsolete v1 DOM harness lives in the previous Git checkpoint; it is no longer silently run against the new workbench. Tests use disposable local state independent of the operator's running demo. Hosted evaluation, persistence on restart and the public URL remain separate release work.
