"""Needs PostgreSQL (DOCCHASE_DATABASE_URL); runs in CI with a postgres service container."""

import pytest
from sqlalchemy import text

from app import audit
from app.db import session_scope

pytestmark = pytest.mark.db


def test_chain_verifies_and_rows_cannot_be_changed():
    with session_scope() as session:
        for n in range(3):
            audit.record(
                session,
                actor="test",
                event="probe",
                entity="test",
                entity_id=n,
                data={"n": n, "phone": "9876543210"},
            )
    with session_scope() as session:
        assert audit.verify_chain(session).ok
        last = session.execute(text("SELECT data FROM audit_log ORDER BY id DESC LIMIT 1")).scalar()
        assert "9876543210" not in str(last)
    with pytest.raises(Exception, match="append-only"), session_scope() as session:
        session.execute(text("UPDATE audit_log SET actor = 'x'"))
