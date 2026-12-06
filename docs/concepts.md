# Concepts in plain words

| Term | Meaning here |
|---|---|
| Case | One counterparty, one period, one checklist: for example "Shree Steels, November, documents". |
| Proposal | Something the system wants to do, written down before anything happens. |
| Policy engine | Code that decides if a proposal may run now, needs a person, waits, is only recorded, or is refused. |
| Autonomy level | Per action type: 0 record only, 1 a person approves, 2 act within limits. |
| Shadow mode | Level 0. The agent works out what it would do; staff say whether it was right. |
| Agreement | Share of shadow proposals staff marked right. Needed before level 2. |
| Escalation | Handing a case to a person with the reason, for example a dispute or no reply after the last reminder. |
| Grounded | An extracted value that literally appears in the document's text. |
| Confidence | A score built from evidence (grounded, independent agreement, checks, track record), not the model's opinion of itself. |
| Idempotency key | A unique key per action so a retry can never send or post twice. |
| Kill switch | One setting that stops all sending and posting at once. Anyone signed in can press it; only the owner can turn the agent back on. |
| Template | A pre-approved WhatsApp message with blanks, required by WhatsApp outside the 24-hour window. |
| Preset | Configuration for one kind of business: checklists, cadence, templates, ledger names, minutes per task. |
| Simulator | Stand-in for WhatsApp and Tally used in demos and CI; the app talks to it exactly as to the real services. |
