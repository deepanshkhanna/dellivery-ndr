# Railway Pro: backend staging and evaluator handoff

Use the owner's existing Railway Pro workspace. This plan is for the sandbox backend, **not** a UI launch or a public GitHub push. Neither Railway access nor a deployment result is implied by an existing subscription. The owner controls authentication, workspace selection, spend, and public exposure.

## Configure a single backend service

1. In the intended workspace, create or select a dedicated pilot project and add one **Empty Service** named `dellivery-ndr`. Do not connect a public GitHub repository yet. Use a **single region and one replica**. Turn **Settings → Deploy → Serverless** off so the background recovery and reminder workers can run when no one is using the app. [Railway services](https://docs.railway.com/services) · [Replicas](https://docs.railway.com/deployments/scaling) · [Serverless settings](https://docs.railway.com/pricing/cost-control#enabling-serverless)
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

## Deploy closed, then verify before exposing

With the **reviewed clean project directory** open, authenticate the Railway CLI yourself and `railway link` it to the exact workspace, project, environment and service. Read `railway status` before uploading. Then:

```powershell
railway up . --path-as-root --service dellivery-ndr
```

The CLI uploads local files to Railway without creating a repository or assigning a public domain. It respects `.gitignore` by default; do not override those exclusions. Do not upload the wider IndiaJob folder, pilot pack, raw transcripts, databases, customer links or any credential files. [Railway CLI link](https://docs.railway.com/cli/link) · [Local deploy command](https://docs.railway.com/cli/up)

- Check the deployment actually used the Dockerfile and passed the configured `/health` probe. If logs show SQLite cannot open the database, verify the path and the volume first. The image entrypoint prepares ownership for `/app/data` and the expected SQLite files, then runs Gunicorn as the unprivileged `pilot` user. Leave `RAILWAY_RUN_UID` unset unless a deployment investigation shows a need to change it; do not run the network-facing process as root. [Volume caveats](https://docs.railway.com/volumes/reference#caveats)
- Run the [local test suite](../README.md#tests-and-measurements) and the live-isolated sandbox smoke before sharing a URL. Neither a healthy deployment nor local sandbox results prove the deployed evaluator contract.
- **Only when ready to expose the evaluator:** set `ENABLE_EVAL_HOOKS=true`, apply the change, and use **Settings → Networking → Public Networking → Generate Domain**. Use HTTPS on the generated Railway domain (target port `8000`). This exposes the app service, including the web shell; it is a separate decision from a private backend deploy. Confirm HTTPS `/health`, unauthorized ops rejection, then both [exact eval endpoints](../README.md#exact-evaluator-contract) and one observed TMS write from an isolated test tenant. Repeat a confirmed turn and check that the timeline gains no duplicate action. Check persistence across a controlled restart before submission. [Railway domains](https://docs.railway.com/networking/domains/working-with-domains)
- **Verify the HTTPS edge with synthetic data.** Allow only the intended app hostname and the documented healthcheck hostname, via the app or edge configuration. Confirm the intended host and healthcheck work and unrecognized hosts are rejected. Check that both successful and error responses on customer and API routes retain `Cache-Control: no-store`, and that customer chat retains `Referrer-Policy: no-referrer`; do not let the edge cache those routes. Inspect accessible proxy logs, tracing, error reporting and analytics for synthetic requests to confirm bodies, authorization headers and complete customer URLs are omitted or redacted. If edge behavior cannot be verified, keep staging private. [Railway healthchecks](https://docs.railway.com/deployments/healthchecks) · [OWASP REST guidance](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html) · [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
- **Sandbox and synthetic data only.** Keep the evaluator tenant separate from the desk tenant. Customer links are bearer capabilities with no automatic expiry in this pilot; never use real customer data, even behind the ops login. Disable the eval flag and remove public networking when review is complete if no live demo is needed. A separate public GitHub handoff follows code and UI review.

**Usage:** Pro is not unlimited free usage. CPU, memory, storage and egress count toward workspace usage; confirm the current allowance and costs in the owner dashboard. For a five-day sandbox, keep one replica and one small volume, and set a workspace email alert if helpful. A shared workspace compute hard limit can take unrelated services offline, so only the workspace owner should decide whether to change it. [Plans and usage](https://docs.railway.com/pricing/plans) · [Cost controls](https://docs.railway.com/pricing/cost-control)
