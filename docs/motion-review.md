# Dellivery desk motion walkthrough

Use the existing local synthetic demo. Do not use an evaluator's TMS key or a real customer's link to demonstrate the UI.

1. **Pending actions:** select Sync shipments, Take over, or Send. The control visibly morphs into indeterminate progress only while the request is in flight. A fast response may be immediate. Sync acknowledges queueing, not completion, and a customer retry never claims a delivery outcome.
2. **Recovery digits:** open the `DEMO-RETRY` chat and agree to a valid delivery window. The initial synthetic lost response remains unconfirmed. Retry the same message when offered, then refresh the desk. Only genuinely changed numeric digits roll; punctuation and the accessible current value stay stable. This is a TMS acknowledgement, not a delivery receipt.
3. **Loading:** open the desk, switch cases, or open a customer link. If the browser actually painted a loading skeleton, the arriving content replaces it with a short handoff; immediate responses are not held back.
4. **Filters:** open More filters with mouse, touch or Enter. It reveals from the trigger center above or below based on available space. Escape closes it and restores trigger focus. OS reduced-motion keeps state feedback without animations.

The desk puts the failure reason first in the queue, then customer consent in the conversation, and carrier write-back/next action before shipment details. Contacted means an initial conversation message was created, not WhatsApp delivery or customer receipt. Resolved includes non-rescue closures. The recovery percentage requires an acknowledged transport action.

The installed-browser test delays only selected **real synthetic loopback** requests to inspect pending states deterministically. The app adds no demonstration latency. See `tests/ui/README.md` for the browser command.
