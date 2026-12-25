# Architecture, data model and trade-offs

The application is a sandbox pilot, not a production carrier system. Deployed reviewer source: d2303eb. Review URLs and deployment details are in the README and Railway runbook.

## System

~~~mermaid
flowchart LR
    TMS["TMS sandbox"] -->|"paginated NDR feed"| Adapter["TMS adapter: rate limit, retry"]
    Adapter --> Intake["Flask intake and case deduplication"]
    Intake --> DB[("SQLite WAL on persistent volume")]
    Customer["Private customer web chat"] --> Policy["Four-language conversation policy"]
    Desk["Authenticated operations console"] --> Flask["Flask API and scheduler"]
    Flask --> Policy
    Policy -->|"clarification only"| Classifier["Optional local intent classifier"]
    Policy -->|"explicit customer confirmation"| Journal["Durable write intent and stable key"]
    Journal --> Adapter
    Adapter -->|"acknowledgement or uncertainty"| Journal
    Journal --> DB
    DB --> Flask
    Flask --> Desk
    Flask --> Customer
~~~

~~~mermaid
sequenceDiagram
    participant C as Customer
    participant P as Policy
    participant J as SQLite journal
    participant T as TMS sandbox
    participant O as Ops desk
    C->>P: Request new delivery slot
    P-->>C: Show exact date and slot for confirmation
    C->>P: Confirm
    P->>J: Persist approved intent and stable key
    J->>T: Write with idempotency key
    alt Verified acknowledgement
        T-->>J: Applied
        J-->>P: Confirmed action
        P-->>C: Confirmation
        J-->>O: Record verified timeline
    else Timeout or uncertain write
        T--xJ: Response unavailable
        J-->>O: Pending or human review
        Note over J,T: Reconcile or retry only still-authorized work with the same key
    end
~~~

Evaluator supplies its own sandbox key and tenant AWB; its cases are isolated from the ops queue. Public reviewer mode mounts the same interface over a separate synthetic TMS fixture and temporary session database. It cannot call private ops or evaluator routes; reviewer session IDs are scoped to the demo. Bounded session expiry, capacity and write limits protect the shared single-service host.

## SQLite data model

~~~mermaid
erDiagram
    CASES ||--o{ EVENTS : records
    CASES ||--o{ MESSAGES : contains
    CASES ||--o{ WRITES : journals
    CASES ||--o| PENDING : holds
    CASES ||--o| CONTACT_LINKS : links
    CASES ||--o{ CONSENT_REQUESTS : receives
    CASES ||--o| RETRY_QUEUE : schedules
    CASES ||--o| RETRY_ATTEMPTS : counts
    CASES ||--o| ACTION_HOLDS : blocks
    CONTACT_LINKS }o..o| SUPPRESSIONS : logical_contact_match
    CASES {
      string id PK
      string scope
      string ndr_id
      string awb
      string status
      string owner
      blob state
      blob secret
    }
    WRITES {
      string id FK
      string turn
      integer pos
      string idem UK
      string status
    }
    MESSAGES {
      integer seq PK
      string id FK
      blob body
    }
    SUPPRESSIONS {
      string contact PK
      string at
    }
~~~

| Table | Purpose |
| --- | --- |
| cases | Unique scope + NDR ID; AWB alone is not sufficient. Status, owner, timing, counters and encrypted state and secret. |
| events / messages | Timeline and encrypted message bodies, indexed by case. Raw transcripts should not appear in operational logs. |
| writes / pending | Durable write intent and encrypted pending body. Identity: case + turn + position; idempotency key is unique. |
| contact_links / suppressions / consent_requests | Pseudonymous contact matching for STOP and cross-case suppression; staged/acknowledged opt-out work. |
| retry_queue / retry_attempts / action_holds | Durable scheduling, bounded retry tracking, and hold reasons. |

Relationships include application-level and declared schema relationships; logical contact matching is not a foreign key. Source: [app.py](../app.py).

## Frontend-only workflow layer

~~~mermaid
flowchart LR
    Slot["Four-language slot picker"] -->|"editable draft only"| Customer["Customer composer"]
    Macro["Localized operator starters"] -->|"editable draft only"| Desk["Human-owned case composer"]
    Guide["Demo-only scenario guide"] -->|"navigate to actual fixture"| Desk
    Cases["Complete synthetic case list"] -->|"local aggregation"| Mix["Exception reason / disposition worklist"]
    Mix -->|"open a matching case"| Desk
    Customer -->|"explicit Send + existing confirmation"| API["Existing Flask API and policy"]
    Desk -->|"explicit Send; ownership/STOP checks"| API
~~~

The worklist and guide appear only in the synthetic reviewer workspace and require a complete, unfiltered list from the current session. Slot dates are requestable policy dates, not carrier capacity. The operator templates insert text, never actions. No persistent data-model or consent-policy changes were necessary. The database diagram above remains unchanged.

## Decisions and trade-offs

| Decision | Benefit | Limit / rollout next step |
| --- | --- | --- |
| Deterministic confirmation and optional local classifier | Inspectable, no external model sees messages | Clarify unfamiliar or ambiguous requests; evaluate any richer model independently. |
| Persistent journal and stable idempotency key | Handles unknown outcomes and duplicate attempts | Cannot undo TMS-accepted actions; confirm vendor retention/reconciliation semantics. |
| SQLite WAL and single Railway replica | Simple durable pilot storage | No horizontal scaling; shared storage, distributed coordination and rate limits needed for production. |
| Consent-aware polling at 30 requests/minute | Bounded intake despite missing webhooks | First 2,000-case import takes roughly 68 minutes minimum; negotiate consent-bearing delta or batch lookup. |
| Simulated web chat | Reproducible isolated pilot | No real WhatsApp/voice or delivery receipts, enterprise identity/RBAC, or payment capture. |
| Separate contact, resolution and recovery-action metrics | Honest operational evidence | Actual RTO reduction, delivered reattempts and savings require matured cohorts and a control. |

See [discovery](discovery.md), [research](backend-research.md), [quality gates](quality-gates.md), [API contract](api.md) and [deployment](railway.md).
