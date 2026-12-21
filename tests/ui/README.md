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
JSDOM, and sends UI requests through Flask's HTTP test client with a temporary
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
