# 0005 · Autonomy per action type, promoted by shadow-mode evidence

- **Status:** accepted
- **Date:** 2026-12-06

## Context
"Should the agent act on its own?" has a different answer for a template reminder than for a
payment entry. A single global switch would force the whole system to the comfort level of its
riskiest action.

## Decision
Each action type has its own level: 0 shadow (record only), 1 suggest (a person approves),
2 act within limits. Every install starts at 0. Staff mark shadow proposals right, wrong or harmful;
`reports.agreement` computes agreement per type. The API refuses level 2 unless that type has at least
200 decisions with 95% agreement and no harmful ones; approval-tier actions are capped at level 1 in
this version; a harmful verdict demotes the type to shadow automatically.

## Consequences
- Going live is a measured decision the owner can explain.
- Shadow mode needs staff time for verdicts in the first weeks.
- Level 3 (unattended writes to the ledger) is deliberately not in v1.

## Alternatives considered
- **Global autonomy switch:** simpler, but forces all-or-nothing trust.
