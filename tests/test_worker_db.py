"""A worker can die at any moment; its job must not. Needs PostgreSQL, like test_audit_db.py."""

import os
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select

from app import jobs, worker
from app.db import session_scope
from app.models import AuditEntry, Case, Counterparty, Job, Message, Proposal

pytestmark = pytest.mark.db

# A separate process, killed with SIGKILL halfway through a job: no exception handler runs.
KILLED_MID_JOB = """
import os, signal
from app import worker
worker.run_job = lambda *args: os.kill(os.getpid(), signal.SIGKILL)
worker.run_once()
"""


@pytest.fixture(autouse=True)
def empty_queue():
    # These tests run the worker and clear the queue, so never let them loose on real data.
    with session_scope() as session:
        for table in (Job, Case):
            assert session.scalar(select(func.count()).select_from(table)) == 0, (
                "use a test database"
            )
    yield
    with session_scope() as session:
        session.execute(delete(Job))


@pytest.fixture
def handled(monkeypatch) -> list[dict]:
    """The jobs a healthy worker processed."""
    seen: list[dict] = []
    monkeypatch.setattr(worker, "run_job", lambda svc, kind, payload: seen.append(payload))
    return seen


def add_job(**fields) -> int:
    with session_scope() as session:
        job = Job(kind="inbound", run_at=datetime.now(UTC) - timedelta(hours=1), **fields)
        session.add(job)
        session.flush()
        return job.id


def read_job(job_id: int) -> Job:
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        return job


def kill_a_worker_mid_job() -> None:
    result = subprocess.run([sys.executable, "-c", KILLED_MID_JOB], timeout=60, env=os.environ)
    assert result.returncode == -signal.SIGKILL


def expire_lease(job_id: int) -> None:
    with session_scope() as session:
        job = session.get(Job, job_id)
        assert job is not None
        job.locked_until = datetime.now(UTC) - timedelta(seconds=1)


def test_a_job_whose_worker_was_killed_is_finished_by_the_next_one(handled):
    job_id = add_job(payload={"message_id": 1})
    kill_a_worker_mid_job()
    assert read_job(job_id).status == "running"

    expire_lease(job_id)
    worker.run_once()

    assert handled == [{"message_id": 1}]
    job = read_job(job_id)
    assert (job.status, job.attempts, job.locked_until) == ("done", 2, None)


def test_a_job_that_is_still_being_worked_on_is_never_taken(handled):
    job_id = add_job(
        payload={},
        status="running",
        attempts=1,
        locked_until=datetime.now(UTC) - timedelta(hours=1),
    )
    with session_scope() as slow_worker:
        assert jobs.start(slow_worker, job_id, attempt=1) is not None
        worker.run_once()  # a second worker, long after the lease ran out
        assert handled == []


def test_a_job_just_claimed_is_left_alone_even_if_the_demo_clock_jumps(handled):
    job_id = add_job(payload={})
    with session_scope() as session:
        assert [job.id for job in jobs.claim(session, datetime.now(UTC))] == [job_id]
    with session_scope() as session:
        assert jobs.claim(session, datetime.now(UTC) + timedelta(days=30)) == []


def test_a_job_left_by_an_old_version_is_recovered_after_the_grace_period(handled):
    job_id = add_job(payload={}, status="running", attempts=1)  # claimed without a lease
    worker.run_once()
    assert handled == []  # the old worker may still be busy with it
    lease = read_job(job_id).locked_until
    assert lease is not None and lease > datetime.now(UTC) + timedelta(minutes=55)

    expire_lease(job_id)
    worker.run_once()
    assert handled == [{}]


def test_a_worker_that_lost_its_job_does_not_run_it():
    job_id = add_job(payload={}, status="running", attempts=2)
    with session_scope() as session:
        assert jobs.start(session, job_id, attempt=1) is None
        assert jobs.start(session, job_id, attempt=2) is not None


def test_a_job_that_kills_every_worker_stops_and_reaches_a_person(handled):
    with session_scope() as session:
        party = Counterparty(ledger_name="Crash Test", name="Crash Test", kind="client")
        session.add(party)
        session.flush()
        case = Case(
            counterparty_id=party.id,
            period="2026-12",
            kind="documents",
            due_date=datetime.now(UTC).date(),
        )
        session.add(case)
        session.flush()
        message = Message(
            counterparty_id=party.id, case_id=case.id, direction="in", channel="email", sender="x"
        )
        session.add(message)
        session.flush()
        party_id, case_id, message_id = party.id, case.id, message.id
    job_id = add_job(payload={"message_id": message_id})
    try:
        for _ in range(jobs.MAX_ATTEMPTS):
            kill_a_worker_mid_job()
            expire_lease(job_id)
        worker.run_once()
        worker.run_once()

        assert handled == []
        assert read_job(job_id).status == "failed"
        with session_scope() as session:
            escalations = session.scalars(select(Proposal).where(Proposal.case_id == case_id)).all()
            assert [p.action_type for p in escalations] == ["escalate"]
            failures = select(func.count()).where(
                AuditEntry.event == "job_failed", AuditEntry.entity_id == str(job_id)
            )
            assert session.scalar(failures) == 1
    finally:
        with session_scope() as session:
            session.execute(delete(Proposal).where(Proposal.case_id == case_id))
            session.execute(delete(Message).where(Message.id == message_id))
            session.execute(delete(Case).where(Case.id == case_id))
            session.execute(delete(Counterparty).where(Counterparty.id == party_id))
