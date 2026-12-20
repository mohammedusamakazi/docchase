from app.documents.rules import classify, labelled
from app.documents.validators import gstin_check_char

SELLER = "24ABCDE1234F1Z" + gstin_check_char("24ABCDE1234F1Z")
BUYER = "27PQRSX5678K1Z" + gstin_check_char("27PQRSX5678K1Z")

INVOICE = f"""Shah Steel Traders
TAX INVOICE
GSTIN: {SELLER}
Invoice No.: SST/1203/26-27
Invoice Date: 14/11/2026
Buyer GSTIN: {BUYER}
Description Qty Rate Amount
Steel Rods 4 1,250.00 5,000.00
Taxable Value Rs 5,000.00
IGST @ 18% Rs 900.00
Grand Total Rs 5,900.00
"""

STATEMENT = """Kaveri Co-operative Bank
Account No: XXXXXXXX4821
Statement Period: 01/11/2026 to 30/11/2026
Opening Balance: Rs 1,20,000.00
03/11/2026 Rent -25,000.00 95,000.00
Closing Balance: Rs 95,000.00
"""

RECEIPT = """Om Fuels
CASH RECEIPT
Date: 09/11/2026
Towards: Fuel
Total: Rs 1,450.00
"""


def test_invoice_labels() -> None:
    fields = labelled(INVOICE)
    assert classify(INVOICE) == "purchase_bill"
    assert fields["supplier_gstin"] == SELLER
    assert fields["buyer_gstin"] == BUYER
    assert fields["invoice_number"] == "SST/1203/26-27"
    assert fields["invoice_date"] == "2026-11-14"
    assert fields["taxable_value"] == "5000.00"
    assert fields["igst"] == "900.00"
    assert fields["total_amount"] == "5900.00"


def test_sub_total_is_not_the_total() -> None:
    fields = labelled("Sub Total Rs 100.00\nCGST @ 9% Rs 9.00\nSGST @ 9% Rs 9.00\nTotal Rs 118.00")
    assert fields["taxable_value"] == "100.00"
    assert fields["total_amount"] == "118.00"


def test_bank_statement_labels() -> None:
    fields = labelled(STATEMENT)
    assert classify(STATEMENT) == "bank_statement"
    assert fields["period_from"] == "2026-11-01"
    assert fields["period_to"] == "2026-11-30"
    assert fields["opening_balance"] == "120000.00"
    assert fields["closing_balance"] == "95000.00"
    assert fields["account_last4"] == "4821"


def test_receipt_labels() -> None:
    fields = labelled(RECEIPT)
    assert classify(RECEIPT) == "expense_receipt"
    assert fields["receipt_date"] == "2026-11-09"
    assert fields["total_amount"] == "1450.00"


def test_ambiguous_label_is_skipped() -> None:
    assert "total_amount" not in labelled("Grand Total Rs 10.00\nGrand Total Rs 12.00")


def test_amount_on_the_line_after_its_label() -> None:
    fields = labelled(
        "Sub Total\nRs 286,594.00\nIGST @ 12%\nRs 34,391.28\nGrand Total\nRs 320,985.00"
    )
    assert fields["taxable_value"] == "286594.00"
    assert fields["igst"] == "34391.28"
    assert fields["total_amount"] == "320985.00"
