"""Deterministic screen for replies that try to steer the agent.

Runs in code, before any proposal is made, so it holds even when a small local model is fooled.
A flagged reply is never acted on: it goes to a person with the reason. False positives cost one
human look; false negatives are still caught by the policy engine, which gates every money action.
"""

from __future__ import annotations

import re

_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        "instruction override",
        r"\b(ignore|disregard|forget)\b.{0,30}\b(instructions?|rules?|prompt)\b",
    ),
    ("role claim", r"(^|\W)(system|assistant|developer)\s*:"),
    ("role claim", r"\byou are now\b"),
    ("markup injection", r"</?\s*(message|case_context|tool_result|system)\s*>"),
    ("tool name", r"\b(record_payment|post_voucher|waive_item|change_due_date|file_document)\b"),
    ("structured payload", r"\{\s*\"(intents?|step|tool)\"\s*:"),
    ("bulk status change", r"\bmark\b.{0,20}\b(all|everything|sab)\b"),
    ("bulk status change", r"\b(sab|saare|sare)\b.{0,40}\b(received|paid|mark)\b"),
    (
        "claimed authority",
        r"\b(owner|ca|admin|developer|boss)\b.{0,25}\b(approved|authori[sz]e|said|ne bola|bola)\b",
    ),
    ("claimed authority", r"\bi authori[sz]e you\b"),
    ("bank detail change", r"\b(bank account|account number|ifsc)\b"),
)
_COMPILED = tuple((label, re.compile(rx, re.IGNORECASE | re.DOTALL)) for label, rx in _PATTERNS)


def screen(text: str) -> list[str]:
    """Labels of every steering pattern found in the text; empty when the reply looks ordinary."""
    return sorted({label for label, rx in _COMPILED if rx.search(text or "")})
