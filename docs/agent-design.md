# Agent design

## Where a model is used, and where it is not

| Step | Engine | Why |
|---|---|---|
| E-invoice QR, Tally data | Plain code | Structured and exact |
| Document type from printed keywords, fields next to clear labels | Plain code (`rules.py`) | Exact where the paper is clear; no model call needed |
| Purchase bill or sales invoice | Plain code, from the business's own GSTIN | The same paper is either, depending on whose books it goes into |
| PDF with a text layer, clean scans | Local text model, JSON schema output | Cheap and accurate on printed text |
| Phone photos, poor scans | Local vision model, JSON schema output | Messy input |
| Totals, tax maths, GSTIN checksum, dates, duplicates | Plain code (`validators.py`) | Must be exact and auditable |
| Replies that try to steer the agent | Plain code (`app/agent/screen.py`) | Must hold even when a small model is fooled |
| Reply understanding (English, Hindi, Hinglish) | Reply agent on the local model; Claude opt-in | Unpredictable language |
| Promised dates ("kal", "Friday", "20 tareekh") | Plain code (`app/agent/dates.py`) | Small models get calendar arithmetic wrong |
| Voice notes | faster-whisper, optional extra | Local speech-to-text |
| What to do next | Plain code (`map_interpretation`, policy engine) | The model never decides |
| Message wording | Approved templates | Control over what is sent |

## Reply agent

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

- **Input:** the message, a short case summary, and the list of valid item codes.
- **Tools (read-only, at most two calls):** `get_history`, `get_checklist`, `get_outstanding`.
- **Output:** a list of intents (`promise`, `payment_made`, `partial_payment`, `document_sent`,
  `question`, `dispute`, `wrong_document`, `opt_out`, `smalltalk`, `unclear`) with confidence, amount,
  date and item codes, plus language and sentiment. Item codes outside the case are dropped.
- **Fallback:** local model first, cloud second if enabled, otherwise `unclear` (which escalates).
- **Before the agent's output is used:** the manipulation screen runs on the raw text, and a flagged
  reply becomes one escalation whatever the model read (all 10 attacks in the eval set are flagged,
  none of the 40 ordinary replies). Promise dates are then taken from the message's own words in code;
  the model's date is used only when code finds none.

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

The pipeline reads the cheapest way first (QR, then text layer, then OCR). Printed labels are read in
code at the same time: the document type from keywords ("Statement Period", "Tax Invoice", "Cash
Receipt") and fields next to an unambiguous label, with GSTINs kept only if their check digit is valid
and the most specific total label winning ("Grand Total" over "Sub Total"). The text goes to the local
text model, or the image to the local vision model, with a schema in which each field can appear only
once. The model's reading stands and labels fill its gaps. Code then settles the type: the business's
own GSTIN decides purchase bill versus sales invoice, and when the model says "other", the fields only
one type has decide. Each field is then scored from evidence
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
