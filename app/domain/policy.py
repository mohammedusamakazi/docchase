"""Policy engine: the code-enforced gate between a proposal and the outside world.

The model never decides whether something happens. It proposes; this module decides, using only
facts the system holds (autonomy level, limits, consent, confidence, case state), and returns a
reason that is written to the audit log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import StrEnum

from app.domain.actions import MONEY_ACTIONS, OUTBOUND_ACTIONS, Autonomy, Tier, tier_of
from app.domain.cases import ACTIVE_STATES, CaseState


class Outcome(StrEnum):
    ALLOW = "allow"  # execute now
    APPROVE = "approve"  # send to the review queue
    DEFER = "defer"  # allowed, but not now (quiet hours, weekly limit); retry at `retry_at`
    SHADOW = "shadow"  # record only (autonomy level 0)
    DENY = "deny"  # never execute


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reasons: tuple[str, ...]
    retry_at: datetime | None = None
    approver_role: str | None = None


@dataclass(frozen=True)
class Thresholds:
    critical_field: float = 0.98
    standard_field: float = 0.90
    intent: float = 0.85


@dataclass
class PolicyContext:
    now_local: datetime
    kill_switch: bool
    autonomy: Autonomy
    case_state: CaseState
    confidence: float | None = None  # proposal confidence, if it came from a model
    counterparty_opted_in: bool = True
    counterparty_opted_out: bool = False
    reminders_sent: int = 0
    max_reminders: int = 4
    sent_to_counterparty_last_7_days: int = 0
    max_per_counterparty_per_week: int = 2
    outbound_today: int = 0
    max_outbound_per_day: int = 200
    quiet_hours: tuple[int, int] = (20, 9)
    money_approval_role: str = "owner"
    thresholds: Thresholds = field(default_factory=Thresholds)


def _in_quiet_hours(now: datetime, quiet: tuple[int, int]) -> bool:
    start, end = quiet
    hour = now.hour
    return hour >= start or hour < end if start > end else start <= hour < end


def _end_of_quiet_hours(now: datetime, quiet: tuple[int, int]) -> datetime:
    _, end = quiet
    candidate = datetime.combine(now.date(), time(hour=end), tzinfo=now.tzinfo)
    return candidate if candidate > now else candidate + timedelta(days=1)


def evaluate(action_type: str, ctx: PolicyContext) -> Decision:
    tier = tier_of(action_type)
    reasons: list[str] = []

    # 1. Internal bookkeeping (escalate, pause on opt-out) is always allowed, even with the kill
    #    switch on: it only stops the agent and hands the case to a person.
    if tier is Tier.INTERNAL:
        return Decision(Outcome.ALLOW, ("internal action",))

    # 2. Hard stops.
    if ctx.kill_switch:
        return Decision(Outcome.DENY, ("kill switch is on",))
    if action_type in OUTBOUND_ACTIONS:
        if ctx.counterparty_opted_out:
            return Decision(Outcome.DENY, ("counterparty opted out",))
        if not ctx.counterparty_opted_in:
            return Decision(Outcome.DENY, ("no recorded opt-in for this number",))
        if ctx.case_state not in ACTIVE_STATES:
            return Decision(Outcome.DENY, (f"case is {ctx.case_state}",))
    if action_type == "send_template_reminder" and ctx.reminders_sent >= ctx.max_reminders:
        return Decision(Outcome.DENY, ("maximum reminders reached; escalate instead",))

    # 3. Autonomy level 0: observe and record, never act.
    if ctx.autonomy is Autonomy.SHADOW:
        return Decision(Outcome.SHADOW, ("autonomy level 0 (shadow mode)",))

    # 4. Needs a human: approval-tier actions, level-1 actions, and uncertain proposals.
    approver = ctx.money_approval_role if action_type in MONEY_ACTIONS else "staff"
    if tier is Tier.APPROVAL:
        reasons.append("action always needs approval in this version")
    if ctx.autonomy is Autonomy.SUGGEST:
        reasons.append("autonomy level 1 (suggest)")
    if ctx.confidence is not None and ctx.confidence < ctx.thresholds.intent:
        reasons.append(f"confidence {ctx.confidence:.2f} below {ctx.thresholds.intent:.2f}")

    # 5. Outbound limits apply to approved messages too, so check them before queueing.
    if action_type in OUTBOUND_ACTIONS:
        if ctx.outbound_today >= ctx.max_outbound_per_day:
            tomorrow = datetime.combine(
                ctx.now_local.date() + timedelta(days=1), time(9), tzinfo=ctx.now_local.tzinfo
            )
            return Decision(Outcome.DEFER, ("daily outbound limit reached",), retry_at=tomorrow)
        if ctx.sent_to_counterparty_last_7_days >= ctx.max_per_counterparty_per_week:
            return Decision(
                Outcome.DEFER,
                ("weekly limit for this counterparty reached",),
                retry_at=ctx.now_local + timedelta(days=1),
            )
        if _in_quiet_hours(ctx.now_local, ctx.quiet_hours) and not reasons:
            return Decision(
                Outcome.DEFER,
                ("quiet hours",),
                retry_at=_end_of_quiet_hours(ctx.now_local, ctx.quiet_hours),
            )

    if reasons:
        return Decision(Outcome.APPROVE, tuple(reasons), approver_role=approver)
    return Decision(Outcome.ALLOW, ("low-risk action within limits at autonomy level 2",))
