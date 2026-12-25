# Dellivery NDR rescue desk

A failed cash-on-delivery shipment gets a private web chat in the customer's language. The recovery agent can arrange a new slot, correct an address, switch to prepaid, or record a refusal. It asks the customer to confirm before changing the shipment. Operators can inspect the conversation and timeline, take over, or hand it back.

**Architecture:** TMS polling → multilingual conversation policy → customer chat → persisted write intent → TMS acknowledgement → ops timeline. Shipment decisions and consent checks are deterministic. An optional local intent classifier can help clarify ambiguous replies; the pilot does not send customer messages to a third-party model. The web chat simulates the customer channel. It does not send a real WhatsApp message or initiate a phone call.

**Hosted sandbox:** [Open the desk](https://endearing-reverence-production-89b9f4af.up.railway.app/) · [Health](https://endearing-reverence-production-89b9f4af.up.railway.app/health). The public root opens an interactive **synthetic reviewer demo**, with dark mode by default and an optional light theme. No login is needed. The separate [private operator desk](https://endearing-reverence-production-89b9f4af.up.railway.app/ops/) requires an ops token; never share this credential publicly. Automated reviewers use the [evaluator endpoints](#exact-evaluator-contract) with their own sandbox tenant key; they do **not** need operator credentials.

**Review package:** [Submission quick start and verification map](docs/submission-checklist.md) | [AI assistance log](docs/ai-usage-log.md) | [Architecture, data model and trade-offs](docs/architecture.md).

## Reviewer and operator workflow bonuses

- **Localized delivery slot picker:** English, Hindi, Hinglish and Tamil; eligible India-time dates and morning/afternoon/evening choices fill an editable request. A choice does not send, confirm or book anything; the existing server policy remains authoritative.
- **Exception worklist:** a reason-by-current-disposition summary and case drilldown for the visitor's complete unfiltered synthetic session. Recorded recovery actions are counted separately, never as delivered parcels. The summary is hidden for incomplete or filtered pages.
- **Operator reply starters:** neutral localized drafts for an eligible human-owned case; no automatic sending or overwriting unsent text. Carrier-pending copy appears only with supporting timeline evidence. The existing ownership and STOP rules still govern Send.
- **Guided reviewer scenarios:** optional fictional reattempt, lost response and opt-out walkthroughs. Show expected behavior alongside actual current case state; never autoplay, reset, or claim success before evidence.

These additions are UI-only; existing private operator auth, synthetic session isolation, evaluator endpoints, database schema and TMS write paths are unchanged.

## Run on Windows

Use PowerShell in the project folder. Python 3.12 is recommended. The built-in development server listens only on the laptop. No virtual-environment activation or PowerShell execution-policy changes are required.

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt
& $py -m pytest -q
```

If the laptop has standard 64-bit CPython 3.14 but not 3.12, use `py -3.14 -m venv .venv` instead. If all you have is the `python` command, check `python --version` and use `python -m venv .venv`. For wheel or import errors, go back to Python 3.12 and use a different venv path (such as `.venv312`). Windows x64 dependency wheels were resolved for Python 3.14, including the Windows time-zone data; this is not an on-device runtime test. Windows runs `app.py` directly, not Gunicorn. The tests use synthetic fixtures; no TMS credentials are needed.

**Create the desk's isolated sandbox tenant and local secrets once.** The following commands keep the configuration under the current Windows user's profile, outside the repo. Do not share that file. Keep the same encryption key for the lifetime of the database, including after restarts. Do not point a second project using different keys at the same database.

```powershell
$cfgDir = Join-Path $env:LOCALAPPDATA "DelliveryNDRPilot"
$cfgFile = Join-Path $cfgDir "settings.json"
if (!(Test-Path $cfgFile)) {
  New-Item -ItemType Directory -Force $cfgDir | Out-Null
  $tenant = Invoke-RestMethod -Method Post -Uri "https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants" -ContentType "application/json" -Body '{"name":"ndr-desk-pilot"}' -ErrorAction Stop
  if (!$tenant.api_key) { throw "The sandbox did not return a tenant key." }
  $cfg = @{
    tms = $tenant.api_key
    enc = (& $py -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
    ops = (& $py -c "import secrets; print(secrets.token_urlsafe(32))")
  }
  $cfg | ConvertTo-Json | Set-Content -Encoding UTF8 $cfgFile
}
```

**Start or restart the app.** From the repo root in each new PowerShell session:

```powershell
$cfg = Get-Content -Raw (Join-Path $env:LOCALAPPDATA "DelliveryNDRPilot\settings.json") | ConvertFrom-Json
$env:TMS_API_KEY = $cfg.tms
$env:OPS_TOKEN = $cfg.ops
$env:DATA_ENCRYPTION_KEY = $cfg.enc
$env:ENABLE_EVAL_HOOKS = "true"   # turn off outside a sandbox evaluation
$env:ENABLE_POLLING = "false"     # use the desk's Sync button for an on-demand import
$env:LOCAL_DEV = "false"
$env:OPS_TOKEN | Set-Clipboard
.\.venv\Scripts\python.exe app.py
```

1. Open [the local desk](http://127.0.0.1:8000/) and paste the ops token. Treat it as a password. Clear the clipboard when finished.
2. Select **Sync shipments**. Import runs in the background; cases arrive progressively. The sandbox allows only 30 requests/minute per key, so the full backlog is not immediate.
3. Select a case and open its customer chat. Try a delivery slot valid in India today through three days ahead, excluding Sunday. Confirm it. Check the operator timeline for the TMS acknowledgement.
4. Try a **different** open case for human takeover, and another for STOP. A closed, opted-out case is not a suitable fresh demo. Defaults: one reminder after 30 minutes without a response; one hour after that reminder, an unanswered conversation goes to the desk.

## Local intent classifier

Set `INTENT_MODEL_MODE` on the app process or in the host's service variables. It is independent of the eval-hook flag:

| Mode | Effect |
| --- | --- |
| `shadow` (default) | On eligible ambiguous replies, may record an intent topic in the timeline. The reply and outcome do not change. No message text is added to the intent event. |
| `off` | Skip the classifier and its intent events; use the deterministic policy only. |
| `clarify` | On an eligible fallback, can replace the generic reply with a topic-specific question. The case state and pending actions do not change. |

The classifier runs in-process without network calls. Its output never fills a shipment field, overrides STOP, grants consent, or authorizes a TMS write.

## Exact evaluator contract

Set `ENABLE_EVAL_HOOKS=true` **on the deployment under test**. Disabled routes return 404. Supply a sandbox key in the first request, not a desk token. Use an AWB from **that same tenant's** NDR feed; the pilot pack's static IDs are not interchangeable with generated tenant IDs. Cases created by evaluation hooks are isolated from the operator queue.

```http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"<awb-from-this-tenant>","tms_api_key":"<sandbox-key>"}
```

Returns `{"conversation_id":"…","messages":[{"text":"…"}]}`.

```http
POST /api/eval/conversations/<conversation_id>/messages
Content-Type: application/json

{"text":"Tomorrow evening works"}
```

Returns `{"messages":[{"text":"…"}]}`. Send the customer's next turn to the same URL. On a successful mutation, the acknowledgement is sent **after** the TMS write. An unconfirmed upstream request returns 503; retry the turn on the same conversation rather than starting another shipment action. Terminal or suppressed replies may be an empty list.

## Tests and measurements

Run from the repository root using the same Python interpreter as the app:

| Check | Command | What it measures |
|---|---|---|
| Local regression suite | `python -m pytest -q` | Policy, TMS failure handling, and HTTP contract with fixtures. |
| Supplied conversation corpus | `python -m scripts.eval_pack "PATH/TO/sample_conversations.jsonl"` | Aggregate outcome and exact-field scores by language/action; frozen India date, simulated serviceability, no live customer contact. Keep the pilot pack outside Git. |
| Modeled unit cost | Add `--cost-per-case-inr 2 --fixed-cost-inr 100` to the corpus command | Example assumptions only. The denominator is successful recovery **actions**, not verified doorstep deliveries. |
| TMS smoke | `python -m scripts.tms_smoke --live` | Creates an isolated tenant and checks the TMS timeline after replaying the same write key. |
| Eval-to-TMS smoke | `python -m scripts.live_eval_smoke --live` | Exercises local Flask routes against a live sandbox tenant. It is not a test of a public deployment. |

## Deploy for review

This is a stateful, single-process pilot. Use a Docker-capable host with **one instance**, a durable writable volume at `/app/data`, outbound HTTPS to the sandbox, inbound HTTPS, and a health probe on `/health`. The supplied Dockerfile runs Gunicorn with one worker and multiple threads. Do not scale it horizontally without a shared durable store, distributed locks and a per-tenant rate limiter.

The following optional local Docker smoke uses the environment variables set above. Stop the local Python server first if it owns port 8000:

```powershell
docker build -t dellivery-ndr:pilot .
docker volume create dellivery-state
docker run --rm -p 127.0.0.1:8000:8000 -v dellivery-state:/app/data -e DATA_ENCRYPTION_KEY -e OPS_TOKEN -e TMS_API_KEY -e ENABLE_EVAL_HOOKS -e ENABLE_POLLING dellivery-ndr:pilot
```

The [Railway runbook](docs/railway.md) records the deployed [application revision](https://github.com/deepanshkhanna/dellivery-ndr/commit/66d3f56c75ffbe5780113f9755d8d346dd6574c6), volume settings, safe source export and release checks. The public checkout is [deepanshkhanna/dellivery-ndr](https://github.com/deepanshkhanna/dellivery-ndr). Keep the pilot archive, raw data, database, customer links and credentials outside Git.

## Where to look

- [Discovery and scope](docs/discovery.md) and [walkthrough and incident response](docs/walkthrough.md)
- `tms.py`: paginated reads, rate limit, retry/backoff, stable-key writes.
- `conversation.py`: four-language decision policy, pincode and date collection, confirmation and opt-out.
- `intent_model.py`: optional in-process intent suggestions, not a decision or write path.
- `app.py`: eval/ops/customer routes, encrypted sensitive fields, timers, ingestion and durable write journal.
- `static/`: operator console and private customer chat; `tests/`: synthetic regression checks.
- [Sandbox API contract](https://d2fx6o52qv8n2b.cloudfront.net/) and the client-supplied pilot pack (not included in this repository).

### Sandbox throughput and deployment limits

Cold import checks each shipment for an existing opt-out before opening chat. At 30 requests/minute, an entirely new 2,000-case tenant takes at least roughly 68 minutes including 40 pages, even before retries. The 30-minute outreach target is a production goal, not a sandbox claim. For production, ask the TMS team for a consent-bearing delta feed or a batch opt-out lookup; serve fresh cases ahead of replaying old ones. The app authenticates the ops API but does not implement enterprise SSO/RBAC; keep the eval hooks disabled outside the isolated pilot. Rotate pilot access and purge sandbox transcripts after judging.

## Backend verification gates

See [API contract](docs/api.md), [production research and decisions](docs/backend-research.md), and [accuracy, fallback, security and latency gates](docs/quality-gates.md). Run `python -m scripts.bench_backend --help` for the local synthetic benchmark. Do not present in-process benchmark latencies as hosted or TMS-service measurements. The interactive backend has a shared elapsed-time budget (`INTERACTIVE_TMS_BUDGET_SECONDS`, default 20); if it cannot acknowledge an operation in time, it returns an error and reconciles only durable, still-authorized writes using the same key.

### Codex backend QA skill

From the directory containing `app.py`, invoke `$dellivery-backend-qa` in Codex. The [repo-scoped skill](.agents/skills/dellivery-backend-qa/SKILL.md) routes backend changes to the existing tests, the supplied-corpus replay, or the isolated benchmark. It requires no separate skill install or remote access and does not touch the UI or deploy.

References: [Codex repo skills](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills), [pytest invocation](https://docs.pytest.org/en/stable/how-to/usage.html), [Ruff lint](https://docs.astral.sh/ruff/linter/) and [Ruff format check](https://docs.astral.sh/ruff/formatter/).

Use `python -m scripts.backend_qa` for one portable command that checks lint, formatting, and backend regressions. Append `--corpus /path/to/sample_conversations.jsonl` for an exact-match gate, or `--benchmark` for synthetic latencies. Both options run locally; the supplied corpus is not in the repo. CI runs that same default command on Linux and Windows. The project also includes the first-party [security-best-practices skill](https://github.com/openai/skills/tree/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/security-best-practices) for defensive review; no global install, extension or new account access is required.

### Open the UI with synthetic data

Run `python -m scripts.local_demo` from the project virtual environment, then open the loopback URL printed in the terminal and paste its temporary ops token. It uses an isolated temporary database and a synthetic TMS. It does not use a sandbox key, contact customers, or change any existing case. The printed examples cover date confirmation, same-key retry and STOP. Stop with Ctrl+C.

The UI uses local Inter (SIL OFL), with system fallbacks for Hindi and Tamil. Loading placeholders, button progress, anchored filters and KPI transitions reflect actual UI state and honor reduced motion. For a rendered smoke check, use `tests/ui/visual.cjs` with an installed Chrome or Edge (`BROWSER_PATH`) and a local `playwright-core` module (`PLAYWRIGHT_MODULE` if installed outside the repo). The test uses synthetic localhost cases and never downloads a browser. See [Carbon loading guidance](https://www.carbondesignsystem.com/building-blocks/core/patterns/loading), [Radix origin-aware motion](https://www.radix-ui.com/primitives/docs/components/dropdown-menu#origin-aware-animations) and [MDN View Transitions](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API/Using).
