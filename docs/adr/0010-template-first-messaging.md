# 0010 · Template-first outbound messaging; free text only with approval

- **Status:** accepted
- **Date:** 2026-12-06

## Context
WhatsApp requires pre-approved templates outside the 24-hour customer-service window, and a model
writing free text to a business's clients is a reputational risk.

## Decision
Reminders and approval requests use templates defined per preset (`config/presets/_templates.yaml`)
with named slots, in English, Hindi and Hinglish. Free-text replies (`send_freeform_message`) are
approval-tier and allowed only inside the 24-hour window.

## Consequences
- Predictable wording that the business approves once.
- Less natural conversation; the agent escalates questions instead of answering them in v1.

## Alternatives considered
- **Model-written messages:** more fluent, but unreviewable at scale and against WhatsApp policy outside
  the window.
