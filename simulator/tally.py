"""A small in-memory implementation of the TallyPrime XML requests the connector uses.

Import Data / Vouchers: validates balance, rejects a duplicate REMOTEID with "already exists".
Export Data / Bills Receivable: returns the outstanding bills from the scenario file.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape


class TallyBook:
    def __init__(self) -> None:
        self.vouchers: list[dict[str, Any]] = []
        self.bills: list[dict[str, Any]] = []

    def load_bills(self, bills: list[dict[str, Any]]) -> None:
        self.bills = list(bills)

    def handle(self, xml: str) -> str:
        root = ET.fromstring(xml)
        request = (root.findtext("HEADER/TALLYREQUEST") or "").strip()
        if request == "Import Data":
            return self._import(root)
        if request == "Export Data":
            report = root.findtext(".//REPORTNAME") or ""
            if report == "Bills Receivable":
                return self._bills()
            return "<ENVELOPE></ENVELOPE>"
        return "<RESPONSE><ERRORS>1</ERRORS><LINEERROR>Unknown request</LINEERROR></RESPONSE>"

    def _import(self, root: ET.Element) -> str:
        created = errors = 0
        line_error = ""
        for voucher in root.iter("VOUCHER"):
            remote_id = voucher.get("REMOTEID", "")
            if any(v["remote_id"] == remote_id for v in self.vouchers):
                errors += 1
                line_error = f"Voucher with REMOTEID {remote_id} already exists"
                continue
            lines = [
                (e.findtext("LEDGERNAME", ""), Decimal(e.findtext("AMOUNT", "0")))
                for e in voucher.iter("ALLLEDGERENTRIES.LIST")
            ]
            if sum(amount for _, amount in lines) != 0:
                errors += 1
                line_error = "Voucher totals do not match"
                continue
            self.vouchers.append(
                {
                    "remote_id": remote_id,
                    "type": voucher.get("VCHTYPE"),
                    "date": voucher.findtext("DATE"),
                    "reference": voucher.findtext("REFERENCE"),
                    "party": voucher.findtext("PARTYLEDGERNAME"),
                    "lines": [{"ledger": n, "amount": str(a)} for n, a in lines],
                }
            )
            created += 1
        return (
            f"<RESPONSE><CREATED>{created}</CREATED><ALTERED>0</ALTERED>"
            f"<ERRORS>{errors}</ERRORS><LINEERROR>{escape(line_error)}</LINEERROR>"
            "</RESPONSE>"
        )

    def _bills(self) -> str:
        parts = ["<ENVELOPE>"]
        for bill in self.bills:
            bill_date = date.fromisoformat(str(bill["bill_date"]))
            due = date.fromisoformat(str(bill.get("due_date", bill["bill_date"])))
            parts.append(
                "<BILLFIXED>"
                f"<BILLDATE>{bill_date.day}-{bill_date:%b-%y}</BILLDATE>"
                f"<BILLREF>{escape(str(bill['reference']))}</BILLREF>"
                f"<BILLPARTY>{escape(str(bill['party']))}</BILLPARTY>"
                "</BILLFIXED>"
                f"<BILLCL>-{Decimal(str(bill['amount'])):.2f}</BILLCL>"
                f"<BILLDUE>{due.day}-{due:%b-%y}</BILLDUE>"
            )
        parts.append("</ENVELOPE>")
        return "".join(parts)
