"""Numbers the owner sees: hours saved, accuracy, autonomy readiness and AI cost.

Hours saved are estimates from the preset's minutes-per-action (set during onboarding from timing
the manual work); shadow mode replaces them with measured agreement before anything goes live.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Preset
from app.models import Correction, Document, ModelCall, Proposal

PROMOTION_MIN_DECISIONS = 200
PROMOTION_MIN_AGREEMENT = 0.95


@dataclass
class AgreementRow:
    action_type: str
    decisions: int
    agreed: int
    critical: int

    @property
    def rate(self) -> float:
        return self.agreed / self.decisions if self.decisions else 0.0

    @property
    def ready_for_promotion(self) -> bool:
        return (
            self.decisions >= PROMOTION_MIN_DECISIONS
            and self.critical == 0
            and self.rate >= PROMOTION_MIN_AGREEMENT
        )


def agreement(session: Session) -> list[AgreementRow]:
    rows: dict[str, AgreementRow] = {}
    for action_type, verdict, count in session.execute(
        select(Proposal.action_type, Proposal.staff_verdict, func.count())
        .where(Proposal.staff_verdict.is_not(None))
        .group_by(Proposal.action_type, Proposal.staff_verdict)
    ):
        row = rows.setdefault(action_type, AgreementRow(action_type, 0, 0, 0))
        row.decisions += count
        if verdict == "agree":
            row.agreed += count
        elif verdict == "critical":
            row.critical += count
    return sorted(rows.values(), key=lambda r: r.action_type)


def summary(session: Session, preset: Preset, since: datetime) -> dict[str, Any]:
    executed = Counter(
        dict(
            session.execute(
                select(Proposal.action_type, func.count())
                .where(Proposal.status == "executed", Proposal.executed_at >= since)
                .group_by(Proposal.action_type)
            ).all()
        )
    )
    documents = Counter(
        dict(
            session.execute(
                select(Document.status, func.count())
                .where(Document.created_at >= since)
                .group_by(Document.status)
            ).all()
        )
    )
    auto = documents.get("accepted", 0) + documents.get("auto_accepted", 0)
    minutes = sum(preset.minutes_saved.get(k, 0.0) * v for k, v in executed.items())
    minutes += preset.minutes_saved.get("document_read", 0.0) * auto

    reviewed_fields = defaultdict(int)
    for field, count in session.execute(
        select(Correction.field, func.count())
        .where(Correction.created_at >= since)
        .group_by(Correction.field)
    ):
        reviewed_fields[field] = count

    cost = session.execute(
        select(
            func.coalesce(func.sum(ModelCall.cost_usd), 0.0),
            func.coalesce(func.sum(ModelCall.latency_ms), 0),
            func.count(),
        ).where(ModelCall.created_at >= since)
    ).one()
    return {
        "since": since.isoformat(),
        "hours_saved_estimate": round(minutes / 60, 1),
        "actions_executed": dict(executed),
        "documents": dict(documents),
        "corrections_by_field": dict(reviewed_fields),
        "pending_approvals": session.execute(
            select(func.count()).select_from(Proposal).where(Proposal.status == "pending")
        ).scalar_one(),
        "model_calls": int(cost[2]),
        "cloud_cost_usd": round(float(cost[0]), 4),
        "local_compute_minutes": round(int(cost[1]) / 60000, 1),
    }
