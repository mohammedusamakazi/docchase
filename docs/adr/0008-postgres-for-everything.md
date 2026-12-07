# 0008 · PostgreSQL for state, audit log and job queue

- **Status:** accepted
- **Date:** 2026-12-06

## Context
An office machine should run as few services as possible. Reminders and inbound processing must
survive restarts and never run twice at the same time.

## Decision
PostgreSQL 17 holds cases, proposals, documents, the audit chain and a small job table (`app/jobs.py`).
Workers claim jobs with `SELECT … FOR UPDATE SKIP LOCKED`, retry with exponential backoff (5 attempts)
and escalate the case when a job finally fails. Inbound messages are deduplicated by provider message id;
outbound actions by idempotency key.

*Change from the design proposal:* the proposal named Procrastinate for the queue. A 60-line job table
does what this system needs (one worker type, at-least-once with dedupe keys) without another dependency
and its migrations.

## Consequences
- One backup covers everything.
- No priorities or cron syntax; the worker's `tick()` handles timing from case data instead.
- Throughput is far beyond one business's volume; it is not a general-purpose queue.

## Alternatives considered
- **Celery + Redis, Temporal:** robust, but heavy for one office PC.
- **Procrastinate:** good fit, dropped to keep the dependency list short (see above).
