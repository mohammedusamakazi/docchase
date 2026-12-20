# 0011 · Synthetic data only; document generator with degradation for evals

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Evals need hundreds of realistic Indian business documents with exact ground truth. Real documents
contain personal and financial data and cannot be in a public repository.

## Decision
`evals/generator/documents.py` renders purchase bills, sales invoices, bank statements, receipts and
contractor RA bills from seeds, with valid GSTIN checksums, consistent GST maths, some e-invoice QR codes,
and four renders: clean PDF, greyscale scan, phone photo (tilt, shadow, blur, heavy JPEG) and a
hand-filled imitation. Reply and attack datasets are hand-written. Nothing real is used anywhere.

## Consequences
- Reproducible: same seed, same document, same truth.
- Synthetic documents are cleaner than reality. Onboarding therefore includes an accuracy check on 20–50
  of the business's own documents before any autonomy is raised ([onboarding](../onboarding.md)).

## Alternatives considered
- **Public invoice datasets:** few Indian GST documents, unclear licences, and possible personal data.
