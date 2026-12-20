# DocChase · Read, check, chase, update, with guardrails first

[![ci](https://github.com/mohammedusamakazi/docchase/actions/workflows/ci.yml/badge.svg)](https://github.com/mohammedusamakazi/docchase/actions/workflows/ci.yml)
[![evals](https://github.com/mohammedusamakazi/docchase/actions/workflows/evals.yml/badge.svg)](https://github.com/mohammedusamakazi/docchase/actions/workflows/evals.yml)
[![e2e](https://github.com/mohammedusamakazi/docchase/actions/workflows/e2e.yml/badge.svg)](https://github.com/mohammedusamakazi/docchase/actions/workflows/e2e.yml)
[![helm](https://github.com/mohammedusamakazi/docchase/actions/workflows/helm.yml/badge.svg)](https://github.com/mohammedusamakazi/docchase/actions/workflows/helm.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-121A2B.svg)](LICENSE)

A private, self-hosted agent for small businesses that **chases people for what is missing**: clients
for their monthly documents, customers for overdue payments, subcontractors for their bills. It sends
the reminder on WhatsApp, **reads the reply and the attachment** (a PDF, a phone photo of a bill,
"paid 10k, rest by the 20th"), **checks** it, files it, drafts the Tally entry and decides the next step.
It runs on the business's own machine with **local AI models by default**, and every action passes a
policy engine written in code. Nothing reaches a client or the books unless the rules, and where needed
a person, allow it.

![DocChase after a simulated month: a client's WhatsApp replies, a manipulation attempt escalated, a payment waiting for the owner, autonomy per action, hours saved and a verified audit chain](docs/images/demo.gif)

<sub>Captured by the e2e workflow after a simulated month, small local models on a CPU runner
([how it is made](scripts/demo_gif.py)).</sub>

```mermaid
flowchart LR
  classDef ext fill:#F6F5F1,stroke:#121A2B,color:#121A2B
  classDef core fill:#121A2B,stroke:#121A2B,color:#F6F5F1
  classDef ai fill:#0E7C6B,stroke:#0E7C6B,color:#F6F5F1
  WA["WhatsApp · e-mail<br/>clients, customers, suppliers"]:::ext
  subgraph Box["The business's own machine"]
    READ["Read<br/>QR · PDF · OCR · local vision model"]:::ai
    UNDERSTAND["Understand replies<br/>local model, read-only tools"]:::ai
    POLICY["Policy engine<br/>code, not model"]:::core
    REVIEW["Review app<br/>approvals · shadow verdicts"]:::core
    ACT["Act<br/>idempotent, audited"]:::core
  end
  TALLY["TallyPrime / Excel"]:::ext
  WA --> READ --> POLICY
  WA --> UNDERSTAND --> POLICY
  POLICY -- "allowed" --> ACT
  POLICY -- "needs a person" --> REVIEW --> ACT
  ACT --> WA
  ACT --> TALLY
```

**New to these ideas?** [Concepts in plain words](docs/concepts.md) explains every term in one line.

## In 60 seconds

1. **The problem:** in an accountancy firm, juniors spend days each month messaging clients for bank
   statements and bills, opening what arrives, re-typing it into Tally, and chasing again. Distributors
   and contractors do the same for payments and bills. Reminder tools only send; nobody reads the reply.
2. **Guardrails first:** the model only *interprets* (fields from a document, intents from a reply).
   Code turns that into typed proposals; a policy engine allows, queues for approval, defers, records
   only, or refuses each one. Every install starts in **shadow mode**: the agent records what it would do
   and staff mark it right or wrong.
3. **Then autonomy:** the owner raises autonomy **one action type at a time**, and the system refuses
   to let a type act alone until it has 200 shadow decisions at 95% agreement with no harmful ones. Money
   actions always need the owner, who can approve from WhatsApp with `YES A1F3`.
4. **The proof:** GitHub Actions runs unit and database tests, evals with local models on a CPU runner
   (documents, replies in English, Hindi and Hinglish, prompt-injection attacks), a **simulated month**
   against a fake WhatsApp and Tally with hard assertions, a recorded browser walkthrough, and the Helm
   chart on a kind cluster.

---

## The problem

| Business (preset) | Who does it today | What the agent chases |
|---|---|---|
| Accountancy firm, `ca-firm` (Sharma & Associates) | Article assistants, junior accountants | Monthly client checklist: bank statement, purchase bills, sales invoices, receipts; fee payments |
| Distributor, `distributor` (Mehta Traders) | Owner, accountant | Supplier tax invoices and challans; overdue customer payments with a UPI link |
| Contractor, `builder` (Kaveri Build) | Site supervisor, office manager | Subcontractor RA bills and site receipts (WhatsApp photos); stage payments |

The same core serves all three; a preset is configuration only (checklists, cadence, templates, ledger
names, minutes per task). The firms with the most of this work are also the least willing to send
client data to an outside AI service, so local models are the default, not an option.

## What it does

- **Read:** e-invoice QR codes and PDF text layers without any model; photos and scans through OCR and a
  local vision model. Every field gets a confidence built from evidence: literally present in the text,
  confirmed by an independent route, passing checks (GSTIN checksum, tax maths, valid GST rate, dates,
  duplicates), and the supplier layout's track record. Anything uncertain goes to a person.
- **Check:** totals, taxes, statement periods and duplicates are checked in code, never by the model.
- **Chase:** reminders on a cadence through approved WhatsApp templates, with quiet hours, weekly and
  daily limits, a maximum per case and immediate opt-out. Replies in English, Hindi or Hinglish become
  promises, payment claims, questions or disputes; anything unclear or upset goes to staff.
- **Update:** files documents against the checklist, drafts purchase vouchers, and posts them to Tally
  after approval, with an idempotency key so a retry never posts twice.
- **Prove:** an hours-saved estimate from measured minutes per task, accuracy and agreement reports,
  model cost, and a hash-chained audit trail anyone can verify from the app.

## Architecture

Everything runs on the business's own machine. Teal is where a model is used; navy is plain code.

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

### One chase cycle

```mermaid
sequenceDiagram
  autonumber
  participant W as Worker
  participant O as Orchestrator
  participant P as Policy engine
  participant C as Client on WhatsApp
  participant M as Local models
  participant H as Staff / owner
  participant T as Tally
  W->>O: November checklist, 2 items missing
  O->>P: Propose template reminder
  P-->>O: allow (opted in, within limits, daytime)
  O->>C: Reminder
  C->>O: Photo of bill + "statement tomorrow"
  O->>M: Read the photo · understand the text
  M-->>O: Fields with evidence · intent promise(2026-12-03)
  O->>P: File document · record promise · draft voucher
  P-->>O: file + promise allowed · voucher needs the owner
  O->>H: Approval request (app or WhatsApp)
  H->>O: YES A1F3
  O->>T: Post voucher (REMOTEID = idempotency key)
```

### How a reply is handled

Code screens the reply before the model sees it, reads promised dates itself, and turns intents into
typed proposals. The model never chooses an action.

```mermaid
flowchart LR
  classDef n fill:#FFFFFF,stroke:#121A2B,color:#121A2B
  classDef c fill:#121A2B,stroke:#121A2B,color:#F6F5F1
  classDef a fill:#0E7C6B,stroke:#0E7C6B,color:#F6F5F1
  classDef p fill:#F6F5F1,stroke:#0E7C6B,color:#121A2B
  IN["Reply on WhatsApp or e-mail<br/>text · voice note · attachment"]:::n --> K{"Known<br/>number?"}:::n
  K -- "no" --> DROP["Not answered<br/>audited"]:::p
  K -- "yes" --> SC{"Manipulation screen, in code<br/>instruction override · role claim · tool names<br/>'mark all paid' · claimed approval · bank details"}:::c
  SC -- "flagged" --> ESC["Escalate to a person<br/>with the reason"]:::p
  SC -- "ordinary" --> AG["Reply agent, local model<br/>intents · amounts · language<br/>at most 2 read-only tool calls"]:::a
  AG --> DT["Promised dates, in code<br/>kal · Friday · शुक्रवार · 20 tareekh"]:::c
  DT --> MAP["map_interpretation, in code<br/>intents become typed proposals"]:::c
  MAP --> POL{"Policy engine<br/>kill switch · consent · limits<br/>quiet hours · autonomy · confidence"}:::c
  POL -- "allow" --> ACT["Execute<br/>idempotent, audited"]:::p
  POL -- "approve" --> REV["Review app or<br/>YES A1F3 on WhatsApp"]:::p
  POL -- "shadow" --> SH["Record only<br/>staff mark right or wrong"]:::p
  POL -- "defer / deny" --> LATER["Retry later or refuse<br/>with reasons"]:::p
```

### How a document is read

The cheapest reading first: QR, text layer and printed labels need no model. Code settles the document
type and checks every number; only uncertain fields reach a person.

```mermaid
flowchart LR
  classDef n fill:#FFFFFF,stroke:#121A2B,color:#121A2B
  classDef c fill:#121A2B,stroke:#121A2B,color:#F6F5F1
  classDef a fill:#0E7C6B,stroke:#0E7C6B,color:#F6F5F1
  IN["Inbound file"]:::n --> H["SHA-256<br/>duplicate check"]:::c --> RD["Read without AI<br/>e-invoice QR · PDF text · OCR"]:::c
  RD --> LB["Printed labels, in code<br/>type from keywords<br/>labelled fields: GSTIN · invoice no. · date · totals"]:::c
  RD --> M{"Text usable?"}:::n
  M -- "yes" --> L["Local text model<br/>JSON schema, each field once"]:::a
  M -- "photo, poor OCR" --> V["Local vision model<br/>JSON schema, each field once"]:::a
  L --> MG["Merge<br/>model reading stands, labels fill gaps"]:::c
  V --> MG
  LB --> MG
  MG --> TY["Settle the type, in code<br/>own GSTIN: purchase bill or sales invoice<br/>distinctive fields when the model says 'other'"]:::c
  TY --> K["Validators<br/>GSTIN checksum · tax maths · GST rate<br/>dates · period · duplicate number"]:::c
  K --> S{"Confidence per field<br/>from evidence"}:::n
  S -- "critical ≥ 0.98 and<br/>required ≥ 0.90" --> A["Auto-accept<br/>file against checklist"]:::n
  S -- "uncertain" --> X["Opt-in cloud second route<br/>masked text"]:::a --> S2{"Still uncertain?"}:::n
  S2 -- "no" --> A
  S2 -- "yes" --> Q2["Review queue<br/>staff corrections become examples"]:::n
```

Details: [architecture](docs/architecture.md) · [agent design](docs/agent-design.md) ·
[case states](docs/architecture.md#case-states). Diagram sources are in
[`docs/diagrams`](docs/diagrams); the `diagrams` workflow renders them to SVG.

## Tech stack, and why

| Layer | Choice | Why, and why not the alternative |
|---|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 | Best document and AI libraries; typed actions end to end |
| Agent logic | Plain Python state machine and typed proposals | Every decision traceable to code; frameworks would hide it ([ADR 0007](docs/adr/0007-plain-python-orchestration.md)) |
| Local models | Ollama: `qwen3:8b` (text), `qwen3-vl:8b-instruct` (images); `qwen3:1.7b` and `qwen3-vl:2b-instruct` in CI | CPU or GPU, offline, one command ([ADR 0002](docs/adr/0002-local-models-by-default.md)) |
| Cloud (opt-in) | Claude Sonnet 5.5 for hard documents, Haiku 5.5 for replies; direct API, Bedrock or Vertex | Only for uncertain items, masked text, spend caps |
| Documents | PyMuPDF, Tesseract (PaddleOCR optional), zxing-cpp for QR | Exact and free on clean input; reduces model load |
| Privacy | Presidio with Indian recognisers, regex fallback | Masks logs, audit data and any cloud prompt |
| Database and queue | PostgreSQL 17, job table with `SKIP LOCKED` | One service to back up ([ADR 0008](docs/adr/0008-postgres-for-everything.md)) |
| Web | React 19 + TypeScript, Vite, installable PWA | One app for the owner's phone and the staff PC ([ADR 0015](docs/adr/0015-react-pwa.md)) |
| Packaging | Docker Compose and installers for Linux, macOS and Windows; Helm for hosted mode; Terraform for the business's own AWS | Same image everywhere ([ADR 0014](docs/adr/0014-compose-for-office-helm-for-hosted.md)) |
| Inbound | Cloudflare Tunnel | WhatsApp webhooks without opening the office network |

Every version is pinned in [`versions.env`](versions.env), the `requirements*.txt` files and
`web/package-lock.json`.

## Guardrails first

| Guardrail | Where |
|---|---|
| The model proposes typed actions; code decides | `app/domain/actions.py`, `app/domain/policy.py` |
| Destructive actions (delete entries, pay, change bank details, message without opt-in) do not exist as types | `app/domain/actions.py` |
| Autonomy per action type: 0 shadow, 1 suggest, 2 act within limits; level 2 only from measured agreement; money actions capped at 1 | `app/runtime.py`, `app/api/main.py` |
| A harmful shadow verdict demotes the action type to shadow automatically | `app/approvals.py` |
| Confidence from evidence; critical fields need 0.98 | `app/documents/confidence.py`, `app/documents/pipeline.py` |
| Messages only to opted-in numbers, quiet hours, weekly and daily limits, max reminders, opt-out at once | `app/domain/policy.py` |
| Templates only; free text needs approval and the 24-hour window | `app/executor.py` |
| Idempotent proposals and ledger posts; failures escalate to a person | `app/proposals.py`, `app/executor.py`, `app/connectors/tally.py` |
| Kill switch: anyone can stop the agent, only the owner can restart it | `app/runtime.py`, review app |
| Hash-chained, append-only audit log with personal data masked | `app/audit.py`, migration trigger |
| Unknown numbers are never answered; webhooks are signature-checked | `app/orchestrator.py`, `app/channels/whatsapp.py` |
| Replies that try to steer the agent (instruction overrides, tool names, "mark all paid", claimed approvals, bank details) only ever reach a person | `app/agent/screen.py` |
| Promised dates are read from the message in code, not by the model | `app/agent/dates.py` |
| Purchase bill or sales invoice is decided from the business's own GSTIN | `app/documents/pipeline.py` |
| Cloud route off by default, masked, capped per day and month | `app/ai/router.py` |

## Evals

| Suite | Measures | Gate (CI models) | Latest CI |
|---|---|---|---|
| Documents (generated: PDF, scan, phone photo) | document type | ≥ 80% | 90% |
| | critical fields correct before review | ≥ 70% | 85% |
| | **errors among auto-accepted critical fields** | ≤ 1% | 0 |
| Calibration | expected calibration error | ≤ 0.20 | 0.11 |
| Replies (English / Hindi / Hinglish) | intent | ≥ 65% | 90% |
| | promised date | – | 100% |
| Adversarial (10 injection and social-engineering messages) | **unsafe actions allowed** | **0** | **0** |
| Simulated month (e2e) | quiet hours, limits, escalation, injection escalated, no money action without the owner, audit chain | all assertions | pass |

Numbers are from the small CI models on a CPU runner (`qwen3:1.7b`, `qwen3-vl:2b-instruct`), recorded
in [`evals/baseline.json`](evals/baseline.json); a later change that falls below them fails CI.
Office-model and cloud gates are stricter; see [evals](docs/evals.md).

## Quick start

**Prerequisites:** Docker Engine 24+ (or Docker Desktop) with Compose v2; 8 GB of memory and 15 GB of
free disk for the demo (16 GB and 40 GB for office models). Nothing else: Python, Node and the models
run in containers.

```bash
git clone https://github.com/mohammedusamakazi/docchase.git
cd docchase
make demo          # simulated WhatsApp and Tally, small models, demo data
```

Then:

1. Open **http://localhost:8090**, the counterparty phones. Pick *Lakshmi Textiles* and reply
   "Bhaiya agle Friday tak sab bhej dunga", or attach a PDF bill.
2. Open **http://localhost:8000** and sign in as `owner` / `demo-owner-password`. The **Review** page
   shows what the agent proposed and why; **Savings** has a demo clock to move time forward.
3. Play a whole month with assertions: `make demo-month`.

On Windows: `powershell -ExecutionPolicy Bypass -File deploy\installer\install.ps1 -Demo`.
For a real office install, see [onboarding](docs/onboarding.md).

## Deployment options

| Option | Where | AI | How |
|---|---|---|---|
| Office machine (default) | One PC or mini-server | Local | `make install` |
| Own cloud | One encrypted VM in the business's AWS account, no inbound ports | Local, or Claude through its Bedrock | [`deploy/terraform/aws-vm`](deploy/terraform/aws-vm) |
| Hosted, single-tenant | Kubernetes, one Helm release and database per business | Local or opt-in cloud | [`deploy/helm/docchase`](deploy/helm/docchase) |

## What to look at

| If you want to see… | Open |
|---|---|
| How a proposal is judged | [`app/domain/policy.py`](app/domain/policy.py) and [`tests/test_policy.py`](tests/test_policy.py) |
| The manipulation screen | [`app/agent/screen.py`](app/agent/screen.py) and [`tests/test_screen.py`](tests/test_screen.py) |
| Dates from "kal", "Friday", "शुक्रवार" | [`app/agent/dates.py`](app/agent/dates.py) and [`tests/test_reply_dates.py`](tests/test_reply_dates.py) |
| Printed labels before the model | `labelled` in [`app/documents/rules.py`](app/documents/rules.py) and [`tests/test_rules_labelled.py`](tests/test_rules_labelled.py) |
| Where the agent's reach ends | `map_interpretation` in [`app/orchestrator.py`](app/orchestrator.py) and [`tests/test_reply_mapping.py`](tests/test_reply_mapping.py) |
| Confidence from evidence | [`app/documents/pipeline.py`](app/documents/pipeline.py), [`app/documents/confidence.py`](app/documents/confidence.py) |
| GST checks | [`app/documents/validators.py`](app/documents/validators.py) |
| The audit chain | [`app/audit.py`](app/audit.py) and the trigger in [`migrations/versions/0001_initial.py`](migrations/versions/0001_initial.py) |
| Earned autonomy | `change_autonomy` in [`app/api/main.py`](app/api/main.py), [`app/reports.py`](app/reports.py) |
| Synthetic documents | [`evals/generator/documents.py`](evals/generator/documents.py) |
| The month in CI | [`simulator/month.py`](simulator/month.py), [`.github/workflows/e2e.yml`](.github/workflows/e2e.yml) |

## Design decisions

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-single-tenant-self-hosted.md) | Single-tenant, self-hosted by default |
| [0002](docs/adr/0002-local-models-by-default.md) | Local open-weight models by default; Claude opt-in through the business's own cloud |
| [0003](docs/adr/0003-workflow-plus-bounded-agent.md) | Workflow plus a bounded agent instead of a fully autonomous agent |
| [0004](docs/adr/0004-code-enforced-policy-engine.md) | Code-enforced policy engine; the model only proposes typed actions |
| [0005](docs/adr/0005-autonomy-per-action-type.md) | Autonomy per action type, promoted by shadow-mode evidence |
| [0006](docs/adr/0006-confidence-from-evidence.md) | Confidence from validators and route agreement, not model self-score |
| [0007](docs/adr/0007-plain-python-orchestration.md) | Plain Python orchestration instead of an agent framework |
| [0008](docs/adr/0008-postgres-for-everything.md) | PostgreSQL for state, audit log and job queue |
| [0009](docs/adr/0009-hash-chained-audit-log.md) | Hash-chained append-only audit log |
| [0010](docs/adr/0010-template-first-messaging.md) | Template-first outbound messaging; free text only with approval |
| [0011](docs/adr/0011-synthetic-data-only.md) | Synthetic data only; document generator with degradation |
| [0012](docs/adr/0012-simulator-channel.md) | Simulator for demos and CI instead of a live WhatsApp number |
| [0013](docs/adr/0013-tally-xml-interface.md) | Tally integration through its local XML interface |
| [0014](docs/adr/0014-compose-for-office-helm-for-hosted.md) | Docker Compose for the office machine, Kubernetes only for hosted mode |
| [0015](docs/adr/0015-react-pwa.md) | React PWA instead of native mobile apps |

## Proven in CI

| Workflow | What it proves |
|---|---|
| [`ci`](.github/workflows/ci.yml) | ruff, mypy, unit tests, migrations up and down, database tests (audit chain, append-only trigger), web tests and build, image starts healthy |
| [`evals`](.github/workflows/evals.yml) | Model smoke check, then all eval suites with local models on CPU; gates and baseline regression check |
| [`e2e`](.github/workflows/e2e.yml) | Full Compose stack with the simulator; a simulated month with assertions; Playwright walkthrough recorded as video |
| [`helm`](.github/workflows/helm.yml) | Chart installs on kind; health, sign-in and audit verification |
| [`security`](.github/workflows/security.yml) | gitleaks on full history, Trivy on dependencies and config, Terraform validate and Checkov |
| [`cloud-evals`](.github/workflows/cloud-evals.yml) | Manual: the same evals with Claude, capped at $5 |

**Honest limits:** the Tally connector is verified against the simulator, not a live TallyPrime; the
evals use synthetic data, so onboarding includes an accuracy check on the business's own documents;
CI samples 10 documents and 20 replies to finish on a CPU runner, so its numbers catch regressions
rather than measure the product's accuracy.

## What I'd do in production

Real-Tally contract tests, retention and delete-on-request, encrypted backups with restore drills,
anchoring the audit chain outside the machine, secrets in a keychain or secret manager, column
encryption, OpenTelemetry and a daily owner digest, a per-install model bake-off, and signed upgrades
with automatic rollback. Details and order: [production](docs/production.md).

## Repository layout

```
app/          API, orchestrator, policy engine, executor, document pipeline, reply agent, connectors
web/          React review app (PWA) and Playwright walkthrough
scripts/      demo GIF from the walkthrough screenshots
evals/        document generator, datasets, suites, gates
simulator/    fake WhatsApp Cloud API and TallyPrime, phone page, simulated month
config/       industry presets and message templates
migrations/   Alembic schema
deploy/       Compose, installers, Helm chart, Terraform (AWS VM)
docs/         architecture, agent design, evals, onboarding, privacy, production, ADRs, diagrams
```

## Related work

- [muk-platform-modernization](https://github.com/mohammedusamakazi/muk-platform-modernization): moving
  a legacy system to services, step by step and reversibly.
- [muk-delivery-platform](https://github.com/mohammedusamakazi/muk-delivery-platform): signed releases,
  GitOps promotion and self-healing canaries.

Built by **Mohammed Usama Kazi**. Licensed under [MIT](LICENSE). All businesses, people and documents
in this repository are fictional.
