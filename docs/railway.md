# Railway deployment and evaluator handoff

[Hosted desk](https://endearing-reverence-production-89b9f4af.up.railway.app/) · [Health check](https://endearing-reverence-production-89b9f4af.up.railway.app/health) · [Deployed source: `d2303eb`](https://github.com/deepanshkhanna/dellivery-ndr/commit/d2303eba8864fc0f8fd6890a6ab2160e343d1703)

The operator desk, customer web chat and evaluator API share one HTTPS origin. At handoff, `GET /health` returned HTTP 200 and `{"status":"ok"}`. The service runs one replica backed by one volume at `/app/data`, with `ENABLE_EVAL_HOOKS=true` and `ENABLE_POLLING=false`. Background imports are off; the desk can manually sync a configured sandbox tenant. A healthy process does not by itself verify a hosted conversation or TMS write. An evaluator supplies its **own sandbox key and an AWB from that tenant**, never an operator token. See the [exact requests and responses](../README.md#exact-evaluator-contract).

Reviewer release: the public root opens the isolated synthetic reviewer demo at /demo/, while /ops/ retains the private operator desk and existing token requirement. The evaluator endpoints and health path remain unchanged. Verify all three boundaries after deploying the new revision. Demo state is temporary and not the mounted production case database.

December 25 reviewer release verification: 250 local pytest tests and 73 subtests, Ruff and format checks, 7 JavaScript API/Flask integration checks, and all three GitHub Actions jobs passed. Local Chrome rendered a dark, no-login desk. The deployed public root redirected to /demo/ and loaded seven fictional cases; health, secure scoped session cookie, independent-session isolation, private ops rejection, evaluator validation, and a complete confirmed synthetic reattempt all passed (15 hosted checks). No real TMS mutation was made during these reviewer checks. [Release CI](https://github.com/deepanshkhanna/dellivery-ndr/actions/runs/51812248739).

Bonus release: UI-only localized slot picker, complete synthetic-session exception worklist, human reply drafts and guided reviewer scenarios. The backend and Docker entry point are unchanged. Prior to promotion, the exact feature branch passed 250 backend tests, 73 subtests, 16 UI/API tests, lint/format and separate local Chrome checks. Reconfirm the live root, synthetic-only controls and private/evaluator authorization boundaries after deployment. The preceding verified reviewer revision remains the rollback target.

December 25 final bonus deployment: application d2303eb on the same Railway service, volume and $10 shared compute cap. [Exact application CI](https://github.com/deepanshkhanna/dellivery-ndr/actions/runs/51816304779) passed all three jobs. 28 hosted HTTP/asset/isolation checks passed, including matching all eight modified/new UI asset SHA-256 hashes to the committed export, no unauthenticated private access, invalid evaluator input rejection, and one confirmed synthetic reattempt. Independent real Chrome smoke on the live root at 390x844 and 1440x900 exercised all four features, persisted the light preference, kept private ops locked, and observed exactly four explicitly initiated demo POSTs; no real or evaluator writes. Previous verified application 872501d remains rollback. Temporary browser closed. This documentation update does not change the deployed application.

## Configure a single backend service

1. In the intended workspace, create or select a dedicated pilot project and add one **Empty Service** for the app. The pilot uses the CLI to upload a reviewed commit, not an automatic deploy from every push. Use a **single region and one replica**. Turn **Settings → Deploy → Serverless** off so the background recovery and reminder workers can run when no one is using the app. [Railway services](https://docs.railway.com/services) · [Replicas](https://docs.railway.com/deployments/scaling) · [Serverless settings](https://docs.railway.com/pricing/cost-control#enabling-serverless)
2. Attach **one volume** to that service, mounted at `/app/data`. The SQLite database and its WAL files must live on that volume. Keep it attached across updates and expect a short restart gap during redeployments; do not scale this SQLite app to additional replicas or workers. [How to mount a volume](https://docs.railway.com/volumes) · [Volume limitations](https://docs.railway.com/volumes/reference#caveats)
3. Set the service's **HTTP healthcheck path** to `/health`. Leave custom build and start commands blank: Railway detects the repo-root Dockerfile and uses its entrypoint to start Gunicorn. Set `PORT=8000` so the listener, healthcheck and, later, the domain all use the same port. [Dockerfile build](https://docs.railway.com/builds/dockerfiles) · [Start command](https://docs.railway.com/deployments/start-command) · [Healthchecks](https://docs.railway.com/deployments/healthchecks)
4. Add the following in the service's **Variables** tab; review and apply the staged settings. Add actual secrets privately in Railway, never in Git, shell command arguments, chat, or recordings. [Railway Variables](https://docs.railway.com/variables)

| Variable | Private backend staging | Evaluator exposure |
| --- | --- | --- |
| `PORT` | `8000` | Same |
| `DATABASE_PATH` | `/app/data/pilot.sqlite3` | Same |
| `DATA_ENCRYPTION_KEY` | Fresh Fernet key for this service; keep stable across restarts | Same key for this volume |
| `OPS_TOKEN` | Fresh, random operator token | Keep private; the evaluator does not need it |
| `TMS_BASE_URL` | `https://d2fx6o52qv8n2b.cloudfront.net` | Same sandbox URL |
| `TMS_API_KEY` | Optional sandbox key for desk import; leave absent for eval-only | Keep the desk key private. Give the evaluator a separate isolated sandbox tenant and key. |
| `LOCAL_DEV` | `false` | `false` |
| `ENABLE_EVAL_HOOKS` | `false` normally; `true` for intentional contract tests | `true` only for the review window |
| `ENABLE_POLLING` | `false` by default | Leave false for eval-only; turn on for an isolated desk tenant if needed |

To generate independent secrets on Windows, run the following from the local venv. Paste each output into the corresponding Railway variable privately; do not replace the data key on an existing volume.

```powershell
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Reproduce the deployment from a reviewed commit

From the repository root in Windows PowerShell, export only objects present in the selected commit. This avoids bundling an ignored pilot pack, operator settings or a local SQLite database. The explicit Git setting also preserves LF in the Linux shell entrypoint at the original deployed revision: a Windows CRLF export of that file failed to start. Do not upload the repository's parent folder or a working-tree copy.

```powershell
$ErrorActionPreference = 'Stop'
$rev = 'd2303eba8864fc0f8fd6890a6ab2160e343d1703'  # or another reviewed commit SHA
$stage = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("ndr-release-" + [guid]::NewGuid()))
$src = New-Item -ItemType Directory -Path (Join-Path $stage.FullName 'source')
$zip = Join-Path $stage.FullName 'source.zip'
git -c core.autocrlf=false archive --format=zip -o $zip $rev
if ($LASTEXITCODE -ne 0) { throw 'Could not export the selected commit.' }
tar.exe -xf $zip -C $src.FullName
if ($LASTEXITCODE -ne 0) { throw 'Could not unpack the release.' }
if ([IO.File]::ReadAllBytes((Join-Path $src.FullName 'scripts/docker-entrypoint.sh')) -contains 13) {
  throw 'Entrypoint has CRLF. Do not deploy this export.'
}
```

To deploy, sign in with the Railway CLI, then run these commands **separately**. From the staging parent, link to the intended existing project, environment **and service**; do not create a new project. Check `railway status` before running the upload. Only the `source` child directory is sent; the ZIP and CLI link configuration are not part of it.

```powershell
Set-Location $stage.FullName
railway link
railway status
# Continue only if the displayed environment and service are correct.
railway up ./source --path-as-root
```

[Railway CLI link](https://docs.railway.com/cli/link) · [Local deploy command](https://docs.railway.com/cli/up)

## Verify the release

- Check the deployment actually used the Dockerfile and passed the configured `/health` probe. If logs show SQLite cannot open the database, verify the path and the volume first. The image entrypoint prepares ownership for `/app/data` and the expected SQLite files, then runs Gunicorn as the unprivileged `pilot` user. Leave `RAILWAY_RUN_UID` unset unless a deployment investigation shows a need to change it; do not run the network-facing process as root. [Volume caveats](https://docs.railway.com/volumes/reference#caveats)
- Run the [local test suite](../README.md#tests-and-measurements) and the live-isolated sandbox smoke before sharing a URL. Neither a healthy deployment nor local sandbox results prove the deployed evaluator contract.
- **Only when ready to expose the evaluator:** set `ENABLE_EVAL_HOOKS=true`, apply the change, and use **Settings → Networking → Public Networking → Generate Domain**. Use HTTPS on the generated Railway domain (target port `8000`). This exposes the app service, including the web shell; it is a separate decision from a private backend deploy. Confirm HTTPS `/health`, unauthorized ops rejection, then both [exact eval endpoints](../README.md#exact-evaluator-contract) and one observed TMS write from an isolated test tenant. Repeat a confirmed turn and check that the timeline gains no duplicate action. Check persistence across a controlled restart before submission. [Railway domains](https://docs.railway.com/networking/domains/working-with-domains)
- **Verify the HTTPS edge with synthetic data.** Allow only the intended app hostname and the documented healthcheck hostname, via the app or edge configuration. Confirm the intended host and healthcheck work and unrecognized hosts are rejected. Check that both successful and error responses on customer and API routes retain `Cache-Control: no-store`, and that customer chat retains `Referrer-Policy: no-referrer`; do not let the edge cache those routes. Inspect accessible proxy logs, tracing, error reporting and analytics for synthetic requests to confirm bodies, authorization headers and complete customer URLs are omitted or redacted. If edge behavior cannot be verified, keep staging private. [Railway healthchecks](https://docs.railway.com/deployments/healthchecks) · [OWASP REST guidance](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html) · [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
- **Sandbox and synthetic data only.** Keep the evaluator tenant separate from the desk tenant. Customer links are bearer capabilities with no automatic expiry in this pilot; never use real customer data, even behind the ops login. Disable the eval flag and remove public networking when review is complete if no live demo is needed. Do not commit operator credentials, customer URLs or raw pilot data.
