"""Runtime switches stored in the database: kill switch, autonomy per action type, demo clock.

These are owner decisions, so changing one writes an audit entry.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app import audit
from app.config import Preset, get_settings
from app.domain.actions import TIERS, Autonomy, Tier
from app.models import Setting

KILL_SWITCH = "kill_switch"
AUTONOMY = "autonomy"
CLOCK_OFFSET = "clock_offset_seconds"


def _get(session: Session, key: str) -> dict[str, Any] | None:
    row = session.get(Setting, key)
    return row.value if row else None


def _put(session: Session, key: str, value: dict[str, Any]) -> None:
    row = session.get(Setting, key)
    if row:
        row.value = value
    else:
        session.add(Setting(key=key, value=value))
    session.flush()


# ------------------------------------------------------------------ clock


def now(session: Session) -> datetime:
    """Current time in UTC. In demo mode an offset lets the simulator run a month in minutes."""
    current = datetime.now(UTC)
    if get_settings().demo_mode:
        stored = _get(session, CLOCK_OFFSET)
        if stored:
            current += timedelta(seconds=float(stored["seconds"]))
    return current


def local(moment: datetime) -> datetime:
    return moment.astimezone(ZoneInfo(get_settings().timezone))


def advance_clock(session: Session, seconds: float, actor: str) -> datetime:
    if not get_settings().demo_mode:
        raise PermissionError("the clock can only be moved in demo mode")
    stored = _get(session, CLOCK_OFFSET) or {"seconds": 0}
    _put(session, CLOCK_OFFSET, {"seconds": float(stored["seconds"]) + seconds})
    moved = now(session)
    audit.record(
        session,
        actor=actor,
        event="demo_clock_advanced",
        entity="clock",
        entity_id="demo",
        data={"seconds": seconds, "now": moved.isoformat()},
        now=moved,
    )
    return moved


# ------------------------------------------------------------------ kill switch


def kill_switch_on(session: Session) -> bool:
    stored = _get(session, KILL_SWITCH)
    return bool(stored and stored.get("on"))


def set_kill_switch(session: Session, on: bool, actor: str) -> None:
    _put(session, KILL_SWITCH, {"on": on})
    audit.record(
        session,
        actor=actor,
        event="kill_switch_changed",
        entity="settings",
        entity_id=KILL_SWITCH,
        data={"on": on},
        now=now(session),
    )


# ------------------------------------------------------------------ autonomy


def autonomy_levels(session: Session, preset: Preset) -> dict[str, Autonomy]:
    """Preset defaults overlaid with owner changes. Approval-tier actions are capped at level 1."""
    stored = _get(session, AUTONOMY) or {}
    levels: dict[str, Autonomy] = {}
    for action_type, tier in TIERS.items():
        raw = stored.get(action_type, preset.autonomy.get(action_type, Autonomy.SHADOW))
        level = Autonomy(int(raw))
        if tier is Tier.APPROVAL and level > Autonomy.SUGGEST:
            level = Autonomy.SUGGEST
        levels[action_type] = level
    return levels


def set_autonomy(
    session: Session, action_type: str, level: Autonomy, actor: str, reason: str
) -> None:
    if action_type not in TIERS:
        raise ValueError(f"unknown action type {action_type}")
    if TIERS[action_type] is Tier.APPROVAL and level > Autonomy.SUGGEST:
        raise ValueError("approval-tier actions cannot go above level 1 in this version")
    stored = dict(_get(session, AUTONOMY) or {})
    previous = stored.get(action_type)
    stored[action_type] = int(level)
    _put(session, AUTONOMY, stored)
    audit.record(
        session,
        actor=actor,
        event="autonomy_changed",
        entity="settings",
        entity_id=action_type,
        data={"from": previous, "to": int(level), "reason": reason},
        now=now(session),
    )
