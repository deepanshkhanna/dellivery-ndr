# AI assistance and verification log

Retrospective disclosure for India AI Open Round 2, compiled from recorded work, decisions and Git history. This is not a verbatim prompt transcript or a claim that every step was manually performed. ChatGPT/Codex assisted extensively in implementation, review, testing, documentation and deployment.

| Date / evidence | AI assistance | Human direction and verification evidence |
| --- | --- | --- |
| Dec 21; 519f40a, 94883e8, 998002e, 46da978 | Interpreted the brief; assisted TMS adapter, conversation policy, write journal, test fixtures and backend QA tooling. | Entrant prioritized accuracy, fallbacks, speed and security and requested adversarial/failure tests and backend-first work. Automated tests and isolated sandbox checks were used to check the implementation. |
| Dec 22; 045504a, 3af5db6, e04cfa1, b1edbbb | Researched operational support interfaces and accessibility and assisted the replacement UI, Dispatch Ledger. | Entrant rejected the generic wrapper look and requested an operational SaaS interface; approved the new direction. Browser checks validate real interactions, not static screenshots. |
| Dec 22; 8944e5e through 49b74c9 | Assisted v2 HTTP contract, motion, customer chat, desk workflows and integration tests. | Requirements included explicit customer consent, visible TMS evidence and working controls. Flask and rendered workflow checks were added. |
| Dec 22; fdec84d, 0997f35, 2eb5797, 66d3f56 | Investigated duplicate/ambiguous sends, uncertain writes and UI state transitions; assisted fixes and adversarial regression coverage. | Release checks cover one-effect retries, consent boundaries and rendered UI. See [CI](https://github.com/deepanshkhanna/dellivery-ndr/actions) and [walkthrough](walkthrough.md). |
| Dec 22; 888d171 | Assisted Railway deployment; diagnosed CRLF startup failure; documented portable source export and review endpoint. | Entrant requested hosting without additional out-of-pocket spend. Deployment health and isolated sandbox behavior were checked separately. |
| Dec 25; 872501d | Assisted the retrospective AI log, system and data-model diagrams, verification map, and isolated public reviewer mode. | Entrant requested frictionless reviewer access, no front login, a dark default with a persistent light option, and a GitHub push from the existing account. Private ops and the evaluator contract remain separate; synthetic demo actions cannot change carrier records. 250 local tests, three CI jobs and 15 hosted checks passed. |
| Dec 25; sequential bonus development | Six-specialist AI council research and adversarial trade-off review, followed by four sequential GPT-6.2 Astra Extra High-assisted UI implementations and regression checks. | Entrant approved the slot picker, exception worklist, operator reply starters and guided reviewer scenarios; required one-by-one implementation and local verification before approving promotion. Full combined tests and independent per-feature browser tests passed. |

## Where AI was and was not used

- Development: AI-assisted code, debugging, reference research, tests, documentation and deployment. Verify against the brief, actual code, tests and scoped sandbox evidence.
- Runtime: deterministic four-language customer workflow; an optional in-process intent classifier may suggest clarifying topics for ambiguous turns. It never supplies consent or authorizes a TMS mutation. No external LLM receives customer text.
- Safety: no AI output alone establishes carrier success. Confirm customer intent, persist write identity, and require upstream acknowledgement or reconciliation. The supplied 300 conversations are a visible regression set, not an organizer score; a reattempt request is not a delivered parcel.
- The entrant should explain their own decisions honestly. This summary omits private prompts, credentials and raw transcripts and does not claim the entrant independently typed every line.
