"""Deterministic checks on extracted fields. No model is involved here.

Each check returns per-field pass/fail plus a reason, which feeds the confidence score and is shown
to the reviewer ("CGST + SGST + taxable value does not equal the total").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.documents.schemas import AMOUNT_FIELDS, DATE_FIELDS, GSTIN_FIELDS

_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
GST_RATES = (
    Decimal("0"),
    Decimal("0.25"),
    Decimal("3"),
    Decimal("5"),
    Decimal("12"),
    Decimal("18"),
    Decimal("28"),
    Decimal("40"),
)
ROUNDING = Decimal("1.00")  # invoices round to the rupee


def gstin_check_char(first14: str) -> str:
    """GSTIN check character (position 15): a base-36 Luhn-style checksum."""
    total = 0
    for index, char in enumerate(first14):
        value = _GSTIN_CHARS.index(char) * (2 if index % 2 else 1)
        total += value // 36 + value % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36]


def valid_gstin(value: str) -> bool:
    value = value.strip().upper()
    return bool(_GSTIN_RE.match(value)) and gstin_check_char(value[:14]) == value[14]


def parse_amount(value: str | None) -> Decimal | None:
    if value is None:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", value.replace(",", ""))
    if cleaned in {"", "-", "."}:
        return None
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d %B %Y",
    "%d/%m/%y",
    "%d-%m-%y",
)


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    text = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def normalise(name: str, value: str) -> str:
    """Canonical string form used for comparison, grounding and storage."""
    if name in AMOUNT_FIELDS:
        amount = parse_amount(value)
        return f"{amount:.2f}" if amount is not None else value.strip()
    if name in DATE_FIELDS:
        parsed = parse_date(value)
        return parsed.isoformat() if parsed else value.strip()
    if name in GSTIN_FIELDS or name.endswith("_number"):
        return re.sub(r"\s+", "", value).upper()
    return " ".join(value.split())


@dataclass
class CheckResult:
    passed: dict[str, bool] = field(default_factory=dict)  # per field
    problems: list[str] = field(default_factory=list)

    def fail(self, fields: list[str], reason: str) -> None:
        for name in fields:
            self.passed[name] = False
        self.problems.append(reason)

    def ok(self, fields: list[str]) -> None:
        for name in fields:
            self.passed.setdefault(name, True)


def run_checks(
    fields: dict[str, str],
    today: date,
    *,
    period: tuple[date, date] | None = None,
    known_invoice_numbers: set[str] | None = None,
) -> CheckResult:
    result = CheckResult()

    for name in GSTIN_FIELDS & fields.keys():
        if fields[name]:
            if valid_gstin(fields[name]):
                result.ok([name])
            else:
                result.fail([name], f"{name} is not a valid GSTIN (format or checksum)")

    amounts = {n: parse_amount(fields.get(n)) for n in AMOUNT_FIELDS & fields.keys()}
    for name, amount in amounts.items():
        if fields.get(name) and amount is None:
            result.fail([name], f"{name} is not a number")

    for name in DATE_FIELDS & fields.keys():
        parsed = parse_date(fields[name])
        if fields[name] and parsed is None:
            result.fail([name], f"{name} is not a date")
        elif parsed and parsed > today + timedelta(days=1):
            result.fail([name], f"{name} is in the future")
        elif parsed and parsed < today - timedelta(days=550):
            result.fail([name], f"{name} is more than 18 months old")
        elif parsed:
            result.ok([name])

    taxable, total = amounts.get("taxable_value"), amounts.get("total_amount")
    cgst, sgst, igst = (amounts.get(n) or Decimal("0") for n in ("cgst", "sgst", "igst"))
    if taxable is not None and total is not None:
        tax_fields = ["taxable_value", "cgst", "sgst", "igst", "total_amount"]
        if abs(taxable + cgst + sgst + igst - total) > ROUNDING:
            result.fail(tax_fields, "taxable value plus taxes does not equal the total")
        elif cgst != sgst:
            result.fail(["cgst", "sgst"], "CGST and SGST should be equal")
        elif igst and (cgst or sgst):
            result.fail(["cgst", "sgst", "igst"], "IGST and CGST/SGST on the same invoice")
        elif taxable > 0 and not _plausible_rate(taxable, cgst + sgst + igst):
            result.fail(
                ["cgst", "sgst", "igst"], "tax is not a valid GST rate of the taxable value"
            )
        else:
            result.ok([f for f in tax_fields if f in fields])

    work, retention = amounts.get("work_value"), amounts.get("retention")
    if work is not None and total is not None and retention is not None:
        if abs(work - retention - total) > ROUNDING:
            result.fail(
                ["work_value", "retention", "total_amount"],
                "work value minus retention does not equal the amount payable",
            )
        else:
            result.ok(["work_value", "retention", "total_amount"])

    if period and {"period_from", "period_to"} <= fields.keys():
        start, end = parse_date(fields["period_from"]), parse_date(fields["period_to"])
        if start and end and (start > period[0] or end < period[1]):
            result.fail(
                ["period_from", "period_to"], "statement does not cover the whole requested period"
            )

    number = fields.get("invoice_number") or fields.get("bill_number")
    if (
        number
        and known_invoice_numbers
        and normalise("invoice_number", number) in known_invoice_numbers
    ):
        name = "invoice_number" if "invoice_number" in fields else "bill_number"
        result.fail([name], "duplicate: this number was already received from this party")

    return result


def _plausible_rate(taxable: Decimal, tax: Decimal) -> bool:
    for rate in GST_RATES:
        expected = (taxable * rate / 100).quantize(Decimal("0.01"))
        if abs(expected - tax) <= ROUNDING:
            return True
    return False
