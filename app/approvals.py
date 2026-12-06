"""Human decisions: approve or reject proposals, review documents, record shadow-mode verdicts.

Approvals come from the web app, or from the owner on WhatsApp ("YES A1F3" / "NO A1F3").
Money actions need the role configured in the preset (owner by default).
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from app import audit
from app.channels.base import ChannelError
from app.connectors.base import ConnectorError, draft_purchase_voucher
from app.domain.actions import MONEY_ACTIONS, FileDocument, PostVoucher
from app.models import Case, CaseItem, Correction, Document, Proposal, User
from app.services import Services

_REPLY = re.compile(r"^\s*(yes|y|approve|no|n|reject)\s+(A[0-9A-F]{4})\s*$", re.IGNORECASE)


class ApprovalError(PermissionError):
    pass


def describe(proposal: Proposal) -> str:
    p = proposal.payload
    match proposal.action_type:
        case "post_voucher":
            v = p["voucher"]
            total = next((line["amount"] for line in v["lines"] if not line["debit"]), "?")
            return f"post {v['voucher_type']} voucher Rs {total} for {v['party_ledger']}"
        case "record_payment":
            return f"record payment Rs {p['amount']} on case {proposal.case_id}"
        case "send_freeform_message":
            return f"send message: {p['text'][:80]}"
        case _:
            return f"{proposal.action_type.replace('_', ' ')} on case {proposal.case_id}"


def request_owner_approval(svc: Services, proposal: Proposal) -> None:
    """For money actions, also ask the owner on WhatsApp (best effort; the web queue is primary)."""
    owner_phone = svc.settings.owner_phone
    spec = svc.preset.templates.get("approval_request")
    if proposal.action_type not in MONEY_ACTIONS or not owner_phone or spec is None:
        return
    slots = {"summary": describe(proposal), "code": proposal.short_code or ""}
    try:
        svc.channel("whatsapp").send_template(
            owner_phone,
            spec.whatsapp_name,
            "en",
            [slots[p] for p in spec.params],
            spec.render("en", slots),
        )
    except ChannelError as exc:
        audit.record(
            svc.session,
            actor="system",
            event="approval_request_failed",
            entity="proposal",
            entity_id=proposal.id,
            data={"error": str(exc)},
            now=svc.now,
        )


def _check_role(proposal: Proposal, user: User) -> None:
    if proposal.approver_role == "owner" and user.role != "owner":
        raise ApprovalError("this action needs the owner's approval")


def decide(
    svc: Services,
    proposal: Proposal,
    user: User,
    approve: bool,
    edited_payload: dict[str, Any] | None = None,
) -> Proposal:
    from app.executor import execute

    if proposal.status != "pending":
        raise ApprovalError(f"proposal is {proposal.status}, not pending")
    _check_role(proposal, user)
    actor = f"user:{user.username}"
    if edited_payload is not None:
        proposal.staff_verdict = "disagree"
        audit.record(
            svc.session,
            actor=actor,
            event="proposal_edited",
            entity="proposal",
            entity_id=proposal.id,
            data={"before": proposal.payload, "after": edited_payload},
            now=svc.now,
        )
        proposal.payload = edited_payload
    elif proposal.staff_verdict is None:
        proposal.staff_verdict = "agree" if approve else "disagree"
    proposal.status = "approved" if approve else "rejected"
    proposal.decided_by, proposal.decided_at = user.id, svc.now
    audit.record(
        svc.session,
        actor=actor,
        event="proposal_decided",
        entity="proposal",
        entity_id=proposal.id,
        data={"approved": approve, "action": proposal.action_type},
        now=svc.now,
    )
    if approve:
        execute(svc, proposal, actor=actor)
    return proposal


def handle_owner_reply(svc: Services, text: str) -> bool:
    """Owner answered an approval request on WhatsApp. Returns True if it was one."""
    match = _REPLY.match(text)
    if not match:
        return False
    owner = svc.session.execute(select(User).where(User.role == "owner").limit(1)).scalar_one()
    proposal = svc.session.execute(
        select(Proposal).where(Proposal.short_code == match.group(2).upper())
    ).scalar_one_or_none()
    if proposal is None or proposal.status != "pending":
        return True
    decide(svc, proposal, owner, approve=match.group(1).lower() in {"yes", "y", "approve"})
    return True


def record_verdict(svc: Services, proposal: Proposal, user: User, verdict: str) -> None:
    """Shadow mode: staff say whether the agent's proposal matched what they would have done."""
    if verdict not in {"agree", "disagree", "critical"}:
        raise ValueError("verdict must be agree, disagree or critical")
    proposal.staff_verdict = verdict
    audit.record(
        svc.session,
        actor=f"user:{user.username}",
        event="shadow_verdict",
        entity="proposal",
        entity_id=proposal.id,
        data={"verdict": verdict, "action": proposal.action_type},
        now=svc.now,
    )
    if verdict == "critical":
        from app import runtime
        from app.domain.actions import Autonomy

        runtime.set_autonomy(
            svc.session,
            proposal.action_type,
            Autonomy.SHADOW,
            "system",
            f"automatic demotion: critical error on proposal {proposal.id}",
        )


def review_document(
    svc: Services,
    document: Document,
    user: User,
    fields: dict[str, str],
    item_code: str | None,
    accept: bool,
) -> list[Proposal]:
    """Staff checked a document: store corrections, file it, and draft a voucher if configured."""
    from app.proposals import propose

    actor = f"user:{user.username}"
    for name, value in fields.items():
        if document.fields.get(name) != value:
            svc.session.add(
                Correction(
                    document_id=document.id,
                    layout_key=document.layout_key,
                    field=name,
                    model_value=document.fields.get(name),
                    corrected_value=value,
                    user_id=user.id,
                    created_at=svc.now,
                )
            )
    document.fields = {**document.fields, **fields}
    document.status = "accepted" if accept else "rejected"
    audit.record(
        svc.session,
        actor=actor,
        event="document_reviewed",
        entity="document",
        entity_id=document.id,
        data={"accepted": accept, "corrected": sorted(fields)},
        now=svc.now,
    )
    proposals: list[Proposal] = []
    if not accept or document.case_id is None:
        return proposals
    case = svc.session.get(Case, document.case_id)
    if case is None:
        return proposals
    if item_code:
        # Validates the item code (raises if it is not on this case).
        svc.session.execute(
            select(CaseItem).where(CaseItem.case_id == case.id, CaseItem.code == item_code)
        ).scalar_one()
        proposal = propose(
            svc,
            FileDocument(case_id=case.id, document_id=document.id, item_code=item_code),
            key=f"file:{document.id}:{item_code}:staff",
            source="staff",
            rationale="filed by staff after review",
            confidence=1.0,
            actor=actor,
        )
        proposals.append(proposal)
    if document.doc_type in svc.preset.ledger.draft_vouchers_for:
        try:
            voucher = draft_purchase_voucher(
                document.fields, case.counterparty.ledger_name, svc.preset.ledger
            )
        except ConnectorError as exc:
            audit.record(
                svc.session,
                actor="system",
                event="voucher_not_drafted",
                entity="document",
                entity_id=document.id,
                data={"reason": str(exc)},
                now=svc.now,
            )
        else:
            proposals.append(
                propose(
                    svc,
                    PostVoucher(
                        case_id=case.id, document_id=document.id, voucher=voucher.to_dict()
                    ),
                    key=f"voucher:{document.id}",
                    source="staff",
                    rationale="voucher drafted from a reviewed document",
                    actor=actor,
                )
            )
    return proposals
