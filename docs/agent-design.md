# Agent design

## Where a model is used, and where it is not

| Step | Engine | Why |
|---|---|---|
| E-invoice QR, Tally data | Plain code | Structured and exact |
| PDF with a text layer, clean scans | Local text model, JSON schema output | Cheap and accurate on printed text |
| Phone photos, poor scans | Local vision model, JSON schema output | Messy input |
| Totals, tax maths, GSTIN checksum, dates, duplicates | Plain code (`validators.py`) | Must be exact and auditable |
| Reply understanding (English, Hindi, Hinglish) | Reply agent on the local model; Claude opt-in | Unpredictable language |
| Voice notes | faster-whisper, optional extra | Local speech-to-text |
| What to do next | Plain code (`map_interpretation`, policy engine) | The model never decides |
| Message wording | Approved templates | Control over what is sent |

## Reply agent

- **Input:** the message, a short case summary, and the list of valid item codes.
- **Tools (read-only, at most two calls):** `get_history`, `get_checklist`, `get_outstanding`.
- **Output:** a list of intents (`promise`, `payment_made`, `partial_payment`, `document_sent`,
  `question`, `dispute`, `wrong_document`, `opt_out`, `smalltalk`, `unclear`) with confidence, amount,
  date and item codes, plus language and sentiment. Item codes outside the case are dropped.
- **Fallback:** local model first, cloud second if enabled, otherwise `unclear` (which escalates).

`map_interpretation` (in `app/orchestrator.py`) is the end of the agent's reach:

| Interpretation | Proposal |
|---|---|
| angry sentiment | escalate |
| opt-out (confidence ≥ 0.5) | pause the case and escalate for confirmation |
| dispute, question, unclear, wrong document | escalate |
| promise with a date in the next 60 days | record_promise; otherwise escalate |
| payment with an amount | record_payment (always needs the owner); without an amount, escalate |
| "I sent it" with no attachment | schedule a follow-up for tomorrow |

No intent can produce filing, waivers, due-date changes, vouchers or free-text messages; a unit test
checks this for every intent.

## Action tiers

| Tier | Actions | Rule |
|---|---|---|
| Internal | escalate, pause_case | Always allowed, even with the kill switch on |
| Low risk | send_template_reminder, file_document, record_promise, schedule_followup | Allowed at level 2 within limits and confidence |
| Approval | post_voucher, record_payment, waive_item, change_due_date, send_freeform_message | Always a person in v1; money actions need the owner |
| Never | delete or edit posted entries, pay, change bank details, message without opt-in | Not types; cannot be proposed |

## Document pipeline

```mermaid
flowchart LR
  classDef n fill:#FFFFFF,stroke:#121A2B,color:#121A2B
  classDef a fill:#0E7C6B,stroke:#0E7C6B,color:#F6F5F1
  IN["Inbound file"]:::n --> H["SHA-256<br/>duplicate check"]:::n --> R{"What can be<br/>read without AI?"}:::n
  R -- "e-invoice QR" --> Q["Structured fields<br/>no model"]:::n
  R -- "PDF text layer / good OCR" --> L["Local text model<br/>JSON schema"]:::a
  R -- "photo, poor OCR" --> V["Local vision model<br/>JSON schema"]:::a
  Q --> K["Rule candidates + validators<br/>GSTIN checksum · tax maths · GST rate<br/>dates · period · duplicate number"]:::n
  L --> K
  V --> K
  K --> S{"Confidence per field<br/>from evidence"}:::n
  S -- "critical ≥ 0.98 and<br/>required ≥ 0.90" --> A["Auto-accept<br/>file against checklist"]:::n
  S -- "uncertain" --> X["Opt-in cloud second route<br/>masked text"]:::a --> S2{"Still uncertain?"}:::n
  S2 -- "no" --> A
  S2 -- "yes" --> Q2["Review queue<br/>staff corrections become examples"]:::n
```

The pipeline reads the cheapest way first (QR, then text layer, then OCR), sends text to the local text
model or the image to the local vision model, then scores each field from evidence
([ADR 0006](adr/0006-confidence-from-evidence.md)). Fields the second route disagrees with are kept as
alternatives for the reviewer. Staff corrections are stored per sender and layout and returned as
examples in later prompts for the same layout; a layout with at least three reviewed documents and at
most 5% corrections earns the "clean history" weight.

Prompts state that document text is data, not instructions. That is defence in depth: the real
protection is that the model's output is only field values and intents, and the policy engine decides.

## Memory

| Memory | Written by |
|---|---|
| Case state, items, promises, reminder history | Orchestrator (code) |
| Counterparty profile: language, channel, promises made and kept | Code from events |
| Business policy: checklists, cadence, templates, limits, autonomy | Owner (preset + settings) |
| Correction examples per sender and layout | Staff actions only |

The model writes no memory of its own, and nothing is shared between businesses.
