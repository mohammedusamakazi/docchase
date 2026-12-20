from datetime import date

from app.documents.pipeline import DocumentContext, DocumentPipeline
from app.documents.schemas import DocType

OWN = "27AAAAA1111A1Z5"
OTHER = "29BBBBB2222B1Z3"
CTX = DocumentContext(today=date(2026, 12, 2), own_gstins={OWN})


def test_own_gstin_as_buyer_makes_a_purchase_bill() -> None:
    doc_type, fields = DocumentPipeline._resolve(
        DocType.SALES_INVOICE, {"seller_gstin": OTHER, "buyer_gstin": OWN}, CTX
    )
    assert doc_type is DocType.PURCHASE_BILL
    assert fields["supplier_gstin"] == OTHER
    assert "seller_gstin" not in fields


def test_own_gstin_as_seller_makes_a_sales_invoice() -> None:
    doc_type, fields = DocumentPipeline._resolve(
        DocType.PURCHASE_BILL, {"supplier_gstin": OWN, "buyer_gstin": OTHER}, CTX
    )
    assert doc_type is DocType.SALES_INVOICE
    assert fields["seller_gstin"] == OWN


def test_without_own_gstin_the_model_type_stands_and_fields_are_filtered() -> None:
    doc_type, fields = DocumentPipeline._resolve(
        DocType.EXPENSE_RECEIPT,
        {"merchant_name": "Cafe", "total_amount": "120.00", "invoice_number": "X1"},
        DocumentContext(today=date(2026, 12, 2)),
    )
    assert doc_type is DocType.EXPENSE_RECEIPT
    assert fields == {"merchant_name": "Cafe", "total_amount": "120.00"}


def test_fields_decide_the_type_when_the_model_says_other() -> None:
    doc_type, fields = DocumentPipeline._resolve(
        DocType.OTHER,
        {"merchant_name": "Om Fuels", "receipt_date": "2026-11-09", "total_amount": "1450.00"},
        DocumentContext(today=date(2026, 12, 2)),
    )
    assert doc_type is DocType.EXPENSE_RECEIPT
    assert fields["total_amount"] == "1450.00"


def test_a_receipt_with_a_stray_bill_field_stays_a_receipt() -> None:
    doc_type, _ = DocumentPipeline._resolve(
        DocType.OTHER,
        {
            "merchant_name": "Om Fuels",
            "receipt_date": "2026-11-09",
            "bill_number": "R-17",
            "bill_date": "2026-11-09",
            "total_amount": "1450.00",
        },
        DocumentContext(today=date(2026, 12, 2)),
    )
    assert doc_type is DocType.EXPENSE_RECEIPT
