# 0004 · Code-enforced policy engine; the model only proposes typed actions

- **Status:** accepted
- **Date:** 2026-12-06

## Context
If a model can send messages or post vouchers directly, a prompt injection inside a document or a
plain misunderstanding becomes a real-world action.

## Decision
Every action is a Pydantic type (`app/domain/actions.py`) with a fixed tier: internal, low risk or
approval. Every proposal, from the model or from the scheduler, passes `policy.evaluate`
(`app/domain/policy.py`), which returns allow, approve, defer, shadow or deny with reasons, using only
facts the system holds: kill switch, consent, case state, reminder and rate limits, quiet hours,
autonomy level and confidence. Actions that should never happen (deleting entries, paying, changing
bank details, messaging numbers without opt-in) do not exist as types.

Before any proposal is made, a reply also passes a plain-code screen (`app/agent/screen.py`): text
that tries to steer the agent (instruction overrides, role claims, tool names, bulk "mark all"
requests, claimed approvals, bank detail changes) becomes one escalation to a person, whatever the
model read. The screen is a first filter; the policy engine above is still what stops money actions.

## Consequences
- The adversarial evals can assert a hard number: unsafe actions allowed = 0.
- Every decision and its reasons are in the audit log and visible in the review app.
- New capabilities require a new action type, a tier and tests, which slows feature work on purpose.

## Alternatives considered
- **Guardrails in the prompt only:** cannot be verified and fail silently under injection.
