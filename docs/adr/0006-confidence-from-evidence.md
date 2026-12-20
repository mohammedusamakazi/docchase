# 0006 · Confidence from validators and route agreement, not model self-score

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Language models are poorly calibrated when asked how sure they are. Auto-accepting a wrong GSTIN or
total would put wrong numbers into the books without anyone looking.

## Decision
Field confidence is computed from evidence (`app/documents/confidence.py`): base 0.50, +0.20 if the
value is literally present in the document text (grounded), +0.15 if an independent route agrees
(e-invoice QR, rule-based candidates or the opt-in cloud model), +0.10 if deterministic checks pass,
+0.05 for a supplier layout with a clean track record. A failed check caps the field at 0.30. Critical
fields need 0.98 to auto-accept, so a new supplier's first documents always get a human look.

## Consequences
- Calibration is measured in CI (expected calibration error) and thresholds can be tuned from data.
- Handwritten or photographed documents rarely reach 0.98 with local models and go to review; the
  eval output shows auto-accept rates rising as a layout builds a track record.

## Alternatives considered
- **Model self-reported confidence:** cheap but unreliable.
- **Two full model routes for every document:** doubles compute on office hardware; rules and QR give
  an independent opinion for free.
