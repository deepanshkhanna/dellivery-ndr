# Demo and handover

## Five-minute desk demo

For the no-login synthetic reviewer workspace, use the optional scenario guide to navigate to a fresh fixture and inspect its actual state. The localized slot picker and human-only reply starters populate editable drafts; only explicit Send performs a turn. The demo exception worklist is limited to this visitor's complete synthetic session.

1. **Recover a delivery.** In an isolated sandbox tenant, sync NDRs, open a “customer unreachable” case, and open its customer chat. Request a valid date and slot in the customer's language. Show the confirmation question first: no courier action should exist yet. Confirm, then inspect the timeline. The TMS acknowledgement is the release condition for the final customer reply.
2. **Prevent a bad correction.** In an address case supply a house or flat number, landmark and a malformed or unserviceable pincode. The agent asks for a correction; it does not write that address. Use a serviceable pincode, check what will be saved, then confirm.
3. **Give control back to people.** Take over another open conversation and send a desk reply. The automated policy stays quiet. Send STOP from the customer view. The customer sees one acknowledgement and neither the desk nor the agent can send a follow-up.
4. **Show the uncomfortable failure.** Run the synthetic lost-response test. In the fixture the first write succeeds at the TMS but its response is lost; an app restart followed by replay uses the original stored idempotency key. Inspect the fixture assertion: there are two outbound calls but one applied reattempt. The separate live sandbox smoke proves identical-key replay, not that the live service happened to lose a response during the demo.

## When the ops head says “you rescheduled the wrong day”

**Ops head:** “The customer asked for Tuesday. Why is the courier out on Monday?”

**FDE:** “The courier schedule is wrong. I'll have the desk isolate this case and alert dispatch now; I won't send another booking while we're unsure what the TMS accepted. Let's compare the customer's exact words, the date and slot shown for confirmation, their reply, and the timeline the courier sees.”

- If two calls used the **same** key, compare the TMS effect, not the number of attempts. If two distinct actions were applied, preserve both identifiers and stop that write path for the affected cohort.
- If the interpretation was wrong, have a human reconfirm the **absolute local date and slot** with the customer. Dispatch owns removal of a stale courier job; this pilot has no cancellation endpoint. Do not tell the customer it is fixed before dispatch and the TMS agree.
- Review other cases with the same language/date pattern. Add the actual ambiguity to the regression set without customer identifiers. Require explicit clarification on the affected pattern before re-enabling automatic changes. Record who reviewed the incident and the release check.

## Why this scope

The web chat avoids phone/WhatsApp onboarding while testing the real TMS boundary. Polling reconciles a feed that the kickoff described as occasionally missing webhooks. Structured language rules and explicit confirmations are inspectable and do not require an external model. They also have limits: unfamiliar dialects or compound requests may need a person. The pilot doesn't collect payments, promise financial concessions, or infer that a scheduled reattempt was delivered. A production rollout also needs individual operator identity and roles, data retention, a real outbound channel, delivery receipts, and a design for distributed workers.

## Week 1: how we would know this is helping

| Question | Measure and decision |
|---|---|
| Are we reaching customers sooner? | First chat created minus failed-attempt time, p50/p90 and percentage under 30 minutes; separately count delivered/read/replied once the real channel provides receipts. A web message created is not proof of contact. Investigate the oldest uncontacted backlog daily. |
| Is the desk performing better? | Track median resolution time, takeover rate and pending cases by age. Compare by brand, language and failure reason; include open cases so closing easy cases cannot hide a backlog. Four-week target: median under two hours. |
| Are parcels reaching doors? | Count delivered completed reattempts / completed reattempts, and returns / NDRs with a matured terminal outcome. Show immature cases separately. Compare with a concurrent eligible control where possible, otherwise with a matched baseline. Four-week targets: above 70% reattempt success and below 24% RTO against the 31% baseline. |
| Is the agent safe? | Daily review of ambiguous outcomes and sampled confirmations in each language. Count duplicate TMS effects, incorrect slot/address writes, post-STOP messages and improper promises. Pause the affected action on the first confirmed duplicate or post-STOP message; route the affected queue to humans. |
| Does the economics work? | Divide incremental channel, hosting, inference and desk costs by incremental delivered shipments versus control. Report separately the pilot proxy: cost per accepted reschedule/address/prepaid action. The ₹150–₹200 return freight cost is an assumption for sensitivity analysis, not booked savings. |

The ops console reports **contacted** as cases with an agent message, **resolved** as cases with a resolution timestamp (including non-rescues), and **rescued %** as accepted recovery actions divided by contacted cases. The definitive RTO and delivery metrics require downstream outcome reconciliation, not just the local timeline.
