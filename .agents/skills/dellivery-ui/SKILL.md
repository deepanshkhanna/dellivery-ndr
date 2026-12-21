---
name: dellivery-ui
description: Build or verify Dellivery operator or customer UI against the locked API, using the approved light operations design.
---

Read `docs/api.md` before changing frontend behavior. Do not edit the locked backend to match a mockup.

- Use the Intercom address-change reference for compact typography, calm white panels, and anchored case context; do not copy branding or decorative illustrations. Prefer a short queue, readable transcript, and separate evidence timeline to a chart-first screen.
- Reuse the CSS tokens in `static/style.css`. Keep one primary cobalt action; use words and icons with color, and visible focus. Check long multilingual messages, touch controls, keyboard access, narrow and wide screens, and reduced motion.
- Distinguish customer consent, unconfirmed TMS intent, and TMS acknowledgement. Never call a reschedule a delivery or an unconfirmed write a success. Show no invented metrics, timestamps, owner names, or reason codes. Respect opt-out and avoid automatic resends after an uncertain response.
- Reuse the existing same-origin API and static runtime; do not expose tokens in logs or public assets. Test with synthetic data only. Run `python -m scripts.backend_qa` and the integration checks in `tests/ui`; inspect a real browser at desktop and mobile widths where available. Report which checks actually ran.
- Do not deploy or publish unless separately requested.
