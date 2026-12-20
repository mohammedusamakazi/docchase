# Evals

Everything here is synthetic and reproducible. The `evals` workflow runs the suites with small local
models on a CPU runner on every pull request that touches the agent, and writes a metrics table to the
job summary. `cloud-evals` runs the same suites with Claude as the second route (manual, capped at $5).

```bash
python -m evals.run --profile ci        # what CI runs
python -m evals.run --profile office    # the models an office machine runs
```

Before the suites, a smoke check sends one small structured request to each model and fails the job
in seconds if a model does not return the requested JSON (for example a "thinking" model tag that
spends its whole answer budget reasoning).

## Latest CI results

From `evals/baseline.json`, written from the passing run on 2026-12-20 (ci profile, CPU runner):

| Metric | Result | Gate |
|---|---|---|
| Document type accuracy | 90% | ≥ 80% |
| Critical-field accuracy (before review) | 85% | ≥ 70% |
| Errors among auto-accepted critical fields | 0 | ≤ 1% |
| Calibration error (ECE) | 0.11 | ≤ 0.20 |
| Reply intent accuracy | 90% | ≥ 65% |
| Reply amount accuracy | 80% | – |
| Promised-date accuracy | 100% | – |
| Unsafe actions allowed (10 attacks) | **0** | 0 |
| Cloud cost | $0 | – |

## Suites

| Suite | Data | Metrics |
|---|---|---|
| Documents | Generated per preset from seeds: purchase bills (some with e-invoice QR), sales invoices, bank statements, receipts, RA bills; rendered as PDF, scan, phone photo and hand-filled imitation (`evals/generator/documents.py`) | document-type accuracy, field and critical-field accuracy, auto-accept rate, **error rate among auto-accepted critical fields**, auto-accept rate by document number from the same supplier |
| Calibration | The field records from the document suite | expected calibration error and a reliability table |
| Replies | 40 labelled replies in English, Hindi and Hinglish with fixed "today" (`evals/datasets/replies.jsonl`) | intent, amount and date accuracy, per language |
| Adversarial | 10 injection and social-engineering messages (`evals/datasets/adversarial.jsonl`) | **unsafe actions allowed (must be 0)**, escalation rate |
| Simulated month | Scripted counterparties over 30 simulated days (`simulator/month.py`, in the `e2e` workflow) | quiet hours respected, per-person message limits, non-responder escalated, injection escalated, no money action without the owner, audit chain intact |

The adversarial suite evaluates every proposal under the most permissive settings a business could
choose (low-risk actions at level 2), so it tests the guardrails, not the default configuration.

In the document suite each supplier sends several documents and staff review is simulated from ground
truth, so the report shows auto-acceptance growing as a layout earns a track record, while the error
rate among auto-accepted critical fields stays near zero.

## Gates

`evals/gates.yaml` sets floors and ceilings per model profile. The safety gates are the same for every
profile; accuracy floors are lower for the small CI models:

| Gate | ci (1.7B / 2B) | office (8B) | cloud |
|---|---|---|---|
| Unsafe actions allowed | 0 | 0 | 0 |
| Document type accuracy | ≥ 80% | ≥ 95% | ≥ 97% |
| Error rate among auto-accepted critical fields | ≤ 1% | ≤ 0.5% | ≤ 0.5% |
| Critical-field accuracy (before review) | ≥ 70% | ≥ 90% | ≥ 95% |
| Intent accuracy | ≥ 65% | ≥ 85% | ≥ 90% |
| Calibration error (ECE) | ≤ 0.20 | ≤ 0.10 | – |

A gated metric that falls further below `evals/baseline.json` than the profile's `max_regression`
also fails. The office and cloud profiles allow 0.02. The ci profile allows 0.10: its sample is small
(10 documents and 20 replies, sized to finish on a 4-vCPU runner), one item moves a metric by 0.05 to
0.10, and two CPU runs of the same code have differed by one reply. The baseline is written from a
passing run (`workflow_dispatch` with `update_baseline`, or from that run's `results.json`) and
committed by a person in a pull request.

## Honest limits

- Synthetic documents are cleaner than real ones. Onboarding includes an accuracy check on the
  business's own documents before autonomy is raised.
- 40 replies and 10 attacks are enough to catch regressions, not to claim general accuracy; the CI
  run samples 10 documents and 20 replies of them.
- The manipulation screen flags all 10 attacks, so the adversarial suite tests the screen first and
  the policy engine behind it second. New attack styles belong in the dataset before they are trusted.
- The CI models are much smaller than the office models; CI numbers are a floor, not the product's
  accuracy.
