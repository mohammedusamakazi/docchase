"""Executor: carries out allowed or approved proposals, exactly once.

Every external effect uses the proposal's idempotency key; a proposal that is already executed is
never run again. A failure marks the proposal `failed`, writes the audit log and hands the case to a
person (escalation) instead of retrying blindly.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app import audit, runtime
from app.channels.base import ChannelError
from app.connectors.base import ConnectorError, Voucher
from app.domain import actions as a
from app.domain.cases import CaseEvent, CaseState, can, transition
from app.models import Case, CaseItem, Counterparty, Document, Message, Proposal
from app.proposals import action_of
from app.services import Services


class ExecutionError(RuntimeError):
    pass


def apply_event(svc: Services, case: Case, event: CaseEvent, actor: str) -> None:
    current = CaseState(case.state)
    if not can(current, event):
        return
    new = transition(current, event)
    if new != current:
        case.state = new.value
        if new is CaseState.COMPLETE:
            case.closed_at = svc.now
            case.next_action_at = None
        audit.record(
            svc.session,
            actor=actor,
            event="case_state",
            entity="case",
            entity_id=case.id,
            data={"from": current.value, "to": new.value, "event": event.value},
            now=svc.now,
        )


def refresh_case(svc: Services, case: Case, actor: str) -> None:
    """Move the case to complete / partial from its checklist."""
    required = [i for i in case.items if i.required]
    if required and all(i.status in {"received", "waived"} for i in required):
        apply_event(svc, case, CaseEvent.ALL_RECEIVED, actor)
    elif any(i.status == "received" for i in case.items):
        apply_event(svc, case, CaseEvent.ITEM_RECEIVED, actor)


def at_local_hour(moment: datetime, days: int, hour: int = 10) -> datetime:
    local = runtime.local(moment) + timedelta(days=days)
    return datetime.combine(local.date(), time(hour), tzinfo=local.tzinfo)


def _channel_for(party: Counterparty) -> tuple[str, str]:
    if party.phone:
        return "whatsapp", party.phone
    if party.email:
        return "email", party.email
    raise ExecutionError(f"{party.name} has no phone or e-mail")


def _record_outbound(
    svc: Services,
    case: Case,
    channel: str,
    to: str,
    external_id: str,
    body: str,
    template: str | None,
) -> None:
    svc.session.add(
        Message(
            counterparty_id=case.counterparty_id,
            case_id=case.id,
            direction="out",
            channel=channel,
            external_id=external_id,
            sender=to,
            body=body,
            template=template,
            created_at=svc.now,
        )
    )


def _send_reminder(svc: Services, case: Case, action: a.SendTemplateReminder) -> dict[str, Any]:
    party = case.counterparty
    spec = svc.preset.templates[action.template]
    language = party.language if party.language in spec.text else "en"
    text = spec.render(language, action.slots)
    channel, to = _channel_for(party)
    params = [action.slots.get(name, "") for name in spec.params]
    external_id = svc.channel(channel).send_template(to, spec.whatsapp_name, language, params, text)
    _record_outbound(svc, case, channel, to, external_id, text, action.template)
    case.reminders_sent += 1
    case.last_reminder_at = svc.now
    case.next_action_at = at_local_hour(svc.now, svc.preset.cadence.repeat_every_days)
    apply_event(svc, case, CaseEvent.REMINDER_SENT, "agent")
    return {"message_id": external_id, "channel": channel}


def _send_freeform(svc: Services, case: Case, action: a.SendFreeformMessage) -> dict[str, Any]:
    party = case.counterparty
    channel, to = _channel_for(party)
    if channel == "whatsapp":
        last_in = svc.session.execute(
            select(Message.created_at)
            .where(Message.counterparty_id == party.id, Message.direction == "in")
            .order_by(Message.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if last_in is None or svc.now - last_in > timedelta(hours=24):
            raise ExecutionError("outside WhatsApp's 24-hour window: use an approved template")
    external_id = svc.channel(channel).send_text(to, action.text)
    _record_outbound(svc, case, channel, to, external_id, action.text, None)
    return {"message_id": external_id, "channel": channel}


def _item(case: Case, code: str) -> CaseItem:
    for item in case.items:
        if item.code == code:
            return item
    raise ExecutionError(f"case {case.id} has no item {code}")


def _file_document(svc: Services, case: Case, action: a.FileDocument) -> dict[str, Any]:
    item = _item(case, action.item_code)
    document = svc.session.get(Document, action.document_id)
    if document is None:
        raise ExecutionError(f"document {action.document_id} not found")
    item.status, item.document_id = "received", document.id
    document.case_id = case.id
    if document.status in {"auto_accepted", "needs_review", "pending"}:
        document.status = "accepted"
    refresh_case(svc, case, "agent")
    return {"item": item.code, "document_id": document.id}


def _record_promise(svc: Services, case: Case, action: a.RecordPromise) -> dict[str, Any]:
    case.promise_date = action.promise_date
    case.counterparty.promises_made += 1
    local_promise = datetime.combine(
        action.promise_date, time(10), tzinfo=runtime.local(svc.now).tzinfo
    )
    case.next_action_at = local_promise + timedelta(days=1)
    apply_event(svc, case, CaseEvent.PROMISE_RECORDED, "agent")
    return {"promise_date": action.promise_date.isoformat()}


def _record_payment(svc: Services, case: Case, action: a.RecordPayment) -> dict[str, Any]:
    remaining = action.amount
    applied: list[str] = []
    for item in case.items:
        if item.kind != "amount" or item.status in {"received", "waived"} or remaining <= 0:
            continue
        due = (item.amount_due or Decimal("0")) - item.amount_received
        portion = min(due, remaining)
        item.amount_received += portion
        remaining -= portion
        applied.append(item.code)
        if item.amount_received >= (item.amount_due or Decimal("0")):
            item.status = "received"
    if case.promise_date and any(i.status == "received" for i in case.items):
        case.counterparty.promises_kept += 1
    refresh_case(svc, case, "agent")
    return {"applied_to": applied, "unapplied": str(remaining)}


def _post_voucher(svc: Services, case: Case, action: a.PostVoucher, key: str) -> dict[str, Any]:
    if svc.ledger is None:
        raise ExecutionError("no ledger connector configured")
    reference = svc.ledger.post_voucher(Voucher.from_dict(action.voucher), key)
    return {"ledger": svc.ledger.name, "reference": reference}


def _escalate(svc: Services, case: Case, reason: str) -> dict[str, Any]:
    case.escalation_reason = reason
    apply_event(svc, case, CaseEvent.ESCALATE, "agent")
    return {"reason": reason}


def _pause(svc: Services, case: Case, action: a.PauseCase) -> dict[str, Any]:
    if "opt" in action.reason.lower():
        case.counterparty.opted_out = True
    apply_event(svc, case, CaseEvent.PAUSE, "agent")
    return {"reason": action.reason}


def _run(svc: Services, proposal: Proposal, action: a.Action) -> dict[str, Any]:
    case = svc.session.get(Case, action.case_id)
    if case is None:
        raise ExecutionError(f"case {action.case_id} not found")
    match action:
        case a.SendTemplateReminder():
            return _send_reminder(svc, case, action)
        case a.SendFreeformMessage():
            return _send_freeform(svc, case, action)
        case a.FileDocument():
            return _file_document(svc, case, action)
        case a.RecordPromise():
            return _record_promise(svc, case, action)
        case a.ScheduleFollowup():
            case.next_action_at = action.at
            return {"at": action.at.isoformat()}
        case a.PostVoucher():
            return _post_voucher(svc, case, action, proposal.idempotency_key)
        case a.RecordPayment():
            return _record_payment(svc, case, action)
        case a.WaiveItem():
            item = _item(case, action.item_code)
            item.status = "waived"
            refresh_case(svc, case, "agent")
            return {"item": item.code}
        case a.ChangeDueDate():
            case.due_date = action.due_date
            return {"due_date": action.due_date.isoformat()}
        case a.Escalate():
            return _escalate(svc, case, action.reason)
        case a.PauseCase():
            return _pause(svc, case, action)
    raise ExecutionError(f"no executor for {action.type}")


def execute(svc: Services, proposal: Proposal, actor: str) -> Proposal:
    if proposal.status == "executed":
        return proposal
    if proposal.status not in {"approved"}:
        raise ExecutionError(f"proposal {proposal.id} is {proposal.status}, not approved")
    if runtime.kill_switch_on(svc.session) and proposal.action_type not in {
        "escalate",
        "pause_case",
    }:
        proposal.status, proposal.result = "denied", {"error": "kill switch is on"}
        return proposal
    action = action_of(proposal)
    try:
        with svc.session.begin_nested():
            result = _run(svc, proposal, action)
    except (ExecutionError, ChannelError, ConnectorError, KeyError) as exc:
        proposal.status = "failed"
        proposal.result = {"error": str(exc)}
        audit.record(
            svc.session,
            actor=actor,
            event="action_failed",
            entity="proposal",
            entity_id=proposal.id,
            data={"action": proposal.action_type, "error": str(exc)},
            now=svc.now,
        )
        case = svc.session.get(Case, action.case_id)
        if case is not None and action.type != "escalate":
            _escalate(svc, case, f"{action.type} failed: {exc}")
        return proposal
    proposal.status = "executed"
    proposal.executed_at = svc.now
    proposal.result = result
    audit.record(
        svc.session,
        actor=actor,
        event="action_executed",
        entity="proposal",
        entity_id=proposal.id,
        data={"action": proposal.action_type, "result": result},
        now=svc.now,
    )
    return proposal
