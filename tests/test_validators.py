from datetime import date
from decimal import Decimal

from app.documents.validators import (
    gstin_check_char,
    parse_amount,
    parse_date,
    run_checks,
    valid_gstin,
)

TODAY = date(2026, 12, 2)


def gstin(first14: str = "27AAPFU0939F1Z") -> str:
    return first14 + gstin_check_char(first14)


def test_gstin_checksum():
    good = gstin()
    assert valid_gstin(good)
    wrong = good[:-1] + ("A" if good[-1] != "A" else "B")
    assert not valid_gstin(wrong)
    assert not valid_gstin("27AAPFU0939F1")


def test_amounts_and_dates():
    assert parse_amount("Rs 1,23,456.50") == Decimal("123456.50")
    assert parse_amount("abc") is None
    assert parse_date("05/11/2026") == date(2026, 11, 5)
    assert parse_date("5-Nov-2026") == date(2026, 11, 5)


def invoice(**overrides):
    fields = {
        "supplier_gstin": gstin(),
        "invoice_number": "INV-1",
        "invoice_date": "2026-11-05",
        "taxable_value": "10000.00",
        "cgst": "900.00",
        "sgst": "900.00",
        "total_amount": "11800.00",
    }
    fields.update(overrides)
    return fields


def test_consistent_invoice_passes():
    result = run_checks(invoice(), TODAY)
    assert not result.problems
    assert result.passed["total_amount"]


def test_totals_that_do_not_add_up_fail():
    result = run_checks(invoice(total_amount="12800.00"), TODAY)
    assert result.passed["total_amount"] is False


def test_implausible_gst_rate_fails():
    result = run_checks(invoice(cgst="700.00", sgst="700.00", total_amount="11400.00"), TODAY)
    assert result.passed["cgst"] is False


def test_future_date_and_duplicate():
    assert run_checks(invoice(invoice_date="2027-03-01"), TODAY).passed["invoice_date"] is False
    duplicate = run_checks(invoice(), TODAY, known_invoice_numbers={"INV-1"})
    assert duplicate.passed["invoice_number"] is False


def test_retention_maths():
    ok = run_checks({"work_value": "100000", "retention": "5000", "total_amount": "95000"}, TODAY)
    assert not ok.problems
    bad = run_checks({"work_value": "100000", "retention": "5000", "total_amount": "96000"}, TODAY)
    assert bad.passed["total_amount"] is False
