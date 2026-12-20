"""Personal-data masking for logs, the audit trail and any (opt-in) cloud call.

Uses Microsoft Presidio with recognisers for Indian identifiers (PAN, Aadhaar, mobile numbers,
bank account numbers, IFSC) plus Presidio's built-in e-mail and person recognisers. If Presidio or
its language model is not installed, a regex-only masker with the same Indian patterns is used, so
masking never silently turns off.

GSTINs and amounts are business identifiers needed for matching and are not masked.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Protocol

_PATTERNS: dict[str, str] = {
    "IN_AADHAAR": r"\b[2-9]\d{3}\s?\d{4}\s?\d{4}\b",
    "IN_PAN": r"\b[A-Z]{5}\d{4}[A-Z]\b",
    "IN_PHONE": r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b",
    "IN_IFSC": r"\b[A-Z]{4}0[A-Z0-9]{6}\b",
    "BANK_ACCOUNT": r"\b\d{9,18}\b",
    "EMAIL_ADDRESS": r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b",
}
# Keys whose values are never masked: identifiers the system needs to work.
_KEEP_KEYS = frozenset(
    {
        "gstin",
        "supplier_gstin",
        "buyer_gstin",
        "invoice_number",
        "amount",
        "total_amount",
        "taxable_value",
        "cgst",
        "sgst",
        "igst",
        "hash",
        "sha256",
        "idempotency_key",
        "short_code",
    }
)


class Masker(Protocol):
    def mask(self, text: str) -> str: ...


class RegexMasker:
    def __init__(self) -> None:
        self._compiled = [(name, re.compile(p)) for name, p in _PATTERNS.items()]

    def mask(self, text: str) -> str:
        for name, pattern in self._compiled:
            text = pattern.sub(f"<{name}>", text)
        return text


class PresidioMasker:
    def __init__(self) -> None:
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_anonymizer import AnonymizerEngine

        nlp = NlpEngineProvider(
            nlp_configuration={
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
            }
        ).create_engine()
        self._analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
        for name, regex in _PATTERNS.items():
            if name == "EMAIL_ADDRESS":
                continue  # built in
            self._analyzer.registry.add_recognizer(
                PatternRecognizer(supported_entity=name, patterns=[Pattern(name, regex, 0.6)])
            )
        self._entities = [*_PATTERNS.keys(), "PERSON"]
        self._anonymizer = AnonymizerEngine()

    def mask(self, text: str) -> str:
        results = self._analyzer.analyze(text=text, language="en", entities=self._entities)
        return self._anonymizer.anonymize(text=text, analyzer_results=results).text  # type: ignore[arg-type]


@lru_cache
def masker() -> Masker:
    try:
        return PresidioMasker()
    except Exception:  # Presidio or the spaCy model is not installed
        return RegexMasker()


def mask_text(text: str) -> str:
    return masker().mask(text) if text else text


def mask_payload(value: Any, key: str = "") -> Any:
    """Recursively mask strings in a JSON-like payload, keeping business identifiers."""
    if key in _KEEP_KEYS:
        return value
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: mask_payload(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_payload(v, key) for v in value]
    return value
