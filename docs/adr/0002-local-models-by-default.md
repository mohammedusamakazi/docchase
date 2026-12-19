# 0002 · Local open-weight models by default; Claude opt-in through the business's own cloud

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Documents and replies need a language model only when they are messy. The firms most likely to use
this will not accept documents leaving the office by default, and many have no AI account at all.

## Decision
All model calls go through `ModelRouter` (`app/ai/router.py`). The default provider is Ollama on the same
machine (`qwen3:8b` for text, `qwen3-vl:8b-instruct` for images; smaller models in CI). Claude (Sonnet 5.5 for hard
documents, Haiku 5.5 for replies) is available only when the owner sets `DOCCHASE_CLOUD_ENABLED=true`, through
the direct API, Amazon Bedrock or Google Vertex AI in the business's own account. Cloud calls are a
second route for uncertain items only, text is masked first, and daily and monthly spend caps apply.

## Consequences
- Works offline except for WhatsApp and e-mail; no per-document fees in the default mode.
- Local models are weaker, so more items go to review. The evals measure this per model profile
  (`evals/gates.yaml`) so the owner can choose with evidence.
- Images are sent unmasked when the cloud route is on; this is why it is opt-in and documented in
  [privacy](../privacy.md).

## Alternatives considered
- **Cloud model by default:** best accuracy, but a non-starter for the target users.
- **vLLM:** faster serving, but it needs a GPU server; Ollama runs on CPU or GPU with one command.
