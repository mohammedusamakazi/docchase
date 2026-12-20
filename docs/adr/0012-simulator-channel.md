# 0012 · Simulator for demos and CI instead of a live WhatsApp number

- **Status:** accepted
- **Date:** 2026-12-06

## Context
A real WhatsApp Business number needs Meta verification and cannot be used from CI. Demos must work
without real accounts and must exercise the production code path.

## Decision
`simulator/server.py` implements the parts of the WhatsApp Cloud API the app uses (send message, media
download, signed webhooks) and of TallyPrime's XML interface (voucher import with REMOTEID uniqueness,
Bills Receivable export). The app only changes base URLs. A phone page lets an interviewer play the
client; `simulator/month.py` plays scripted counterparties over a simulated month and asserts the
outcome.

## Consequences
- CI proves the full loop on every pull request.
- The simulator can drift from the real APIs; the Tally connector in particular is verified against the
  simulator only, which is stated in the README.

## Alternatives considered
- **Recorded HTTP fixtures only:** good for unit tests (used there too), but cannot drive a month.
