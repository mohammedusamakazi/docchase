"""Proposal intake: every action passes through here, gets a policy decision and an audit entry.

`propose()` is the only way an action gets executed. Callers (orchestrator, reply mapping, staff
review) give an idempotency key that names the logical action, so the same event processed twice
yields the same proposal, never a second message or voucher.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import func, select

from app import audit, runtime
from app.domain.actions import OUTBOUND_ACTIONS, Action, ActionEnvelope, Tier, tier_of
from app.domain.cases import CaseState
from app.domain.policy import Decision, Outcome, PolicyContext, evaluate
from app.models import Case, Message, Proposal
from app.services import Services

_STATUS = {
    Outcome.ALLOW: "approved",
    Outcome.APPROVE: "pending",
    Outcome.DEFER: "deferred",
    Outcome.SHADOW: "shadowed",
    Outcome.DENY: "denied",
}


def _context(
    svc: Services, action: Action, case: Case | None, confidence: float | None
) -> PolicyContext:
    preset, session = svc.preset, svc.session
    cadence = preset.cadence
    levels = runtime.autonomy_levels(session, preset)
    sent_week = outbound_today = 0
    opted_in, opted_out = True, False
    if case is not None and action.type in OUTBOUND_ACTIONS:
        party = case.counterparty
        opted_in, opted_out = party.opted_in, party.opted_out
        sent_week = session.execute(
            select(func.count(Message.id)).where(
                Message.counterparty_id == party.id,
                Message.direction == "out",
                Message.created_at >= svc.now - timedelta(days=7),
            )
        ).scalar_one()
        local_midnight = runtime.local(svc.now).replace(hour=0, minute=0, second=0, microsecond=0)
        outbound_today = session.execute(
            select(func.count(Message.id)).where(
                Message.direction == "out", Message.created_at >= local_midnight
            )
        ).scalar_one()
    return PolicyContext(
        now_local=runtime.local(svc.now),
        kill_switch=runtime.kill_switch_on(session),
        autonomy=levels[action.type],
        case_state=CaseState(case.state) if case else CaseState.OPEN,
        confidence=confidence,
        counterparty_opted_in=opted_in,
        counterparty_opted_out=opted_out,
        reminders_sent=case.reminders_sent if case else 0,
        max_reminders=cadence.max_reminders,
        sent_to_counterparty_last_7_days=sent_week,
        max_per_counterparty_per_week=cadence.max_per_counterparty_per_week,
        outbound_today=outbound_today,
        max_outbound_per_day=cadence.max_outbound_per_day,
        quiet_hours=cadence.quiet_hours,
        money_approval_role=preset.money_approval_role,
    )


def _short_code(svc: Services) -> str:
    while True:
        code = "A" + secrets.token_hex(2).upper()
        exists = svc.session.execute(select(Proposal.id).where(Proposal.short_code == code)).first()
        if not exists:
            return code


def propose(
    svc: Services,
    action: Action,
    *,
    key: str,
    source: str,
    rationale: str,
    confidence: float | None = None,
    actor: str = "system",
) -> Proposal:
    existing = svc.session.execute(
        select(Proposal).where(Proposal.idempotency_key == key)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    case = svc.session.get(Case, action.case_id)
    decision: Decision
    if (
        source == "staff"
        and tier_of(action.type) is not Tier.APPROVAL
        and action.type not in OUTBOUND_ACTIONS
    ):
        # A person already did this (e.g. filed a reviewed document): record it, don't gate it.
        decision = Decision(Outcome.ALLOW, ("performed by staff",))
    else:
        decision = evaluate(action.type, _context(svc, action, case, confidence))
    proposal = Proposal(
        case_id=action.case_id,
        action_type=action.type,
        payload=ActionEnvelope(action=action).model_dump(mode="json")["action"],
        source=source,
        rationale=rationale,
        confidence=confidence,
        outcome=decision.outcome.value,
        reasons=list(decision.reasons),
        approver_role=decision.approver_role,
        status=_STATUS[decision.outcome],
        idempotency_key=key,
        short_code=_short_code(svc) if decision.outcome is Outcome.APPROVE else None,
        retry_at=decision.retry_at,
        created_at=svc.now,
    )
    svc.session.add(proposal)
    svc.session.flush()
    audit.record(
        svc.session,
        actor=actor,
        event="proposal",
        entity="proposal",
        entity_id=proposal.id,
        data={
            "case_id": action.case_id,
            "action": proposal.payload,
            "source": source,
            "rationale": rationale,
            "confidence": confidence,
            "decision": decision.outcome.value,
            "reasons": list(decision.reasons),
        },
        now=svc.now,
    )

    if decision.outcome is Outcome.ALLOW:
        from app.executor import execute  # local import: executor imports this module's caller

        execute(svc, proposal, actor=actor)
    elif decision.outcome is Outcome.APPROVE:
        from app.approvals import request_owner_approval

        request_owner_approval(svc, proposal)
    return proposal


def action_of(proposal: Proposal) -> Action:
    return ActionEnvelope.model_validate({"action": proposal.payload}).action


def reevaluate_deferred(svc: Services) -> int:
    """Deferred proposals whose time has come get a fresh policy decision."""
    due = (
        svc.session.execute(
            select(Proposal).where(Proposal.status == "deferred", Proposal.retry_at <= svc.now)
        )
        .scalars()
        .all()
    )
    for proposal in due:
        action = action_of(proposal)
        case = svc.session.get(Case, action.case_id)
        decision = evaluate(action.type, _context(svc, action, case, proposal.confidence))
        proposal.outcome = decision.outcome.value
        proposal.reasons = list(decision.reasons)
        proposal.status = _STATUS[decision.outcome]
        proposal.retry_at = decision.retry_at
        audit.record(
            svc.session,
            actor="system",
            event="proposal_reevaluated",
            entity="proposal",
            entity_id=proposal.id,
            data={"decision": decision.outcome.value, "reasons": list(decision.reasons)},
            now=svc.now,
        )
        if decision.outcome is Outcome.ALLOW:
            from app.executor import execute

            execute(svc, proposal, actor="system")
        elif decision.outcome is Outcome.APPROVE and proposal.short_code is None:
            proposal.short_code = _short_code(svc)
    return len(due)
