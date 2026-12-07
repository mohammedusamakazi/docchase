"""Hash-chained, append-only audit log.

Every inbound item, model call, proposal, policy decision, human decision and executed action is
written here. Each row stores sha256(prev_hash + canonical JSON of the row), so editing or deleting
any row breaks the chain from that point on, and `verify_chain` reports where.
Personal data is masked before it is written (see app/privacy.py).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import AuditEntry
from app.privacy import mask_payload

GENESIS = "0" * 64
_LOCK_ID = 7_310_001  # advisory lock that serialises appends so the chain never forks


def _canonical(entry: dict[str, Any]) -> str:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str)


def compute_hash(
    prev_hash: str,
    ts: datetime,
    actor: str,
    event: str,
    entity: str,
    entity_id: str,
    data: dict[str, Any],
) -> str:
    body = _canonical(
        {
            "ts": ts.astimezone(UTC).isoformat(),
            "actor": actor,
            "event": event,
            "entity": entity,
            "entity_id": entity_id,
            "data": data,
        }
    )
    return hashlib.sha256((prev_hash + body).encode("utf-8")).hexdigest()


def record(
    session: Session,
    *,
    actor: str,
    event: str,
    entity: str,
    entity_id: object,
    data: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> AuditEntry:
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
    last = session.execute(
        select(AuditEntry.hash).order_by(AuditEntry.id.desc()).limit(1)
    ).scalar_one_or_none()
    prev_hash = last or GENESIS
    ts = (now or datetime.now(UTC)).astimezone(UTC)
    masked = json.loads(_canonical(mask_payload(data or {})))
    entry = AuditEntry(
        ts=ts,
        actor=actor,
        event=event,
        entity=entity,
        entity_id=str(entity_id),
        data=masked,
        prev_hash=prev_hash,
        hash=compute_hash(prev_hash, ts, actor, event, entity, str(entity_id), masked),
    )
    session.add(entry)
    session.flush()
    return entry


@dataclass(frozen=True)
class ChainReport:
    ok: bool
    checked: int
    first_bad_id: int | None = None
    reason: str = ""


def verify_chain(session: Session, batch: int = 1000) -> ChainReport:
    prev_hash = GENESIS
    checked = 0
    last_id = 0
    while True:
        rows = (
            session.execute(
                select(AuditEntry)
                .where(AuditEntry.id > last_id)
                .order_by(AuditEntry.id)
                .limit(batch)
            )
            .scalars()
            .all()
        )
        if not rows:
            return ChainReport(ok=True, checked=checked)
        for row in rows:
            if row.prev_hash != prev_hash:
                return ChainReport(False, checked, row.id, "previous hash does not match")
            expected = compute_hash(
                row.prev_hash, row.ts, row.actor, row.event, row.entity, row.entity_id, row.data
            )
            if expected != row.hash:
                return ChainReport(False, checked, row.id, "row content was changed")
            prev_hash = row.hash
            checked += 1
            last_id = row.id
