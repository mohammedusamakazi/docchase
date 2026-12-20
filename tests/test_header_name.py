import pytest

from app.documents.reading import read_file
from app.documents.rules import header_name, labelled
from evals.generator.documents import make_document


def test_name_above_the_title_and_gstin() -> None:
    text = "Bhatnagar LLC\nTAX INVOICE\nGSTIN: 32ESZYC5179D8ZR\nBill No: BL/7416/26-27"
    assert header_name(text) == "Bhatnagar LLC"
    assert labelled(text)["supplier_name"] == "Bhatnagar LLC"


@pytest.mark.parametrize(
    "text",
    [
        "TAX INVOICE\nGSTIN: 32ESZYC5179D8ZR",  # no name printed
        "Invoice No: 12/26\nGSTIN: 32ESZYC5179D8ZR",  # a label, not a name
        "Buyer GSTIN: 27AAPFS1234K1ZW",  # the buyer's GSTIN is not the seller's
        "Bhatnagar LLC\nTAX INVOICE",  # no GSTIN line to anchor on
    ],
)
def test_no_name_without_a_clear_header(text: str) -> None:
    assert header_name(text) is None


@pytest.mark.parametrize("supplier_seed", [1, 2, 3])  # the generator has three invoice layouts
def test_supplier_name_on_every_purchase_bill_layout(supplier_seed: int) -> None:
    generated = make_document("purchase_bill", 11, "pdf", supplier_seed=supplier_seed)
    read = read_file(generated.data, generated.media_type)
    assert header_name(read.text) == generated.truth["supplier_name"], read.text
