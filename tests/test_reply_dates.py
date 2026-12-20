from datetime import date

import pytest

from app.agent.dates import resolve

WEDNESDAY = date(2026, 12, 2)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Will send the bank statement by Friday.", date(2026, 12, 4)),
        ("Tomorrow without fail.", date(2026, 12, 3)),
        ("कल तक बैंक स्टेटमेंट भेज दूंगा।", date(2026, 12, 3)),
        ("शुक्रवार तक सारे बिल भेज दूंगा।", date(2026, 12, 4)),
        ("Kal pakka bhej dunga statement.", date(2026, 12, 3)),
        ("Monday ko pura payment kar dunga.", date(2026, 12, 7)),
        ("Will clear the dues on 10th December.", date(2026, 12, 10)),
        ("Statement kal, aur bills Friday tak.", date(2026, 12, 3)),
        ("baaki 20 tareekh tak", date(2026, 12, 20)),
        ("next Wednesday", date(2026, 12, 9)),
        ("agle hafte", date(2026, 12, 7)),
    ],
)
def test_resolves_promised_dates(text: str, expected: date) -> None:
    assert resolve(text, WEDNESDAY) == expected


def test_day_already_passed_means_next_month() -> None:
    assert resolve("1 tareekh ko", WEDNESDAY) == date(2027, 1, 1)


def test_no_date_words() -> None:
    assert resolve("Paid 10,000 via NEFT", WEDNESDAY) is None
    assert resolve("निकला नहीं", WEDNESDAY) is None
