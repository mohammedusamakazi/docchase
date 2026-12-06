"""Document types, their fields, and which fields are critical.

The model is asked for a flat list of name/value strings (one schema for every document type and
every provider). Code then parses and validates the values, so a model can never put a number into
the system that the validators have not checked.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class DocType(StrEnum):
    PURCHASE_BILL = "purchase_bill"
    SALES_INVOICE = "sales_invoice"
    EXPENSE_RECEIPT = "expense_receipt"
    BANK_STATEMENT = "bank_statement"
    DELIVERY_CHALLAN = "delivery_challan"
    RA_BILL = "ra_bill"  # running-account bill from a subcontractor
    OTHER = "other"


FIELDS: dict[DocType, list[str]] = {
    DocType.PURCHASE_BILL: [
        "supplier_name",
        "supplier_gstin",
        "buyer_gstin",
        "invoice_number",
        "invoice_date",
        "taxable_value",
        "cgst",
        "sgst",
        "igst",
        "total_amount",
    ],
    DocType.SALES_INVOICE: [
        "customer_name",
        "seller_gstin",
        "buyer_gstin",
        "invoice_number",
        "invoice_date",
        "taxable_value",
        "cgst",
        "sgst",
        "igst",
        "total_amount",
    ],
    DocType.EXPENSE_RECEIPT: ["merchant_name", "receipt_date", "total_amount", "category"],
    DocType.BANK_STATEMENT: [
        "bank_name",
        "account_last4",
        "period_from",
        "period_to",
        "opening_balance",
        "closing_balance",
    ],
    DocType.DELIVERY_CHALLAN: ["supplier_name", "challan_number", "challan_date", "item_count"],
    DocType.RA_BILL: [
        "contractor_name",
        "bill_number",
        "bill_date",
        "work_value",
        "retention",
        "total_amount",
    ],
    DocType.OTHER: [],
}

# Wrong values here cost money or break a filing, so they need the highest confidence.
CRITICAL_FIELDS = frozenset(
    {
        "supplier_gstin",
        "seller_gstin",
        "buyer_gstin",
        "invoice_number",
        "invoice_date",
        "taxable_value",
        "cgst",
        "sgst",
        "igst",
        "total_amount",
        "bill_number",
        "bill_date",
        "work_value",
        "retention",
        "receipt_date",
        "period_from",
        "period_to",
        "closing_balance",
    }
)

AMOUNT_FIELDS = frozenset(
    {
        "taxable_value",
        "cgst",
        "sgst",
        "igst",
        "total_amount",
        "opening_balance",
        "closing_balance",
        "work_value",
        "retention",
    }
)
DATE_FIELDS = frozenset(
    {
        "invoice_date",
        "receipt_date",
        "period_from",
        "period_to",
        "challan_date",
        "bill_date",
    }
)
GSTIN_FIELDS = frozenset({"supplier_gstin", "seller_gstin", "buyer_gstin"})

ALL_FIELD_NAMES = sorted({f for fields in FIELDS.values() for f in fields})

EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "document_type": {"type": "string", "enum": [t.value for t in DocType]},
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": ALL_FIELD_NAMES},
                    "value": {"type": "string"},
                },
                "required": ["name", "value"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["document_type", "fields"],
    "additionalProperties": False,
}
