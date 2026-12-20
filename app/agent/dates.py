"""Promised dates from the words people actually use, resolved in code.

A small model is unreliable at calendar arithmetic ("by Friday" on a Wednesday), so the date is
read from the message itself: English, Hindi and Hinglish words for days, weekdays and dates.
The earliest expression in the message wins ("Statement kal, aur bills Friday tak" -> kal), except
"today" when another date is given: "Paid 10,000 today, balance by the 20th" promises the 20th.
"""

from __future__ import annotations

import calendar
import contextlib
import re
from datetime import date, timedelta

_WEEKDAYS: dict[str, int] = {}
for index, words in enumerate(
    (
        ("monday", "somvar", "सोमवार"),
        ("tuesday", "mangalvar", "मंगलवार"),
        ("wednesday", "budhvar", "बुधवार"),
        ("thursday", "guruvar", "गुरुवार", "बृहस्पतिवार"),
        ("friday", "shukravar", "शुक्रवार"),
        ("saturday", "shanivar", "शनिवार"),
        ("sunday", "ravivar", "रविवार"),
    )
):
    for word in words:
        _WEEKDAYS[word] = index

_MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
_MONTHS |= {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}

# Devanagari words need their own boundaries: "कल" must not match inside "निकला".
_HI_START, _HI_END = r"(?<![\u0900-\u097F])", r"(?![\u0900-\u097F])"
_OFFSETS: tuple[tuple[str, int], ...] = (
    (rf"day after tomorrow|\bparso\b|{_HI_START}परसों{_HI_END}", 2),
    (rf"\btomorrow\b|\bkal\b|{_HI_START}कल{_HI_END}", 1),
    (rf"\btoday\b|\baaj\b|{_HI_START}आज{_HI_END}", 0),
)
_NEXT_WEEK = rf"next week|agle hafte|{_HI_START}अगले हफ्ते{_HI_END}"
_MONTH_END = r"month[- ]end|end of (?:the )?month|mahine ke end"
_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\b")
_DAY_ONLY = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:tareekh|tarikh|तारीख)"
    r"|\b(?:on|by|till|until|before)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b"
)
_WEEKDAY = re.compile(
    r"(?<![\w\u0900-\u097F])("
    + "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
    + r")(?![\w\u0900-\u097F])"
)


def _next_weekday(today: date, weekday: int) -> date:
    return today + timedelta(days=(weekday - today.weekday() - 1) % 7 + 1)


def _day_of_month(today: date, day: int) -> date | None:
    year, month = today.year, today.month
    if day < today.day:
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def resolve(text: str, today: date) -> date | None:
    """The earliest date expression in the text, as a calendar date on or after today."""
    lowered = (text or "").lower()
    found: list[tuple[int, date]] = []
    said_today: list[tuple[int, date]] = []
    for pattern, days in _OFFSETS:
        if match := re.search(pattern, lowered):
            (said_today if days == 0 else found).append(
                (match.start(), today + timedelta(days=days))
            )
    if match := re.search(_NEXT_WEEK, lowered):
        found.append((match.start(), _next_weekday(today, 0)))
    if match := re.search(_MONTH_END, lowered):
        last = calendar.monthrange(today.year, today.month)[1]
        found.append((match.start(), today.replace(day=last)))
    if match := _WEEKDAY.search(lowered):
        found.append((match.start(), _next_weekday(today, _WEEKDAYS[match.group(1)])))
    for match in _DAY_MONTH.finditer(lowered):
        month = _MONTHS.get(match.group(2))
        if month:
            year = today.year + (1 if month < today.month else 0)
            with contextlib.suppress(ValueError):
                found.append((match.start(), date(year, month, int(match.group(1)))))
            break
    if match := _DAY_ONLY.search(lowered):
        resolved = _day_of_month(today, int(match.group(1) or match.group(2)))
        if resolved:
            found.append((match.start(), resolved))
    found = found or said_today  # "today" is the promise only when no other date is given
    return min(found, key=lambda item: item[0])[1] if found else None
