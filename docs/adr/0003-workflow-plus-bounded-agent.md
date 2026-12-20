# 0003 · Workflow plus a bounded agent instead of a fully autonomous agent

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Chasing is mostly predictable: a checklist, a cadence, a due date. The unpredictable part is what
people reply ("sent 10k, rest after Diwali", a blurred photo, a voice note). An autonomous agent that
plans every step would be harder to test, explain and trust with a business's ledger.

## Decision
A deterministic state machine (`app/domain/cases.py`) and orchestrator (`app/orchestrator.py`) own the
workflow. The model is used only to interpret: read a document into fields, or turn a reply into
intents with confidence (`app/agent/reply_agent.py`). The reply agent may call at most two read-only
tools and returns intents, not actions; `map_interpretation` (plain code) turns intents into typed
proposals.

## Consequences
- Every transition is unit-tested; the model cannot invent a state or an action.
- Some flexibility is lost: a new kind of reply needs a new intent and mapping rule. That is a
  deliberate trade for predictability.

## Alternatives considered
- **Plan-and-execute agent with write tools:** more capable in theory, but its failure modes are
  unbounded and it cannot be promoted step by step.
