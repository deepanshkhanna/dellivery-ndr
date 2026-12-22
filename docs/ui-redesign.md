# UI v2 / Dispatch Ledger

**Decision:** replace the entire visual frontend, not another restyle of yesterday's three-pane inbox. This branch starts with design and research. Main and the local rollback branch preserve the last runnable release. Backend policy, schemas, authentication and public routes are out of scope.

## The new desk

- **Landing:** a full-width exception ledger. Compact title and real summary counts; failure reason and shipment lead each row, followed by current state, owner and last evidenced activity. Align comparable values across rows. Use the existing filters; do not add nonfunctional controls.
- **Case:** selecting a row opens a focused case sheet, not a permanent third pane. Put customer confirmation beside the carrier-write evidence and the single valid next action. Put the full timeline behind an explicit control. Back restores queue filters, position and focus. In compact layouts, use one view at a time.
- **Customer:** a compact shipment context and a private chat, not a miniature admin console. Keep drafts separate from confirmed instructions, errors near the affected message, explicit same-message retry only when allowed. Use English, Hindi, Hinglish and Tamil without clipping or switching the user's language unexpectedly.
- **Design language:** paper-white work surface, graphite text and dividers, cobalt selection/action, amber unresolved evidence; status must also have words. Monochrome numbers with aligned digits. Generous hierarchy in the case sheet, density in the ledger. No hero banners, gradients, placeholder graphs, confetti, decorative avatars, or repeated card grids. Treat old CSS as disposable.
- **Motion:** a button becomes a genuine pending control; a painted skeleton hands off to ready content; disclosures originate at their trigger, return focus on Escape; changed digits roll only after real metric changes. Ink reveal can mark a deliberate theme switch. Never delay the backend or manufacture progress for effect. Reduced motion keeps all feedback without animation.

## Reference decisions

| Primary source | Borrow | Leave out |
| --- | --- | --- |
| [Intercom: finding and viewing tickets](https://www.intercom.com/help/en/articles/6603905-how-to-find-and-view-tickets-in-the-inbox) | A scannable work list and contextual ticket detail | Their branding and omnichannel claims |
| [Linear: annotated design refresh](https://linear.app/now/behind-the-latest-design-refresh) | Quiet chrome and consistent optical alignment | Developer issue vocabulary |
| [Delhivery: SmartNDR](https://help.delhivery.com/docs/smartndr) | Real recovery decisions lead; evidence belongs next to action | Any vendor signal absent from the locked API |
| [Carbon: data table](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/specifications) | Consistent rows, header alignment and predictable toolbar | Framework dependency or excessively dense mobile tables |

## Gates and ownership

1. **Visual review before implementation:** produce a desktop exception ledger, its selected-case state and a mobile chat frame using synthetic data. Show the same traceable example before/after TMS acknowledgement. Ask Deepu to judge the direction on these screens, not a verbal mood board.
2. **Implement after selection:** one shared tokens/interaction owner, one desk owner, one customer owner, and independent QA. Agree boundaries before editing. Replace the old frontend atomically when the new path is verified. No separate backend or parallel sources of truth.
3. **Trust checks:** contact initiated is not customer receipt. A pending write is not a failed or successful write. An acknowledged reattempt is not delivery. Show denominators, unknowns and time labels honestly. Preserve STOP and desk takeover after errors and restarts.
4. **Interaction checks:** test the published API contract against a local synthetic fixture. Use keyboard throughout (open case, Back, filter, Escape, takeover), preserve focus at responsive breakpoints, no clipped Indic text, no off-screen primary controls. Verify at 1440, 768 and 390 CSS px, both themes, plus reduced motion. Compare normal text against 4.5:1 and interactive boundaries against 3:1 where required. Do not assert conformance from a color/token test alone.
5. **Judge walkthrough:** cold open to ledger, select one failed shipment, show the customer's instruction, demonstrate a lost-response retry returning one TMS effect, and distinguish the carrier update from final delivery. Capture the rendered result and review it visually, not just via DOM tests.

## Verification and rollback

From the repo root, point PYTHON to the repository's virtual environment and run `npm test --prefix tests/ui`. For rendering checks use the installed-browser procedure in [tests/ui/README.md](../tests/ui/README.md); do not use an evaluator key or expose a customer token. Check the frozen surfaces with `git diff backend-locked-v1 -- app.py conversation.py intent_model.py tms.py requirements.txt`. No differences are expected. Do not publish, rewrite history, or remove evidence to make a failing check green.

Setup checkpoint: `3af5db6` on `main` and `backup/ui-before-redesign-20261222`; frozen backend tag `backend-locked-v1`. With a clean worktree, switch to the rollback branch to run the previous UI. The redesign branch is `redesign/ui-v2`. No changes to static presentation files or product routes at setup.

### Evidence at the design gate

Use a 1366 x 768 desktop and a 390 px handset alongside the width checks above. In five seconds an independent reviewer should be able to identify the failure, current owner, write certainty and valid next action. For motion review, capture 8-12 seconds at normal speed through a genuine local scenario; label any second recording made with deliberately delayed fixture responses. A screenshot cannot prove motion. Existing visual harness screenshots disable animations, so keep them for layout evidence, not motion evidence.

On Windows the Node-to-Python fixture bridge must agree on UTF-8. A baseline without an explicit encoding timed out in the long Tamil case; with the following settings both suites passed unchanged. Use PowerShell:

```powershell
$env:PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
npm.cmd test --prefix tests/ui
```
