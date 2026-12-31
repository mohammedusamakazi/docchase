"""Background worker: runs the cadence (tick), processes queued jobs, polls e-mail.

Run with `python -m app.worker`. Several workers can run at once; jobs are claimed with
SKIP LOCKED, and a job whose worker died is claimed again (app/jobs.py). `--once` runs a single pass
(used by tests and the simulated month).
"""

from __future__ import annotations

import argparse
import os
import time
import traceback
from pathlib import Path

import structlog

from app import audit, jobs
from app.channels.base import ChannelError
from app.channels.email import EmailChannel
from app.config import get_settings
from app.db import session_scope
from app.domain.actions import Escalate
from app.models import Job, Message
from app.orchestrator import run_job, store_inbound, tick
from app.proposals import propose
from app.services import Services, build_services

log = structlog.get_logger()


def run_once() -> int:
    """One pass. Each job runs in its own transaction so one failure never blocks the rest."""
    done = 0
    with session_scope() as session:
        done += tick(build_services(session))

    settings = get_settings()
    if settings.email_enabled:
        with session_scope() as session:
            svc = build_services(session)
            try:
                for message in EmailChannel(settings).fetch_unseen():
                    store_inbound(svc, message)
            except ChannelError as exc:
                log.warning("email_poll_failed", error=str(exc))

    while True:
        with session_scope() as session:
            svc = build_services(session)
            claimed = jobs.claim(session, svc.now, limit=1)
            if not claimed:
                break
            job_id, attempt = claimed[0].id, claimed[0].attempts
        with session_scope() as session:
            svc = build_services(session)
            job = jobs.start(session, job_id, attempt)
            if job is None:
                continue
            if jobs.attempts_used_up(job):
                log.error("job_abandoned", job=job.id, kind=job.kind, attempts=attempt - 1)
                jobs.fail(job, "the worker stopped during every attempt", svc.now)
                _escalate_failed(svc, job)
                continue
            try:
                with session.begin_nested():
                    run_job(svc, job.kind, job.payload)
                jobs.complete(job)
                done += 1
            except Exception as exc:  # any failure: record, retry later, then hand to a person
                log.error(
                    "job_failed",
                    job=job.id,
                    kind=job.kind,
                    error=str(exc),
                    trace=traceback.format_exc(limit=5),
                )
                if not jobs.fail(job, str(exc), svc.now):
                    _escalate_failed(svc, job)
    return done


def _escalate_failed(svc: Services, job: Job) -> None:
    audit.record(
        svc.session,
        actor="system",
        event="job_failed",
        entity="job",
        entity_id=job.id,
        data={"kind": job.kind, "error": job.last_error},
        now=svc.now,
    )
    message_id = job.payload.get("message_id")
    message = svc.session.get(Message, message_id) if message_id else None
    if message is not None and message.case_id is not None:
        propose(
            svc,
            Escalate(case_id=message.case_id, reason=f"could not process message {message.id}"),
            key=f"escalate:job:{job.id}",
            source="orchestrator",
            rationale="processing failed after retries",
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=20.0)
    args = parser.parse_args()
    if args.once:
        run_once()
        return
    heartbeat = Path(os.environ.get("DOCCHASE_HEARTBEAT", "/tmp/worker-heartbeat"))
    while True:
        try:
            run_once()
            heartbeat.touch()  # the container health check reads this file's age
        except Exception as exc:  # keep the worker alive; the next pass retries
            log.error("worker_pass_failed", error=str(exc))
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
