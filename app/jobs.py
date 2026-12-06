"""A small durable job queue in PostgreSQL (`FOR UPDATE SKIP LOCKED`).

Webhooks must answer in milliseconds, but reading a document can take a minute on a CPU. So inbound
messages are stored and queued; the worker claims jobs, and several workers never collide. Failed
jobs retry with backoff, then stop as `failed` and the case is escalated to a person.
No broker to install: the database the system already has is the queue.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job

MAX_ATTEMPTS = 5


def enqueue(
    session: Session,
    kind: str,
    payload: dict[str, Any],
    run_at: datetime,
    dedupe_key: str | None = None,
) -> Job | None:
    if dedupe_key and session.execute(select(Job.id).where(Job.dedupe_key == dedupe_key)).first():
        return None
    job = Job(kind=kind, payload=payload, run_at=run_at, dedupe_key=dedupe_key)
    session.add(job)
    session.flush()
    return job


def claim(session: Session, now: datetime, limit: int = 5) -> list[Job]:
    jobs = list(
        session.execute(
            select(Job)
            .where(Job.status == "queued", Job.run_at <= now)
            .order_by(Job.run_at, Job.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).scalars()
    )
    for job in jobs:
        job.status = "running"
        job.attempts += 1
    session.flush()
    return jobs


def complete(job: Job) -> None:
    job.status = "done"
    job.last_error = None


def fail(job: Job, error: str, now: datetime) -> bool:
    """Record a failure. Returns True if the job will be retried."""
    job.last_error = error[:2000]
    if job.attempts >= MAX_ATTEMPTS:
        job.status = "failed"
        return False
    job.status = "queued"
    job.run_at = now + timedelta(seconds=30 * 2 ** (job.attempts - 1))
    return True
