# Recovery desk UI integration test

From the repository root, activate the Python environment containing the app's
dependencies (`pip install -r requirements.txt`). Then:

```sh
cd tests/ui
npm ci
npm test
```

Requires Node 18+ and Python 3.11+. Set `PYTHON` to an interpreter path if the
activated Python isn't found as `python3` (`python` on Windows).

The tests load the actual Flask HTML routes and their linked JavaScript in
JSDOM, and send UI requests through Flask's HTTP test client with a temporary
SQLite database. Two synthetic NDRs exercise authentication, live metrics,
reason filtering, takeover, a desk reply, the customer's private chat link,
STOP during human control, the write-back timeline and desk locking. It does
not need a sandbox tenant/key, real customer data, external network calls at
test time, or a browser install. JSDOM verifies DOM actions, not rendered
pixels or device layout.

The reliability fixture additionally checks a transport write that committed
without returning an acknowledgment, explicit safe replay, a read-only
transport observation, honest empty/unknown metrics, error announcements and
long Tamil text in the two views. It verifies invalid credentials and stale
links, authenticated takeover, and STOP. Simulated acknowledgment is not
evidence of hosted latency, a live TMS effect, or delivery to a customer.

The same check exercises loading and motion semantics: disabled and accessible
progress only during a pending request, stale case responses ignored, keyboard
filter disclosure with viewport placement logic, theme preference persistence,
and KPI changes from actual fixture data with a reduced-motion fallback. Mocked
geometry and animation callbacks are not claims about rendered pixels or timing.


## Installed Chrome or Edge

This is a separate rendering check. It starts a temporary Flask fixture on loopback,
uses synthetic cases only, then stops the servers. It never contacts the real TMS.
It holds only selected browser requests to prove pending animations; production
receives no artificial delay.

From the repository root on Windows, using an installed Chrome executable:

```powershell
$env:PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
$env:BROWSER_PATH = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = '1'
$pw = Join-Path $env:TEMP 'dellivery-playwright-check'
npm.cmd install --prefix $pw --ignore-scripts --no-save --no-package-lock playwright-core@1.58.2
$env:PLAYWRIGHT_MODULE = Join-Path $pw 'node_modules\playwright-core'
node tests/ui/visual.cjs
```

Set `SCREENSHOTS_DIR` to a private directory if you want the synthetic light desk,
dark desk, and mobile chat captures. A pass checks both filter placements,
per-digit motion, skeleton handoffs, reduced motion, genuine progress controls,
and the guarded one-write replay. It is not a production performance benchmark.
