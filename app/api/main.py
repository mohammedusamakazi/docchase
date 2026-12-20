"""HTTP API: WhatsApp webhooks, the review/approval app, settings, reports and audit."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from app import approvals, audit, reports, runtime
from app.api.deps import authenticate, current_user, get_db, get_services, passwords, require
from app.channels.whatsapp import WhatsAppChannel, verify_signature
from app.config import get_settings
from app.db import session_scope
from app.domain.actions import Autonomy
from app.models import AuditEntry, Case, Counterparty, Document, Message, Proposal, User
from app.orchestrator import open_period, store_inbound
from app.services import Services

settings = get_settings()
owner_only = require("owner")


def bootstrap_owner() -> None:
    """Create the owner account on first start from DOCCHASE_OWNER_PASSWORD."""
    password = settings.owner_password.get_secret_value()
    if not password:
        return
    with session_scope() as session:
        if session.execute(select(User.id).limit(1)).first():
            return
        session.add(
            User(
                username=settings.owner_username,
                role="owner",
                password_hash=passwords.hash(password),
            )
        )
        audit.record(
            session,
            actor="system",
            event="owner_created",
            entity="user",
            entity_id=settings.owner_username,
            data={},
        )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    bootstrap_owner()
    yield


app = FastAPI(title="DocChase", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret.get_secret_value(),
    same_site="strict",
    https_only=False,
    max_age=12 * 3600,
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# ------------------------------------------------------------------ auth


class Login(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(body: Login, request: Request, session: Session = Depends(get_db)) -> dict[str, str]:
    user = authenticate(session, body.username, body.password)
    if user is None:
        audit.record(
            session,
            actor="unknown",
            event="login_failed",
            entity="user",
            entity_id=body.username,
            data={},
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong username or password")
    request.session["user_id"] = user.id
    return {"username": user.username, "role": user.role}


@app.post("/api/auth/logout")
def logout(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)) -> dict[str, Any]:
    return {"username": user.username, "role": user.role, "demo": settings.demo_mode}


class NewUser(BaseModel):
    username: str
    password: str
    role: str = "staff"


@app.post("/api/users")
def create_user(
    body: NewUser, owner: User = Depends(owner_only), session: Session = Depends(get_db)
) -> dict[str, str]:
    if body.role not in {"owner", "staff"} or len(body.password) < 12:
        raise HTTPException(400, "role must be owner or staff; password at least 12 characters")
    session.add(
        User(username=body.username, role=body.role, password_hash=passwords.hash(body.password))
    )
    audit.record(
        session,
        actor=f"user:{owner.username}",
        event="user_created",
        entity="user",
        entity_id=body.username,
        data={"role": body.role},
    )
    return {"username": body.username, "role": body.role}


# ------------------------------------------------------------------ WhatsApp webhook


@app.get("/webhooks/whatsapp")
def whatsapp_verify(request: Request) -> PlainTextResponse:
    params = request.query_params
    if (
        params.get("hub.mode") == "subscribe"
        and params.get("hub.verify_token") == settings.whatsapp_verify_token.get_secret_value()
    ):
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(status.HTTP_403_FORBIDDEN, "verification failed")


@app.post("/webhooks/whatsapp")
async def whatsapp_inbound(request: Request) -> dict[str, int]:
    body = await request.body()
    if not verify_signature(
        settings.whatsapp_app_secret.get_secret_value(),
        body,
        request.headers.get("X-Hub-Signature-256"),
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "bad signature")
    return {"stored": await run_in_threadpool(_store_webhook, json.loads(body))}


def _store_webhook(payload: dict[str, Any]) -> int:
    from app.services import build_services

    stored = 0
    with session_scope() as session:
        svc = build_services(session)
        channel = svc.channel("whatsapp")
        assert isinstance(channel, WhatsAppChannel)
        for message in channel.parse_webhook(payload):
            if store_inbound(svc, message) is not None:
                stored += 1
    return stored


# ------------------------------------------------------------------ cases and review


def _case_row(case: Case) -> dict[str, Any]:
    return {
        "id": case.id,
        "counterparty": case.counterparty.name,
        "kind": case.kind,
        "period": case.period,
        "state": case.state,
        "due_date": case.due_date.isoformat(),
        "reminders_sent": case.reminders_sent,
        "promise_date": case.promise_date.isoformat() if case.promise_date else None,
        "escalation_reason": case.escalation_reason,
        "items": [
            {
                "code": i.code,
                "label": i.label,
                "status": i.status,
                "kind": i.kind,
                "amount_due": str(i.amount_due) if i.amount_due is not None else None,
                "amount_received": str(i.amount_received),
                "document_id": i.document_id,
            }
            for i in case.items
        ],
    }


@app.get("/api/cases")
def list_cases(
    state: str | None = None, _: User = Depends(current_user), session: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    query = select(Case).order_by(Case.state, Case.next_action_at)
    if state:
        query = query.where(Case.state == state)
    return [_case_row(c) for c in session.execute(query.limit(500)).scalars()]


@app.get("/api/cases/{case_id}")
def case_detail(
    case_id: int, _: User = Depends(current_user), session: Session = Depends(get_db)
) -> dict[str, Any]:
    case = session.get(Case, case_id)
    if case is None:
        raise HTTPException(404)
    messages = (
        session.execute(
            select(Message)
            .where(Message.counterparty_id == case.counterparty_id)
            .order_by(Message.id)
        )
        .scalars()
        .all()
    )
    proposals = (
        session.execute(select(Proposal).where(Proposal.case_id == case_id).order_by(Proposal.id))
        .scalars()
        .all()
    )
    return {
        **_case_row(case),
        "messages": [
            {
                "id": m.id,
                "direction": m.direction,
                "channel": m.channel,
                "body": m.body,
                "document_id": m.document_id,
                "at": m.created_at.isoformat(),
            }
            for m in messages
        ],
        "proposals": [_proposal_row(p) for p in proposals],
    }


def _proposal_row(p: Proposal) -> dict[str, Any]:
    return {
        "id": p.id,
        "case_id": p.case_id,
        "action_type": p.action_type,
        "payload": p.payload,
        "summary": approvals.describe(p),
        "source": p.source,
        "rationale": p.rationale,
        "confidence": p.confidence,
        "outcome": p.outcome,
        "reasons": p.reasons,
        "status": p.status,
        "approver_role": p.approver_role,
        "short_code": p.short_code,
        "staff_verdict": p.staff_verdict,
        "result": p.result,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


@app.get("/api/review")
def review_queue(
    _: User = Depends(current_user), session: Session = Depends(get_db)
) -> dict[str, Any]:
    pending = (
        session.execute(select(Proposal).where(Proposal.status == "pending").order_by(Proposal.id))
        .scalars()
        .all()
    )
    shadowed = (
        session.execute(
            select(Proposal)
            .where(Proposal.status == "shadowed", Proposal.staff_verdict.is_(None))
            .order_by(Proposal.id.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    documents = (
        session.execute(
            select(Document)
            .where(Document.status.in_(["needs_review", "unreadable"]))
            .order_by(Document.id)
        )
        .scalars()
        .all()
    )
    return {
        "approvals": [_proposal_row(p) for p in pending],
        "shadow": [_proposal_row(p) for p in shadowed],
        "documents": [_document_row(d) for d in documents],
    }


def _document_row(d: Document) -> dict[str, Any]:
    return {
        "id": d.id,
        "case_id": d.case_id,
        "filename": d.filename,
        "doc_type": d.doc_type,
        "status": d.status,
        "fields": d.fields,
        "confidence": d.confidence,
        "checks": d.checks,
        "route": d.route,
        "media_type": d.media_type,
    }


class Decision(BaseModel):
    approve: bool
    payload: dict[str, Any] | None = None


@app.post("/api/proposals/{proposal_id}/decision")
def decide(
    proposal_id: int,
    body: Decision,
    user: User = Depends(current_user),
    svc: Services = Depends(get_services),
) -> dict[str, Any]:
    proposal = svc.session.get(Proposal, proposal_id)
    if proposal is None:
        raise HTTPException(404)
    try:
        approvals.decide(svc, proposal, user, body.approve, body.payload)
    except approvals.ApprovalError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return _proposal_row(proposal)


class Verdict(BaseModel):
    verdict: str  # agree | disagree | critical


@app.post("/api/proposals/{proposal_id}/verdict")
def verdict(
    proposal_id: int,
    body: Verdict,
    user: User = Depends(current_user),
    svc: Services = Depends(get_services),
) -> dict[str, Any]:
    proposal = svc.session.get(Proposal, proposal_id)
    if proposal is None:
        raise HTTPException(404)
    try:
        approvals.record_verdict(svc, proposal, user, body.verdict)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _proposal_row(proposal)


@app.get("/api/documents/{document_id}/file")
def document_file(
    document_id: int, _: User = Depends(current_user), session: Session = Depends(get_db)
) -> FileResponse:
    document = session.get(Document, document_id)
    if document is None or not Path(document.path).exists():
        raise HTTPException(404)
    return FileResponse(document.path, media_type=document.media_type)


@app.get("/api/documents/{document_id}/preview")
def document_preview(
    document_id: int, _: User = Depends(current_user), session: Session = Depends(get_db)
) -> Response:
    """The first page as a PNG, so every browser and phone can show it without a PDF viewer."""
    document = session.get(Document, document_id)
    if document is None or not Path(document.path).exists():
        raise HTTPException(404)
    if document.media_type != "application/pdf":
        return FileResponse(document.path, media_type=document.media_type)
    import pymupdf

    with pymupdf.open(document.path) as pdf:
        if pdf.page_count == 0:
            raise HTTPException(404)
        png = pdf[0].get_pixmap(dpi=110).tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


class DocumentReview(BaseModel):
    fields: dict[str, str]
    item_code: str | None = None
    accept: bool = True


@app.post("/api/documents/{document_id}/review")
def review_document(
    document_id: int,
    body: DocumentReview,
    user: User = Depends(current_user),
    svc: Services = Depends(get_services),
) -> dict[str, Any]:
    document = svc.session.get(Document, document_id)
    if document is None:
        raise HTTPException(404)
    created = approvals.review_document(
        svc, document, user, body.fields, body.item_code, body.accept
    )
    return {"document": _document_row(document), "proposals": [_proposal_row(p) for p in created]}


# ------------------------------------------------------------------ settings


@app.get("/api/settings")
def get_runtime_settings(
    _: User = Depends(current_user), svc: Services = Depends(get_services)
) -> dict[str, Any]:
    return {
        "kill_switch": runtime.kill_switch_on(svc.session),
        "autonomy": {
            k: int(v) for k, v in runtime.autonomy_levels(svc.session, svc.preset).items()
        },
        "model_provider": svc.settings.model_provider,
        "cloud_enabled": svc.settings.cloud_enabled,
        "preset": svc.preset.name,
    }


class KillSwitch(BaseModel):
    on: bool


@app.post("/api/settings/kill-switch")
def kill_switch(
    body: KillSwitch, user: User = Depends(current_user), session: Session = Depends(get_db)
) -> dict[str, bool]:
    # Anyone signed in may stop the agent; only the owner may start it again.
    if not body.on and user.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only the owner can turn the agent back on")
    runtime.set_kill_switch(session, body.on, f"user:{user.username}")
    return {"on": body.on}


class AutonomyChange(BaseModel):
    action_type: str
    level: int
    reason: str


@app.post("/api/settings/autonomy")
def change_autonomy(
    body: AutonomyChange,
    owner: User = Depends(owner_only),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    if body.level == Autonomy.ACT:
        # Level 2 is earned, not chosen: enough shadow decisions, high agreement, no harm.
        row = next(
            (r for r in reports.agreement(session) if r.action_type == body.action_type), None
        )
        if row is None or not row.ready_for_promotion:
            raise HTTPException(
                400,
                "not enough agreement in shadow mode yet to act alone "
                "(needs 95% over 200 decisions with no harmful ones)",
            )
    try:
        runtime.set_autonomy(
            session, body.action_type, Autonomy(body.level), f"user:{owner.username}", body.reason
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"action_type": body.action_type, "level": body.level}


# ------------------------------------------------------------------ reports and audit


@app.get("/api/reports/summary")
def report_summary(
    days: int = 30, _: User = Depends(current_user), svc: Services = Depends(get_services)
) -> dict[str, Any]:
    return reports.summary(svc.session, svc.preset, svc.now - timedelta(days=days))


@app.get("/api/reports/agreement")
def report_agreement(
    _: User = Depends(current_user), session: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    return [
        {
            "action_type": r.action_type,
            "decisions": r.decisions,
            "agreed": r.agreed,
            "critical": r.critical,
            "rate": round(r.rate, 3),
            "ready_for_promotion": r.ready_for_promotion,
        }
        for r in reports.agreement(session)
    ]


@app.get("/api/audit")
def audit_entries(
    limit: int = 200,
    entity: str | None = None,
    entity_id: str | None = None,
    _: User = Depends(current_user),
    session: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(min(limit, 1000))
    if entity:
        query = query.where(AuditEntry.entity == entity)
    if entity_id:
        query = query.where(AuditEntry.entity_id == entity_id)
    return [
        {
            "id": e.id,
            "ts": e.ts.isoformat(),
            "actor": e.actor,
            "event": e.event,
            "entity": e.entity,
            "entity_id": e.entity_id,
            "data": e.data,
            "hash": e.hash,
        }
        for e in session.execute(query).scalars()
    ]


@app.get("/api/audit/verify")
def audit_verify(
    _: User = Depends(current_user), session: Session = Depends(get_db)
) -> dict[str, Any]:
    result = audit.verify_chain(session)
    return {
        "ok": result.ok,
        "checked": result.checked,
        "first_bad_id": result.first_bad_id,
        "reason": result.reason,
    }


@app.get("/api/audit/export.csv")
def audit_export(_: User = Depends(owner_only), session: Session = Depends(get_db)) -> Response:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["id", "ts", "actor", "event", "entity", "entity_id", "data", "prev_hash", "hash"]
    )
    for e in session.execute(select(AuditEntry).order_by(AuditEntry.id)).scalars():
        writer.writerow(
            [
                e.id,
                e.ts.isoformat(),
                e.actor,
                e.event,
                e.entity,
                e.entity_id,
                json.dumps(e.data, sort_keys=True),
                e.prev_hash,
                e.hash,
            ]
        )
    return Response(
        buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit.csv"},
    )


# ------------------------------------------------------------------ operations


class Period(BaseModel):
    period: str  # YYYY-MM


@app.post("/api/periods")
def open_new_period(
    body: Period, user: User = Depends(owner_only), svc: Services = Depends(get_services)
) -> dict[str, int]:
    cases = open_period(svc, body.period)
    return {"opened": len(cases)}


@app.get("/api/counterparties")
def counterparties(
    _: User = Depends(current_user), session: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    return [
        {
            "id": c.id,
            "name": c.name,
            "kind": c.kind,
            "phone": c.phone,
            "email": c.email,
            "language": c.language,
            "opted_in": c.opted_in,
            "opted_out": c.opted_out,
        }
        for c in session.execute(select(Counterparty).order_by(Counterparty.name)).scalars()
    ]


# ------------------------------------------------------------------ demo mode only


class Advance(BaseModel):
    hours: float


@app.post("/api/demo/advance")
def demo_advance(
    body: Advance, user: User = Depends(owner_only), session: Session = Depends(get_db)
) -> dict[str, str]:
    if not settings.demo_mode:
        raise HTTPException(404)
    moved = runtime.advance_clock(session, body.hours * 3600, f"user:{user.username}")
    return {"now": moved.isoformat()}


@app.post("/api/demo/run-worker")
def demo_run_worker(_: User = Depends(owner_only)) -> dict[str, int]:
    if not settings.demo_mode:
        raise HTTPException(404)
    from app.worker import run_once

    return {"handled": run_once()}


# ------------------------------------------------------------------ web app

_WEB = Path(__file__).resolve().parents[2] / "web" / "dist"
if _WEB.exists():
    app.mount("/", StaticFiles(directory=_WEB, html=True), name="web")
