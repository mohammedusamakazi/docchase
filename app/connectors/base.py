"""System-of-record interface (Tally, Excel, ...) and voucher drafting."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from app.config import LedgerSpec
from app.documents.validators import parse_amount, parse_date


class ConnectorError(RuntimeError):
    pass


@dataclass(frozen=True)
class OutstandingBill:
    party_ledger: str
    reference: str
    bill_date: date | None
    due_date: date | None
    amount: Decimal  # still unpaid


@dataclass(frozen=True)
class VoucherLine:
    ledger: str
    amount: Decimal  # always positive
    debit: bool


@dataclass
class Voucher:
    voucher_type: str  # Purchase | Journal | Receipt
    date: dt.date
    party_ledger: str
    reference: str
    narration: str
    lines: list[VoucherLine] = field(default_factory=list)

    def balanced(self) -> bool:
        debit = sum((line.amount for line in self.lines if line.debit), Decimal("0"))
        credit = sum((line.amount for line in self.lines if not line.debit), Decimal("0"))
        return debit == credit and debit > 0

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["date"] = self.date.isoformat()
        data["lines"] = [
            {"ledger": line.ledger, "amount": str(line.amount), "debit": line.debit}
            for line in self.lines
        ]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Voucher:
        return cls(
            voucher_type=data["voucher_type"],
            date=date.fromisoformat(data["date"]),
            party_ledger=data["party_ledger"],
            reference=data["reference"],
            narration=data.get("narration", ""),
            lines=[
                VoucherLine(line["ledger"], Decimal(line["amount"]), bool(line["debit"]))
                for line in data["lines"]
            ],
        )


class LedgerConnector(Protocol):
    name: str

    def outstanding_receivables(self) -> list[OutstandingBill]: ...

    def post_voucher(self, voucher: Voucher, idempotency_key: str) -> str:
        """Create the voucher once. Posting the same key twice must not create a second one."""
        ...


def draft_purchase_voucher(fields: dict[str, str], party_ledger: str, spec: LedgerSpec) -> Voucher:
    """Purchase voucher from a checked purchase bill: Dr purchase + input tax, Cr supplier."""
    taxable = parse_amount(fields.get("taxable_value")) or Decimal("0")
    total = parse_amount(fields.get("total_amount"))
    voucher_date = parse_date(fields.get("invoice_date"))
    if total is None or voucher_date is None:
        raise ConnectorError("a voucher needs the total amount and the invoice date")
    lines: list[VoucherLine] = []
    if taxable:
        lines.append(VoucherLine(spec.purchase_ledger, taxable, debit=True))
    for name, ledger in (
        ("cgst", spec.cgst_ledger),
        ("sgst", spec.sgst_ledger),
        ("igst", spec.igst_ledger),
    ):
        amount = parse_amount(fields.get(name))
        if amount:
            lines.append(VoucherLine(ledger, amount, debit=True))
    if not lines:
        lines.append(VoucherLine(spec.purchase_ledger, total, debit=True))
    difference = total - sum((line.amount for line in lines), Decimal("0"))
    if difference:
        lines.append(VoucherLine("Round Off", abs(difference), debit=difference > 0))
    lines.append(VoucherLine(party_ledger, total, debit=False))
    voucher = Voucher(
        voucher_type="Purchase",
        date=voucher_date,
        party_ledger=party_ledger,
        reference=fields.get("invoice_number", ""),
        narration=f"Bill {fields.get('invoice_number', '')} from {party_ledger}",
        lines=lines,
    )
    if not voucher.balanced():
        raise ConnectorError("drafted voucher does not balance")
    return voucher
