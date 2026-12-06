"""Independent, rule-based reading of critical fields from the document text.

This is the second opinion for the confidence score. It does not try to be clever: it collects the
*candidates* a careful clerk would look at (every valid GSTIN, every date, the number printed
next to "Total", "CGST", ...). A model value that matches a candidate is corroborated; one
that matches nothing is not.
"""

from __future__ import annotations

import re

from app.documents.validators import normalise, parse_amount, parse_date, valid_gstin

_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_DATE = re.compile(
    r"\b(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{4})\b"
)
_NUMBER = r"(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)"
_LABELS: dict[str, str] = {
    "total_amount": r"(?:grand\s+total|total\s+amount|amount\s+payable|invoice\s+total|"
    r"net\s+payable|total)",
    "taxable_value": r"(?:taxable\s+value|taxable\s+amount|sub\s*-?\s*total)",
    "cgst": r"cgst(?:\s*@?\s*[\d.]+\s*%)?",
    "sgst": r"(?:sgst|utgst)(?:\s*@?\s*[\d.]+\s*%)?",
    "igst": r"igst(?:\s*@?\s*[\d.]+\s*%)?",
    "work_value": r"(?:value\s+of\s+work(?:\s+done)?|gross\s+(?:bill\s+)?amount)",
    "retention": r"retention(?:\s+money)?(?:\s*@?\s*[\d.]+\s*%)?",
    "closing_balance": r"closing\s+balance",
    "opening_balance": r"opening\s+balance",
}
_NUMBER_LABELS = {
    "invoice_number": r"(?:invoice|inv|bill|tax\s+invoice)\s*(?:no|number|#)\.?\s*[:\-]?\s*"
    r"([A-Z0-9][A-Z0-9/\-]{1,30})",
    "bill_number": r"(?:ra\s+bill|bill)\s*(?:no|number|#)\.?\s*[:\-]?\s*"
    r"([A-Z0-9][A-Z0-9/\-]{1,30})",
    "challan_number": r"(?:challan|dc)\s*(?:no|number|#)\.?\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{1,30})",
}


def candidates(text: str) -> dict[str, set[str]]:
    """Field name -> set of normalised candidate values found in the text."""
    found: dict[str, set[str]] = {}
    gstins = {g for g in _GSTIN.findall(text.upper()) if valid_gstin(g)}
    for name in ("supplier_gstin", "seller_gstin", "buyer_gstin"):
        found[name] = set(gstins)

    dates = {d.isoformat() for raw in _DATE.findall(text) if (d := parse_date(raw))}
    for name in (
        "invoice_date",
        "receipt_date",
        "bill_date",
        "challan_date",
        "period_from",
        "period_to",
    ):
        found[name] = set(dates)

    for name, label in _LABELS.items():
        values = set()
        for match in re.finditer(label + r"[^\d\n₹]{0,25}" + _NUMBER, text, flags=re.IGNORECASE):
            amount = parse_amount(match.group(1))
            if amount is not None:
                values.add(f"{amount:.2f}")
        found[name] = values

    for name, pattern in _NUMBER_LABELS.items():
        found[name] = {
            normalise(name, m.group(1)) for m in re.finditer(pattern, text, flags=re.IGNORECASE)
        }
    return found


def grounded(name: str, value: str, text: str) -> bool:
    """Is the value actually printed in the document text (allowing formatting differences)?"""
    if not value or not text:
        return False
    target = normalise(name, value)
    if parse_amount(value) is not None and re.fullmatch(r"[\d.,₹\s-]+|Rs\.?.*|INR.*", value):
        numbers = {
            f"{a:.2f}"
            for raw in re.findall(r"[\d,]+(?:\.\d{1,2})?", text)
            if (a := parse_amount(raw)) is not None
        }
        return target in numbers
    if parse_date(value):
        dates = {d.isoformat() for raw in _DATE.findall(text) if (d := parse_date(raw))}
        return target in dates
    squashed_text = re.sub(r"\s+", "", text).upper()
    return re.sub(r"\s+", "", value).upper() in squashed_text
