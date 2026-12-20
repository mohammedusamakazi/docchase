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
# Between a label and its amount: a few non-digit characters on the same line, or the start of the
# next line. PDF text layers often put a right-aligned amount on its own line after the label.
_GAP = r"[^\d\n₹]{0,25}(?:\n[^\d\n₹]{0,10})?"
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
        for match in re.finditer(label + _GAP + _NUMBER, text, flags=re.IGNORECASE):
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


# ------------------------------------------------------------------ labelled reading (first route)

_TYPE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("bank_statement", r"statement\s+(?:period|of\s+account)|opening\s+balance"),
    ("ra_bill", r"\bra\s+bill\b|running\s+account|value\s+of\s+work"),
    ("delivery_challan", r"delivery\s+challan"),
    ("purchase_bill", r"tax\s+invoice|\binvoice\s+no|\bbill\s+no\b.*gstin|\bgstin\b"),
    ("expense_receipt", r"\breceipt\b"),
)
_G = r"(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])"
_D = _DATE.pattern
_LABELLED: dict[str, tuple[str, ...]] = {
    "buyer_gstin": (r"buyer\s+gstin\s*[:\-]?\s*" + _G,),
    "supplier_gstin": (r"(?<!buyer\s)gstin\s*[:\-]?\s*" + _G,),
    "invoice_date": (r"(?:invoice\s+date|dated)\s*[:\-]?\s*" + _D,),
    "receipt_date": (r"\bdate\s*[:\-]?\s*" + _D,),
    "bill_date": (r"\bdate\s*[:\-]?\s*" + _D,),
    "period_from": (r"period\s*[:\-]?\s*" + _D,),
    "period_to": (r"period\s*[:\-]?\s*" + _D + r"\s*(?:to|-)\s*" + _D,),
    "account_last4": (r"account\s+(?:no|number)\.?\s*[:\-]?\s*[X*\d]*?(\d{4})\b",),
}
# Most specific label first: "Sub Total" must not be read as the invoice total.
_AMOUNT_ORDER: dict[str, tuple[str, ...]] = {
    "total_amount": (
        r"grand\s+total|total\s+amount|amount\s+payable|invoice\s+total|net\s+payable",
        r"(?<!sub\s)(?<!sub)\btotal\b",
    ),
    "taxable_value": (r"taxable\s+value|taxable\s+amount|sub\s*-?\s*total",),
}


def classify(text: str) -> str | None:
    """A document type from printed keywords, or None. Invoices come back as purchase_bill;
    the pipeline settles purchase versus sales from the business's own GSTIN."""
    for doc_type, pattern in _TYPE_KEYWORDS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return doc_type
    return None


_TITLE = re.compile(
    r"^(?:tax\s+)?(?:invoice|bill(?:\s+of\s+supply)?)$|^(?:original|duplicate)(?:\s+copy)?$", re.I
)
_NAME = re.compile(r"^[A-Za-z][A-Za-z&.,'()\- ]{1,59}$")
_SELLER_GSTIN_LINE = re.compile(r"^\s*gstin\b", re.I)


def header_name(text: str) -> str | None:
    """The seller's name: an invoice prints it unlabelled at the top, just above its own GSTIN.

    Only the few lines above the first seller GSTIN line are looked at, skipping titles such as
    "TAX INVOICE"; anything with digits or a colon is not a name.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines[:12]):
        if _SELLER_GSTIN_LINE.match(line):
            for above in reversed(lines[max(0, index - 3) : index]):
                if _TITLE.match(above):
                    continue
                return above if _NAME.match(above) else None
            return None
    return None


def labelled(text: str) -> dict[str, str]:
    """Fields printed next to an unambiguous label. A label with two different values is skipped."""
    out: dict[str, str] = {}

    def unique(values: set[str]) -> str | None:
        return next(iter(values)) if len(values) == 1 else None

    for name, patterns in _LABELLED.items():
        values: set[str] = set()
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                raw = match.group(match.lastindex or 1) if name == "period_to" else match.group(1)
                values.add(normalise(name, raw.upper() if "gstin" in name else raw))
        if "gstin" in name:
            values = {v for v in values if valid_gstin(v)}  # a misread GSTIN fails its check
        if (value := unique(values)) is not None:
            out[name] = value

    for name, patterns in _AMOUNT_ORDER.items():
        for pattern in patterns:
            values = set()
            for match in re.finditer(
                r"(?:" + pattern + r")" + _GAP + _NUMBER, text, flags=re.IGNORECASE
            ):
                if (amount := parse_amount(match.group(1))) is not None:
                    values.add(f"{amount:.2f}")
            if values:
                if (value := unique(values)) is not None:
                    out[name] = value
                break

    if (seller := header_name(text)) is not None:
        out["supplier_name"] = seller

    found = candidates(text)
    for name in (
        "cgst",
        "sgst",
        "igst",
        "opening_balance",
        "closing_balance",
        "work_value",
        "retention",
        "invoice_number",
        "bill_number",
        "challan_number",
    ):
        if (value := unique(found.get(name, set()))) is not None:
            out[name] = value
    return out
