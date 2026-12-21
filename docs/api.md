# Backend contract for the UI and evaluator

Keep the browser and API on the same HTTPS origin. The operator token grants access to pilot transcripts; keep it out of URLs and logs. The customer URL contains a random case-scoped bearer capability. Never include that URL in telemetry, external embeds, or default screenshots. The evaluation API is off until explicitly enabled.

## Evaluator (exact paths and bodies)

| Method | Path | Body | Successful response |
| --- | --- | --- | --- |
| POST | `/api/eval/conversations` | `{"awb":"…","tms_api_key":"…"}` | `{"conversation_id":"…","messages":[{"text":"…"}]}` |
| POST | `/api/eval/conversations/{id}/messages` | `{"text":"…"}` | `{"messages":[{"text":"…"}]}` |

An empty reply array can mean a closed/suppressed case. A temporary TMS error returns 503, not a success message. Retry the same confirmation and same conversation after a temporary failure; do not generate a new consent turn. An unconfirmed write followed by a different instruction goes to desk review. Key scope comes from the sandbox tenant; one supplied key cannot enumerate another tenant’s cases.

## Customer

- `GET /chat/{token}` opens the private chat; `GET /api/customer/{token}` returns brand, language, status and chronological `messages` (`role`, `at`, `text`).
- `POST /api/customer/{token}/messages` sends `{"text":"…"}`. Poll the GET endpoint after send to recover from a missed browser response. Never display a success state just because the user's bubble was added.
- Show action confirmed only on the explicit reply. Handle terminal statuses (`resolved`, `rto`, `opted_out`, `closed`, `cancelled`) and retain access to STOP where applicable. Opt-out overrides agent/desk mode. No payment form or link creation belongs to this UI.

## Ops

Send `Authorization: Bearer <OPS_TOKEN>`. Routes return JSON; operator auth failures are 401.

| Method | Path | Inputs / meaning |
| --- | --- | --- |
| GET | `/api/ops/cases` | `status`, `reason`, `language`, `owner`, `q`, `limit` and `offset`. Returns `cases`, `total`, `has_more`. |
| GET | `/api/ops/cases/{id}` | Case fields plus transcript, event timeline and customer URL. |
| POST | `/api/ops/cases/{id}/takeover` | `{"active":true}` switches to human. `false` releases eligible cases. A hold or terminal case returns 409. |
| POST | `/api/ops/cases/{id}/messages` | `{"text":"…"}`; only for authorized operators on open human-owned cases. |
| GET | `/api/ops/cases/{id}/tms-review` | Read-only TMS shipment status, target date/slot, sanitized TMS event types/times, journal and hold metadata. Nothing on this route writes or invalidates a possible prior write. |
| POST | `/api/ops/sync` | Schedules sandbox poll; 202 means scheduled, not complete. Poll the list. |
| GET | `/api/ops/metrics` | `contacted`, `resolved`, `rescued`, `rescued_pct`, `median_minutes`. Recovery is a confirmed TMS action, not successful delivery or avoided RTO. Null median = no resolved cases. |
| GET | `/health` | No credentials; basic runtime/DB readiness check. Does not claim upstream health. |

Case fields include `id`, `awb`, `brand`, `reason`, `language`, `status`, `owner`, `payment_mode`, `created_at`, `updated_at`, `resolved_at`, and `rescued`. The original `mode` output is a compatibility alias for `owner`. Show IST timestamps locally while retaining UTC timestamps in responses. Test empty, paginated, auth error, busy upstream, human-owned, and terminal cases before styling the happy path.
