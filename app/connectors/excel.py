"""Excel workbook as a system of record, for businesses that keep their books in a spreadsheet.

Sheet "Outstanding": party | reference | bill_date | due_date | amount
Sheet "Vouchers":    key | date | type | party | reference | ledger | debit | credit | narration
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook

from app.connectors.base import ConnectorError, OutstandingBill, Voucher

VOUCHER_HEADER = [
    "key",
    "date",
    "type",
    "party",
    "reference",
    "ledger",
    "debit",
    "credit",
    "narration",
]


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        return date.fromisoformat(value)
    return None


class ExcelConnector:
    name = "excel"

    def __init__(self, path: Path) -> None:
        self.path = path

    def _workbook(self) -> Workbook:
        if not self.path.exists():
            raise ConnectorError(f"ledger workbook not found: {self.path}")
        return load_workbook(self.path)

    def outstanding_receivables(self) -> list[OutstandingBill]:
        sheet = self._workbook()["Outstanding"]
        bills = []
        for row in sheet.iter_rows(min_row=2, values_only=True):
            party, reference, bill_date, due_date, amount = (list(row) + [None] * 5)[:5]
            if party and amount:
                bills.append(
                    OutstandingBill(
                        str(party),
                        str(reference or ""),
                        _as_date(bill_date),
                        _as_date(due_date),
                        Decimal(str(amount)),
                    )
                )
        return bills

    def post_voucher(self, voucher: Voucher, idempotency_key: str) -> str:
        if not voucher.balanced():
            raise ConnectorError("voucher does not balance; not posted")
        workbook = self._workbook()
        if "Vouchers" not in workbook.sheetnames:
            workbook.create_sheet("Vouchers").append(VOUCHER_HEADER)
        sheet = workbook["Vouchers"]
        if any(row[0] == idempotency_key for row in sheet.iter_rows(min_row=2, values_only=True)):
            return idempotency_key
        for line in voucher.lines:
            sheet.append(
                [
                    idempotency_key,
                    voucher.date.isoformat(),
                    voucher.voucher_type,
                    voucher.party_ledger,
                    voucher.reference,
                    line.ledger,
                    float(line.amount) if line.debit else None,
                    None if line.debit else float(line.amount),
                    voucher.narration,
                ]
            )
        workbook.save(self.path)
        return idempotency_key
