# 0013 · Tally integration through its local XML interface

- **Status:** accepted
- **Date:** 2026-12-06

## Context
TallyPrime is the ledger for most small Indian businesses. It runs on the same office machine and
exposes an XML-over-HTTP interface on port 9000.

## Decision
`app/connectors/tally.py` exports Bills Receivable to open payment cases and imports vouchers.
Each voucher carries the proposal's idempotency key as REMOTEID; a retry that Tally rejects as
"already exists" is treated as success. Vouchers must balance before they are sent. Excel is the
alternative ledger connector; both implement `LedgerConnector`.

## Consequences
- No cloud connector or Tally add-on to install.
- Tally's XML is loosely documented and varies by version; behaviour is verified against the
  simulator, and a real-Tally contract test is listed in [production](../production.md).

## Alternatives considered
- **Tally add-on (TDL):** deeper integration, but code inside the customer's Tally is harder to
  support.
