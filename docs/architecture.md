# Architecture

```mermaid
flowchart LR
  classDef ext fill:#F6F5F1,stroke:#121A2B,color:#121A2B
  classDef core fill:#121A2B,stroke:#121A2B,color:#F6F5F1
  classDef ai fill:#0E7C6B,stroke:#0E7C6B,color:#F6F5F1
  classDef store fill:#FFFFFF,stroke:#0E7C6B,color:#121A2B

  subgraph Outside["Outside the office"]
    WA["WhatsApp Business<br/>Cloud API"]:::ext
    EM["Email<br/>IMAP / SMTP"]:::ext
    CC["Optional: Claude through the<br/>business's own cloud account"]:::ext
  end

  subgraph Box["The business's own machine · Docker Compose"]
    TUN["Cloudflare Tunnel<br/>inbound webhooks only"]:::core
    API["FastAPI<br/>webhooks · API · sign-in"]:::core
    ORC["Case orchestrator<br/>state machine"]:::core
    AG["Reply agent<br/>after a code screen<br/>read-only tools"]:::ai
    DOC["Document pipeline<br/>QR · labels · OCR · vision"]:::ai
    POL["Policy engine<br/>code, not model"]:::core
    EXE["Executor<br/>idempotent writes"]:::core
    JOB["Worker + job queue<br/>in Postgres"]:::core
    LLM["Ollama<br/>local models"]:::ai
    DB[("PostgreSQL<br/>cases · proposals · audit chain")]:::store
    UI["Review app (PWA)<br/>approvals · shadow verdicts"]:::core
    CON["Connectors<br/>Tally · Excel"]:::core
  end

  TALLY["TallyPrime"]:::ext
  STAFF["Owner and staff<br/>phone or PC"]:::ext

  WA <--> TUN --> API
  EM <--> JOB
  API --> JOB --> ORC
  ORC --> DOC --> LLM
  ORC --> AG --> LLM
  DOC -. opt-in, masked .-> CC
  AG -. opt-in, masked .-> CC
  ORC -- typed proposals --> POL
  POL -- allowed --> EXE
  POL -- needs a person --> UI
  UI -- approve / reject --> EXE
  EXE --> CON --> TALLY
  EXE --> WA
  ORC --> DB
  EXE --> DB
  STAFF --> UI
```

Sources for every diagram are in [`diagrams/`](diagrams/); the `diagrams` workflow renders them to SVG.

## Components

| Component | Code | Responsibility |
|---|---|---|
| Channels | `app/channels/` | WhatsApp Cloud API (signed webhooks, templates, media), e-mail (IMAP poll, SMTP send) |
| API | `app/api/` | Webhooks, sign-in with roles, review queue, approvals, settings, reports, audit |
| Worker | `app/worker.py`, `app/jobs.py` | Runs `tick()` on a timer, polls e-mail, processes inbound jobs with retries, takes over jobs whose worker died |
| Orchestrator | `app/orchestrator.py` | Opens cases per period, decides reminders, routes documents and replies, maps intents to proposals |
| Case state machine | `app/domain/cases.py` | Allowed transitions; everything else is an error |
| Document pipeline | `app/documents/` | Read (QR, PDF text, OCR), printed labels and type keywords in code, extract with a local model, settle the type in code, validators, confidence |
| Manipulation screen | `app/agent/screen.py` | Flags replies that try to steer the agent; a flagged reply only becomes an escalation |
| Reply agent | `app/agent/reply_agent.py` | Turns a reply into intents with at most two read-only tool calls |
| Promised dates | `app/agent/dates.py` | Resolves "kal", weekdays, "20 tareekh" and similar against today, in code |
| Policy engine | `app/domain/policy.py` | allow / approve / defer / shadow / deny, with reasons |
| Proposals and executor | `app/proposals.py`, `app/executor.py` | Idempotent proposal records; execution inside a savepoint; failure escalates |
| Approvals | `app/approvals.py` | Web and WhatsApp approvals, shadow verdicts, document review and corrections |
| Model router | `app/ai/` | Ollama by default, Claude opt-in; masking, spend caps, every call recorded |
| Connectors | `app/connectors/` | TallyPrime (XML over HTTP) and Excel, behind one interface |
| Audit | `app/audit.py` | Hash-chained, append-only, personal data masked |
| Web app | `web/` | React PWA served by the API |

## One chase cycle

```mermaid
sequenceDiagram
  autonumber
  participant W as Worker (scheduler)
  participant O as Orchestrator
  participant P as Policy engine
  participant C as Client on WhatsApp
  participant D as Document pipeline
  participant A as Reply agent
  participant H as Staff / owner
  participant T as Tally

  W->>O: Tick: November checklist, 2 items missing
  O->>P: Propose send_template_reminder
  P-->>O: allow (opted in, within limits, not quiet hours)
  O->>C: Approved template reminder
  C->>O: Photo of bill + "statement tomorrow"
  O->>D: Read the photo
  D-->>O: Purchase bill, fields, checks passed, confidence per field
  O->>A: What does the text mean in this case?
  A-->>O: intent promise(bank_statement, 2026-12-03)
  O->>P: Propose file_document, record_promise, post_voucher
  P-->>O: file + promise allowed · voucher needs the owner
  O->>H: Voucher draft in the review queue (or YES/NO on WhatsApp)
  H->>O: Approve
  O->>T: Post voucher with idempotency key (REMOTEID)
  Note over O: Every step is a hash-chained audit entry
```

1. The worker's `tick()` finds cases whose next action is due and proposes `send_template_reminder`.
2. The policy engine checks consent, case state, reminder count, weekly and daily limits, quiet hours,
   autonomy level and the kill switch. At level 0 the proposal is only recorded (shadow mode).
3. A reply arrives as a signed webhook. It is stored, deduplicated by message id, and queued.
4. Attachments go through the document pipeline; text goes to the reply agent.
5. Code maps the results to typed proposals (file the document, record a promise, draft a voucher,
   escalate). Each goes through the policy engine again.
6. Anything that needs a person appears in the review app; money actions also go to the owner on
   WhatsApp with a short code (`YES A1F3`).
7. Executed actions are idempotent: the proposal key is unique, and Tally vouchers carry it as REMOTEID.

## Case states

```mermaid
stateDiagram-v2
  [*] --> Open
  Open --> Reminded: reminder sent
  Reminded --> Reminded: no reply, next cadence step
  Reminded --> Partial: some items or part payment
  Partial --> Reminded: follow-up due
  Reminded --> Promised: promise with a date
  Promised --> Reminded: promise date passed
  Partial --> Complete: everything received
  Promised --> Complete
  Reminded --> Escalated: dispute, anger, unclear, max reminders
  Partial --> Escalated
  Promised --> Escalated
  Escalated --> Reminded: staff resolves
  Open --> Paused: opt-out or staff pause
  Reminded --> Paused
  Paused --> Reminded: resume
  Complete --> [*]
```

## Data model

`app/models.py` and `migrations/versions/`. Main tables: `counterparties`, `cases`,
`case_items`, `messages`, `documents`, `corrections`, `proposals`, `model_calls`, `jobs`, `audit_log`,
`settings` (kill switch, autonomy levels, demo clock). One install is one business: there is no tenant
column ([ADR 0001](adr/0001-single-tenant-self-hosted.md)).

## Time

All scheduling uses `runtime.now(session)`. In demo mode an offset stored in `settings` moves the
clock forward, so a month runs in minutes in CI with the same code that runs in an office.
