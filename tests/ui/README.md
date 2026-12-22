# UI v2 verification

Run from the repository root with Python dependencies installed in the repo's virtual environment and Node 18.17 or later. Fixture dates are frozen, databases temporary and all HTTP traffic is loopback. Tests never use the user's running demo or a hosted TMS.

## Default CI gate

```powershell
$env:PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
npm.cmd ci --prefix tests/ui
npm.cmd test --prefix tests/ui
```

On Linux/macOS use `PYTHON=.venv/bin/python npm test --prefix tests/ui` after installing test dependencies. npm only supplies the development HTML parser; no new browser runtime is shipped.

- `api-v2.test.mjs` tests public request/response shapes, headers and scopes, errors, abort and no silent retry.
- `flask-v2.test.mjs` starts the actual Flask app with a fake carrier, checks the shipped HTML and linked assets, then uses the same v2 API client as the desk. It covers pagination, authentication, human takeover, a long Tamil message, operator reply, STOP, lost-after-commit, read-only review, explicit same-key retry with one carrier effect, truthful metrics, 202 sync queueing, and invalid links. This is a functional HTTP test, not a pixel test.

The retired v1 DOM tests and screenshots are reproducible at local branch `backup/ui-before-redesign-20261222`; the v2 test entry point never runs them.

## Installed-browser gate, separate from CI

Set `PYTHON` as above, `BROWSER_PATH` to an installed Chrome or Edge binary, and `PLAYWRIGHT_MODULE` to the absolute path of the locally reviewed `playwright-core` package. The harness intentionally does not download a browser. Then:

```powershell
npm.cmd run test:browser --prefix tests/ui
```

The compatibility entry `node tests/ui/visual.cjs` runs the same four suites. The desk and customer checks exercise the actual pages through a separate synthetic Flask backend. The motion check uses an isolated HTML fixture to permit deterministic placement, module timing and reduced-motion verification; it is not a promise of typical latency on Railway.

For screenshots set `SCREENSHOTS_DIR` to a private directory (desk) and `CUSTOMER_CAPTURE` to a private PNG file (mobile). Never capture a real customer or access token, or commit raw screenshots to Git. Screenshot evidence is static; rely on rendered/interaction checks or an explicitly labeled recording for motion.

The adverse desk suite covers temporary list failures, uncertain human replies, real carrier holds under desk review, lock cleanup, slow polling, and narrow layouts with enlarged text. The customer suite additionally exercises uncertain acknowledgement during takeover, a concurrent update, stale reads, and explicit new drafts. All these are synthetic; a local pass does not establish a hosted pass.
