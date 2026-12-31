"""A small durable job queue in PostgreSQL (`FOR UPDATE SKIP LOCKED`).

Webhooks must answer in milliseconds, but reading a document can take a minute on a CPU. So inbound
messages are stored and queued; the worker claims jobs, and several workers never collide. Failed
jobs retry with backoff, then stop as `failed` and the case is escalated to a person.

A worker can also die mid-job (power cut, out of memory, a restart) and never report a failure. So
a claim is a short lease, and the worker holds a row lock while it works. A `running` job with an
expired lease and no lock has lost its worker, and is claimed again. A slow job keeps its lock, so
it never runs twice at once. Leases use real time: the demo clock can jump a month in a minute.
No broker to install: the database the system already has is the queue.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Job

MAX_ATTEMPTS = 5
LEASE = timedelta(minutes=5)  # only has to cover the moment between claim() and start()
UNLEASED_GRACE = timedelta(hours=1)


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
    """Due jobs, plus running jobs whose worker died."""
    clock = datetime.now(UTC)
    # Versions before 0002 claim without a lease or a lock, and one may still be working during an
    # upgrade. Give such a job time to finish, then treat it like any other.
    session.execute(
        update(Job)
        .where(Job.status == "running", Job.locked_until.is_(None))
        .values(locked_until=clock + UNLEASED_GRACE)
    )
    jobs = list(
        session.execute(
            select(Job)
            .where(
                ((Job.status == "queued") & (Job.run_at <= now))
                | ((Job.status == "running") & (Job.locked_until < clock))
            )
            .order_by(Job.run_at, Job.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).scalars()
    )
    for job in jobs:
        job.status = "running"
        job.attempts += 1
        job.locked_until = clock + LEASE
    session.flush()
    return jobs


def start(session: Session, job_id: int, attempt: int) -> Job | None:
    """Lock a claimed job until this transaction ends, which includes the worker dying.

    Returns None if another worker has taken the job over since it was claimed.
    """
    job = session.get(Job, job_id, with_for_update=True)
    if job is None or job.status != "running" or job.attempts != attempt:
        return None
    return job


def attempts_used_up(job: Job) -> bool:
    """True if the worker died on every allowed attempt, so `fail` never had a chance to stop it."""
    return job.attempts > MAX_ATTEMPTS


def complete(job: Job) -> None:
    job.status = "done"
    job.last_error = None
    job.locked_until = None


def fail(job: Job, error: str, now: datetime) -> bool:
    """Record a failure. Returns True if the job will be retried."""
    job.last_error = error[:2000]
    job.locked_until = None
    if job.attempts >= MAX_ATTEMPTS:
        job.status = "failed"
        return False
    job.status = "queued"
    job.run_at = now + timedelta(seconds=30 * 2 ** (job.attempts - 1))
    return True
