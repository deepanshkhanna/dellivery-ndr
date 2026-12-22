---
name: dellivery-ui
description: Design or verify the replacement Dellivery recovery desk and customer chat against the locked Flask API.
---

# Dellivery UI v2

Start with [the redesign brief](../../../docs/ui-redesign.md) and [the API contract](../../../docs/api.md). The legacy templates and styles are an executable regression reference, not the layout, components, or token system for v2.

1. Design the exception ledger, focused case sheet, and mobile customer conversation from blank canvases. Use real fields and synthetic copy, not a collage of reference brands. Present the design review frames before implementing. Do not replace the running UI until Deepu has chosen the new direction.
2. Keep the same-origin HTTP contract and locked backend intact. Separate customer intent, requested action, and acknowledged TMS effect. Neither intent nor a reschedule proves receipt, payment, or delivery. Distinguish queued, unresolved, and terminal states in text.
3. Reuse accessible native semantics, keyboard focus, the local licensed font if appropriate, and real workflow checks; do not keep obsolete visual selectors just to satisfy snapshots. Rebind tests to semantic roles or stable test hooks rather than weakening their assertions. Preserve opt-out, takeover, no blind retry, and long Indic text.
4. Build movement from real UI events. Never delay a completed request for a loading effect, silently fabricate metrics, or require motion or a pointer for an action.
5. Review the actual shipped HTML through Flask in a real browser. Use local synthetic fixtures; no public links, screenshots with tokens, third-party analytics or production writes. Use the repo Playwright skill when needed, following tests/ui/README.md for the preinstalled Windows browser harness. No global tool installation, publishing, or deployment in this phase.

Read [the skills and dependency register](../../../docs/ui-skills.md) for provenance and when each resource applies. The project-local frontend-design guide assists design critique and the offline Dellivery web guidelines skill assists review. Neither changes the API, installs a runtime, or overrides the visual approval gate.
