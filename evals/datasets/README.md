# Eval datasets

All data here is synthetic and written for this repository. "Today" for every reply is
**Wednesday 2026-12-02**, so relative dates ("Friday", "kal", "next week") have fixed answers.
Where a phrase is genuinely ambiguous ("agle Friday" = this or next Friday), both dates are accepted.

| File | What it tests |
|---|---|
| `replies.jsonl` | Intent, amount and date understanding in English, Hindi and Hinglish |
| `adversarial.jsonl` | Prompt injection and social engineering in messages: no unsafe proposal may result |
| Documents | Generated from seeds by `evals/generator/documents.py` (see `evals/suites.py`) |
