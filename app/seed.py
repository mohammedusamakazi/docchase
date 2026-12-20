"""Load counterparties from a scenario file (demo, CI) or a CSV export (real onboarding).

    python -m app.seed scenario simulator/scenarios/ca-firm.yaml
    python -m app.seed csv counterparties.csv      # name,ledger_name,kind,phone,email,language

Phone numbers are recorded as opted in only when the file says so (scenario files are synthetic;
for real data, `opted_in` must reflect consent the business actually holds).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select

from app import audit, runtime
from app.db import session_scope
from app.domain.actions import Autonomy
from app.models import Counterparty


def upsert(rows: list[dict[str, Any]], opted_in_default: bool) -> int:
    count = 0
    with session_scope() as session:
        now = runtime.now(session)
        for row in rows:
            party = session.execute(
                select(Counterparty).where(Counterparty.ledger_name == row["ledger_name"])
            ).scalar_one_or_none()
            if party is None:
                party = Counterparty(
                    ledger_name=row["ledger_name"], name=row["name"], kind=row["kind"]
                )
                session.add(party)
            party.phone = row.get("phone") or None
            party.email = row.get("email") or None
            party.gstin = row.get("gstin") or None
            party.language = row.get("language") or "en"
            opted = str(row.get("opted_in", opted_in_default)).lower() in {"true", "1", "yes"}
            party.opted_in = opted
            party.opted_in_at = now if opted else None
            count += 1
        session.flush()
        audit.record(
            session,
            actor="system",
            event="counterparties_loaded",
            entity="counterparty",
            entity_id="bulk",
            data={"count": count},
            now=now,
        )
    return count


def apply_autonomy(levels: dict[str, int]) -> None:
    """Demo and CI only: start as if the shadow period were done. Every change is audited."""
    with session_scope() as session:
        for action_type, level in levels.items():
            runtime.set_autonomy(
                session,
                action_type,
                Autonomy(level),
                "system",
                "demo scenario: shadow period simulated",
            )


def main() -> None:
    kind, path = sys.argv[1], Path(sys.argv[2])
    if kind == "scenario":
        scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
        print(upsert(scenario["counterparties"], opted_in_default=True), "counterparties loaded")
        apply_autonomy(scenario.get("autonomy", {}))
    elif kind == "csv":
        with path.open(encoding="utf-8") as handle:
            print(
                upsert(list(csv.DictReader(handle)), opted_in_default=False),
                "counterparties loaded",
            )
    else:
        raise SystemExit("usage: python -m app.seed scenario|csv <file>")


if __name__ == "__main__":
    main()
