"""TallyPrime through its XML-over-HTTP interface.

Enable it in Tally: F1 > Settings > Connectivity.

Tally runs on the same office machine, so this traffic never leaves it.
Vouchers carry the idempotency key as REMOTEID, which Tally keeps unique: a retried post is
rejected as "already exists", which the connector treats as success, so it never creates a
duplicate.

Verified against the simulator's implementation of this interface (simulator/tally.py). Check the
request formats against your TallyPrime release before going live (docs/onboarding.md).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import httpx

from app.connectors.base import ConnectorError, OutstandingBill, Voucher


def _tally_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def _parse_tally_date(text: str | None) -> date | None:
    if not text:
        return None
    for fmt in ("%d-%b-%y", "%d-%b-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def voucher_xml(voucher: Voucher, company: str, remote_id: str) -> str:
    entries = []
    for line in voucher.lines:
        # Tally import convention: debits are "deemed positive" with a negative amount.
        amount = -line.amount if line.debit else line.amount
        entries.append(
            "<ALLLEDGERENTRIES.LIST>"
            f"<LEDGERNAME>{escape(line.ledger)}</LEDGERNAME>"
            f"<ISDEEMEDPOSITIVE>{'Yes' if line.debit else 'No'}</ISDEEMEDPOSITIVE>"
            f"<AMOUNT>{amount:.2f}</AMOUNT>"
            "</ALLLEDGERENTRIES.LIST>"
        )
    return (
        "<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>"
        "<REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME><STATICVARIABLES>"
        f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>"
        "</STATICVARIABLES></REQUESTDESC><REQUESTDATA>"
        '<TALLYMESSAGE xmlns:UDF="TallyUDF">'
        f'<VOUCHER REMOTEID="{escape(remote_id)}" VCHTYPE="{escape(voucher.voucher_type)}" '
        'ACTION="Create">'
        f"<DATE>{_tally_date(voucher.date)}</DATE>"
        f"<VOUCHERTYPENAME>{escape(voucher.voucher_type)}</VOUCHERTYPENAME>"
        f"<REFERENCE>{escape(voucher.reference)}</REFERENCE>"
        f"<PARTYLEDGERNAME>{escape(voucher.party_ledger)}</PARTYLEDGERNAME>"
        f"<NARRATION>{escape(voucher.narration)}</NARRATION>"
        + "".join(entries)
        + "</VOUCHER></TALLYMESSAGE></REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"
    )


def _export_request(report: str, company: str, extra: str = "") -> str:
    return (
        "<ENVELOPE><HEADER><TALLYREQUEST>Export Data</TALLYREQUEST></HEADER><BODY><EXPORTDATA>"
        f"<REQUESTDESC><REPORTNAME>{escape(report)}</REPORTNAME><STATICVARIABLES>"
        "<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>"
        f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>{extra}"
        "</STATICVARIABLES></REQUESTDESC></EXPORTDATA></BODY></ENVELOPE>"
    )


def parse_bills(xml: str) -> list[OutstandingBill]:
    """Parse the 'Bills Receivable' export: BILLFIXED groups followed by BILLCL / BILLDUE."""
    root = ET.fromstring(xml)
    bills: list[OutstandingBill] = []
    current: dict[str, str] = {}

    def flush() -> None:
        if current.get("party") and current.get("amount"):
            bills.append(
                OutstandingBill(
                    party_ledger=current["party"],
                    reference=current.get("ref", ""),
                    bill_date=_parse_tally_date(current.get("date")),
                    due_date=_parse_tally_date(current.get("due")),
                    amount=abs(Decimal(re.sub(r"[^\d.\-]", "", current["amount"]))),
                )
            )

    for element in root.iter():
        if element.tag == "BILLFIXED":
            flush()
            current = {
                "date": element.findtext("BILLDATE", ""),
                "ref": element.findtext("BILLREF", ""),
                "party": element.findtext("BILLPARTY", ""),
            }
        elif element.tag == "BILLCL":
            current["amount"] = element.text or "0"
        elif element.tag == "BILLDUE":
            current["due"] = element.text or ""
    flush()
    return bills


class TallyConnector:
    name = "tally"

    def __init__(self, url: str, company: str, client: httpx.Client | None = None) -> None:
        self.company = company
        self._client = client or httpx.Client(base_url=url, timeout=30)

    def _request(self, xml: str) -> str:
        try:
            response = self._client.post(
                "/", content=xml.encode("utf-8"), headers={"Content-Type": "text/xml"}
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ConnectorError(f"Tally is not reachable: {exc}") from exc
        return response.text

    def outstanding_receivables(self) -> list[OutstandingBill]:
        return parse_bills(self._request(_export_request("Bills Receivable", self.company)))

    def post_voucher(self, voucher: Voucher, idempotency_key: str) -> str:
        if not voucher.balanced():
            raise ConnectorError("voucher does not balance; not posted")
        reply = ET.fromstring(self._request(voucher_xml(voucher, self.company, idempotency_key)))
        created = int(reply.findtext(".//CREATED", "0") or 0)
        errors = int(reply.findtext(".//ERRORS", "0") or 0)
        detail = reply.findtext(".//LINEERROR", "") or ""
        if errors and "already exist" in detail.lower():
            return idempotency_key  # REMOTEID is unique in Tally: this is a retry of a done post
        if errors or not created:
            raise ConnectorError(f"Tally rejected the voucher: {detail or 'unknown error'}")
        return idempotency_key
