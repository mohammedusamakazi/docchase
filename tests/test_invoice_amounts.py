import pytest

from app.documents.pipeline import _reconcile_amounts
from app.documents.reading import read_file
from app.documents.rules import labelled
from app.documents.validators import normalise
from evals.generator.documents import make_document

AMOUNTS = ("taxable_value", "cgst", "sgst", "igst", "total_amount")
LABELS = {"taxable_value": "286594.00", "igst": "34391.28", "total_amount": "320985.00"}


def test_labels_win_when_only_they_add_up() -> None:
    model = {"taxable_value": "286594.00", "igst": "12.00", "total_amount": "320985.00"}
    assert _reconcile_amounts(model, LABELS) == LABELS


def test_model_stands_when_it_adds_up() -> None:
    model = {"taxable_value": "100.00", "cgst": "9.00", "sgst": "9.00", "total_amount": "118.00"}
    assert _reconcile_amounts(model, LABELS) == {}


def test_nothing_changes_when_neither_adds_up() -> None:
    model = {"taxable_value": "286594.00", "igst": "12.00", "total_amount": "320985.00"}
    wrong_labels = {**LABELS, "total_amount": "999.00"}
    assert _reconcile_amounts(model, wrong_labels) == {}


@pytest.mark.parametrize("kind", ["purchase_bill", "sales_invoice"])
@pytest.mark.parametrize("supplier_seed", [1, 2, 3])  # the generator has three invoice layouts
def test_printed_labels_read_every_invoice_layout(kind: str, supplier_seed: int) -> None:
    generated = make_document(kind, 11, "pdf", supplier_seed=supplier_seed)
    read = read_file(generated.data, generated.media_type)
    found = labelled(read.text)
    expected = {n: normalise(n, generated.truth[n]) for n in AMOUNTS if n in generated.truth}
    got = {n: found.get(n) for n in expected}
    assert got == expected, f"text layer was:\n{read.text}"
