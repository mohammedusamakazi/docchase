# 0009 · Hash-chained append-only audit log

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Owners need to answer "who did this, and why?" for every message sent and entry posted, and must be
able to show that the record was not edited afterwards.

## Decision
`app/audit.py` writes one row per event: inbound items, model calls (model, prompt hash, tokens,
latency, cost), proposals, policy decisions with reasons, human decisions, executed actions and setting
changes. Each row stores `sha256(previous hash + canonical JSON)`. Writers take a transaction-level
advisory lock so the chain stays linear. A database trigger rejects UPDATE and DELETE on the table.
Personal data is masked before it is written. `GET /api/audit/verify` re-computes the chain.

## Consequences
- Tampering is detectable, not impossible: someone with database superuser access could rewrite the
  whole chain. Anchoring the latest hash outside the machine (for example a daily e-mail to the owner)
  is listed in [production](../production.md).
- Writes are serialised; fine at this volume.

## Alternatives considered
- **Plain log files:** easy to edit and to lose.
