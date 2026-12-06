"""Field confidence from evidence, not from the model's opinion of itself.

    0.50  the model read a value
  + 0.20  the value is printed in the document text (grounded)
  + 0.15  an independent route agrees (rule-based reading, the e-invoice QR, or a second model)
  + 0.10  the deterministic checks for this field pass
  + 0.05  this supplier's layout has a clean track record (no recent corrections)

A failed check caps the field at 0.30. Critical fields need 0.98 to be accepted without review,
which means all five kinds of evidence; so a new supplier's layout is always reviewed at first, and
auto-acceptance grows only as staff confirm its documents.
"""

from __future__ import annotations

from dataclasses import dataclass

BASE = 0.50
GROUNDED = 0.20
AGREEMENT = 0.15
CHECKS = 0.10
HISTORY = 0.05
FAILED_CHECK_CAP = 0.30


@dataclass(frozen=True)
class Evidence:
    grounded: bool
    agreement: bool
    checks_passed: bool | None  # None: no check applies to this field
    clean_history: bool


def score(evidence: Evidence) -> float:
    if evidence.checks_passed is False:
        return FAILED_CHECK_CAP
    value = BASE
    value += GROUNDED if evidence.grounded else 0.0
    value += AGREEMENT if evidence.agreement else 0.0
    # A field with no applicable check gets the check weight only when it is grounded and agreed,
    # so "no check" never counts as more evidence than a passed check.
    if evidence.checks_passed or (evidence.checks_passed is None and evidence.grounded
                                  and evidence.agreement):
        value += CHECKS
    value += HISTORY if evidence.clean_history else 0.0
    return round(min(value, 1.0), 2)
