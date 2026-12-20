# 0007 · Plain Python orchestration instead of an agent framework

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Agent frameworks add graph runtimes, memory abstractions and callbacks. Here the workflow is small,
the guardrails are the product, and every decision must be traceable to a line of code.

## Decision
The orchestrator, reply agent and tool loop are plain Python with typed models. The model interface is
a small protocol with two providers (`OllamaProvider`, `ClaudeProvider`) using JSON-schema structured
output.

## Consequences
- Easy to read in an interview and to debug at a customer site; no framework upgrades to chase.
- Features a framework gives for free (tracing UI, persistence helpers) are built where needed (audit
  log, job table).

## Alternatives considered
- **LangGraph / LangChain / CrewAI:** useful for open-ended agents; here they would hide the decisions
  that need to be auditable.
