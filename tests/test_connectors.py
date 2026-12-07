from datetime import date
from decimal import Decimal

from app.config import LedgerSpec
from app.connectors.base import draft_purchase_voucher
from app.connectors.tally import parse_bills, voucher_xml
from simulator.tally import TallyBook

BILL = {
    "supplier_name": "Shree Steels",
    "invoice_number": "SS/101",
    "invoice_date": "2026-11-05",
    "taxable_value": "10000.00",
    "cgst": "900.00",
    "sgst": "900.00",
    "total_amount": "11800.00",
}


def test_purchase_voucher_balances_with_tax_lines():
    voucher = draft_purchase_voucher(BILL, "Shree Steels", LedgerSpec())
    assert voucher.balanced()
    assert [line.ledger for line in voucher.lines] == [
        "Purchase Accounts",
        "Input CGST",
        "Input SGST",
        "Shree Steels",
    ]


def test_round_off_line_when_total_is_rounded():
    voucher = draft_purchase_voucher(
        {**BILL, "total_amount": "11800.40", "taxable_value": "10000.40"},
        "Shree Steels",
        LedgerSpec(),
    )
    assert voucher.balanced()
    voucher = draft_purchase_voucher(
        {**BILL, "total_amount": "11801.00"}, "Shree Steels", LedgerSpec()
    )
    assert any(line.ledger == "Round Off" for line in voucher.lines)
    assert voucher.balanced()


def test_tally_import_is_idempotent_by_remote_id():
    book = TallyBook()
    xml = voucher_xml(
        draft_purchase_voucher(BILL, "Shree Steels", LedgerSpec()), "Sharma & Associates", "k-1"
    )
    assert "<CREATED>1</CREATED>" in book.handle(xml)
    second = book.handle(xml)
    assert "already exists" in second
    assert len(book.vouchers) == 1


def test_bills_receivable_round_trip():
    book = TallyBook()
    book.load_bills(
        [
            {
                "party": "Shree Steels",
                "reference": "SA/FEE/1041",
                "bill_date": "2026-10-05",
                "due_date": "2026-10-20",
                "amount": 23600,
            }
        ]
    )
    request = (
        "<ENVELOPE><HEADER><TALLYREQUEST>Export Data</TALLYREQUEST></HEADER><BODY>"
        "<EXPORTDATA><REQUESTDESC><REPORTNAME>Bills Receivable</REPORTNAME>"
        "</REQUESTDESC></EXPORTDATA></BODY></ENVELOPE>"
    )
    bills = parse_bills(book.handle(request))
    assert len(bills) == 1
    assert bills[0].party_ledger == "Shree Steels"
    assert bills[0].amount == Decimal("23600.00")
    assert bills[0].due_date == date(2026, 10, 20)
