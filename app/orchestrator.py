"""Case orchestrator: opens cases, runs the reminder cadence and handles inbound messages.

The orchestrator owns case state and calls the models only to *interpret* (read a document,
understand a reply). Everything it wants to do becomes a proposal (app/proposals.py) and goes
through the policy engine.
"""

from __future__ import annotations

import hashlib
import mimetypes
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app import audit, jobs, runtime
from app.agent.reply_agent import ReplyAgent
from app.agent.screen import screen
from app.ai.speech import SpeechUnavailable, transcribe
from app.approvals import handle_owner_reply
from app.channels.base import InboundMessage
from app.connectors.base import ConnectorError, draft_purchase_voucher
from app.documents.pipeline import DocumentContext, Extraction, LayoutHistory, layout_key_for
from app.documents.reading import read_file
from app.documents.schemas import CRITICAL_FIELDS
from app.documents.validators import normalise
from app.domain import actions as a
from app.domain.actions import ALWAYS_ESCALATE, Intent
from app.domain.cases import ACTIVE_STATES, CaseEvent, CaseState
from app.executor import apply_event, at_local_hour
from app.models import Case, CaseItem, Correction, Counterparty, Document, Message
from app.proposals import propose, reevaluate_deferred
from app.services import Services

ACTIVE = [s.value for s in ACTIVE_STATES]


def _month_bounds(period: str) -> tuple[date, date]:
    year, month = (int(x) for x in period.split("-"))
    start = date(year, month, 1)
    end = (date(year + month // 12, month % 12 + 1, 1)) - timedelta(days=1)
    return start, end


# ====================================================================== opening cases


def open_period(svc: Services, period: str) -> list[Case]:
    """Open document cases from the preset checklists and payment cases from the ledger."""
    opened: list[Case] = []
    _, period_end = _month_bounds(period)
    for spec in svc.preset.checklists:
        due = period_end + timedelta(days=spec.due_day)
        parties = svc.session.execute(
            select(Counterparty).where(Counterparty.kind == spec.counterparty_kind)
        ).scalars()
        for party in parties:
            case = _get_or_create_case(svc, party, period, "documents", due)
            if case is None:
                continue
            for item in spec.items:
                svc.session.add(
                    CaseItem(
                        case_id=case.id,
                        code=item.code,
                        label=item.label,
                        kind="document",
                        required=item.required,
                        doc_types=item.doc_types,
                    )
                )
            opened.append(case)

    if svc.preset.chase_payments and svc.ledger is not None:
        try:
            bills = svc.ledger.outstanding_receivables()
        except ConnectorError as exc:
            audit.record(
                svc.session,
                actor="system",
                event="ledger_unavailable",
                entity="ledger",
                entity_id=svc.ledger.name,
                data={"error": str(exc)},
                now=svc.now,
            )
            bills = []
        today = runtime.local(svc.now).date()
        overdue: dict[str, list] = {}
        for bill in bills:
            if bill.due_date is None or bill.due_date <= today:
                overdue.setdefault(bill.party_ledger, []).append(bill)
        for ledger_name, party_bills in overdue.items():
            payer = svc.session.execute(
                select(Counterparty).where(Counterparty.ledger_name == ledger_name)
            ).scalar_one_or_none()
            if payer is None:
                continue
            due = min((b.due_date or today) for b in party_bills)
            case = _get_or_create_case(svc, payer, period, "payment", due)
            if case is None:
                continue
            for bill in party_bills:
                svc.session.add(
                    CaseItem(
                        case_id=case.id,
                        code=f"inv:{bill.reference}",
                        label=f"Invoice {bill.reference}",
                        kind="amount",
                        amount_due=bill.amount,
                        reference=bill.reference,
                    )
                )
            case.next_action_at = svc.now
            opened.append(case)
    svc.session.flush()
    return opened


def _get_or_create_case(
    svc: Services, party: Counterparty, period: str, kind: str, due: date
) -> Case | None:
    exists = svc.session.execute(
        select(Case.id).where(
            Case.counterparty_id == party.id, Case.period == period, Case.kind == kind
        )
    ).first()
    if exists:
        return None
    first = datetime.combine(
        due - timedelta(days=svc.preset.cadence.first_reminder_days_before_due),
        time(10),
        tzinfo=runtime.local(svc.now).tzinfo,
    )
    case = Case(
        counterparty_id=party.id,
        period=period,
        kind=kind,
        due_date=due,
        next_action_at=max(first, svc.now),
        created_at=svc.now,
    )
    svc.session.add(case)
    svc.session.flush()
    audit.record(
        svc.session,
        actor="system",
        event="case_opened",
        entity="case",
        entity_id=case.id,
        data={"counterparty": party.name, "period": period, "kind": kind, "due": due.isoformat()},
        now=svc.now,
    )
    return case


# ====================================================================== cadence


def _missing(case: Case) -> list[CaseItem]:
    return [i for i in case.items if i.required and i.status in {"missing", "needs_review"}]


def tick(svc: Services) -> int:
    """Run everything that is due. Called by the worker every minute."""
    handled = reevaluate_deferred(svc)
    due = (
        svc.session.execute(
            select(Case)
            .where(Case.state.in_(ACTIVE), Case.next_action_at <= svc.now)
            .order_by(Case.next_action_at)
            .limit(200)
        )
        .scalars()
        .all()
    )
    today = runtime.local(svc.now).date()
    for case in due:
        handled += 1
        if case.state == CaseState.PROMISED and case.promise_date and case.promise_date < today:
            apply_event(svc, case, CaseEvent.PROMISE_LAPSED, "system")
        missing = _missing(case)
        if not missing:
            apply_event(svc, case, CaseEvent.ALL_RECEIVED, "system")
            continue
        if case.reminders_sent >= svc.preset.cadence.max_reminders:
            propose(
                svc,
                a.Escalate(
                    case_id=case.id, reason=f"no response after {case.reminders_sent} reminders"
                ),
                key=f"escalate:max:{case.id}",
                source="orchestrator",
                rationale="reminder limit reached",
            )
            case.next_action_at = None
            continue
        proposal = propose(
            svc,
            _reminder(svc, case, missing),
            key=f"remind:{case.id}:{case.reminders_sent}",
            source="orchestrator",
            rationale=f"{len(missing)} item(s) still missing",
        )
        if proposal.status != "executed":
            # Pending, shadowed, deferred or denied: look again at the next cadence step (or when
            # the deferral ends), not every minute.
            later = proposal.retry_at or at_local_hour(
                svc.now, svc.preset.cadence.repeat_every_days
            )
            case.next_action_at = later
            if proposal.status == "shadowed":
                case.reminders_sent += 1  # shadow mode walks the same cadence it would have
    return handled


def _reminder(svc: Services, case: Case, missing: list[CaseItem]) -> a.SendTemplateReminder:
    party = case.counterparty
    if case.kind == "payment":
        outstanding = sum(
            ((i.amount_due or Decimal("0")) - i.amount_received for i in missing), Decimal("0")
        )
        references = ", ".join(i.reference or i.code for i in missing)
        link = svc.preset.payment_link_template.format(
            amount=f"{outstanding:.2f}", reference=references
        )
        return a.SendTemplateReminder(
            case_id=case.id,
            template="payment_reminder",
            slots={
                "name": party.name,
                "amount": f"{outstanding:,.2f}",
                "invoices": references,
                "link": link,
                "business": svc.preset.business_name,
            },
        )
    return a.SendTemplateReminder(
        case_id=case.id,
        template="documents_reminder",
        slots={
            "name": party.name,
            "items": ", ".join(i.label for i in missing),
            "period": case.period,
            "due_date": case.due_date.strftime("%d %b"),
            "business": svc.preset.business_name,
        },
    )


# ====================================================================== inbound


def store_inbound(svc: Services, inbound: InboundMessage) -> Message | None:
    """Fast path for webhooks: save the message and its files, queue the slow work."""
    if svc.session.execute(
        select(Message.id).where(Message.external_id == inbound.external_id)
    ).first():
        return None  # provider retry of a message we already have
    party = _find_party(svc, inbound.sender)
    message = Message(
        counterparty_id=party.id if party else None,
        direction="in",
        channel=inbound.channel,
        external_id=inbound.external_id,
        sender=inbound.sender,
        body=inbound.text,
        created_at=svc.now,
    )
    svc.session.add(message)
    svc.session.flush()
    files = list(inbound.attachments) + ([inbound.audio] if inbound.audio else [])
    document_ids = [
        _save_file(svc, f.data, f.filename, f.media_type, inbound.channel, party).id for f in files
    ]
    audit.record(
        svc.session,
        actor="counterparty" if party else "unknown",
        event="inbound",
        entity="message",
        entity_id=message.id,
        data={
            "channel": inbound.channel,
            "text": inbound.text,
            "files": len(files),
            "known_sender": party is not None,
        },
        now=svc.now,
    )
    jobs.enqueue(
        svc.session,
        "inbound",
        {
            "message_id": message.id,
            "document_ids": document_ids,
            "audio": inbound.audio is not None,
        },
        run_at=svc.now,
        dedupe_key=f"inbound:{inbound.external_id}",
    )
    return message


def _find_party(svc: Services, sender: str) -> Counterparty | None:
    column = Counterparty.email if "@" in sender else Counterparty.phone
    return svc.session.execute(select(Counterparty).where(column == sender)).scalar_one_or_none()


def _save_file(
    svc: Services,
    data: bytes,
    filename: str,
    media_type: str,
    source: str,
    party: Counterparty | None,
) -> Document:
    digest = hashlib.sha256(data).hexdigest()
    existing = svc.session.execute(
        select(Document).where(Document.sha256 == digest)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    extension = mimetypes.guess_extension(media_type) or ".bin"
    folder = svc.settings.data_dir / "documents" / digest[:2]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{digest}{extension}"
    path.write_bytes(data)
    document = Document(
        sha256=digest,
        filename=filename[:255],
        media_type=media_type,
        path=str(path),
        source=source,
        counterparty_id=party.id if party else None,
        created_at=svc.now,
    )
    svc.session.add(document)
    svc.session.flush()
    return document


def process_inbound(svc: Services, message_id: int, document_ids: list[int], audio: bool) -> None:
    message = svc.session.get(Message, message_id)
    if message is None:
        return
    text = message.body.strip()

    if message.counterparty_id is None:
        if (
            svc.settings.owner_phone
            and message.sender == svc.settings.owner_phone
            and handle_owner_reply(svc, text)
        ):
            return
        # Never answer unknown numbers; a person decides whether this is a new contact.
        audit.record(
            svc.session,
            actor="system",
            event="inbound_unknown_sender",
            entity="message",
            entity_id=message.id,
            data={"sender": message.sender},
            now=svc.now,
        )
        return

    case = _active_case(svc, message.counterparty_id)
    if case is None:
        audit.record(
            svc.session,
            actor="system",
            event="inbound_without_case",
            entity="message",
            entity_id=message.id,
            data={},
            now=svc.now,
        )
        return
    message.case_id = case.id

    documents = [d for d in (svc.session.get(Document, i) for i in document_ids) if d]
    if audio and documents:
        voice = documents.pop()  # the voice note is stored last
        try:
            spoken, _ = transcribe(Path(voice.path).read_bytes(), svc.settings.whisper_model)
            text = f"{text}\n{spoken}".strip()
            audit.record(
                svc.session,
                actor="system",
                event="voice_transcribed",
                entity="message",
                entity_id=message.id,
                data={"text": spoken},
                now=svc.now,
            )
        except SpeechUnavailable as exc:
            propose(
                svc,
                a.Escalate(case_id=case.id, reason=f"voice note: {exc}"),
                key=f"escalate:voice:{message.id}",
                source="orchestrator",
                rationale="voice note could not be transcribed",
            )

    for document in documents:
        handle_document(svc, case, document, message)

    if text and not (documents and _is_caption_only(text)):
        handle_reply(svc, case, message, text, has_documents=bool(documents))

    if CaseState(case.state) in ACTIVE_STATES and case.next_action_at is None:
        case.next_action_at = at_local_hour(svc.now, svc.preset.cadence.repeat_every_days)


def _is_caption_only(text: str) -> bool:
    return len(text.split()) <= 3


def _active_case(svc: Services, counterparty_id: int) -> Case | None:
    cases = (
        svc.session.execute(
            select(Case)
            .where(
                Case.counterparty_id == counterparty_id,
                Case.state.in_([*ACTIVE, CaseState.ESCALATED.value]),
            )
            .order_by(Case.period.desc(), Case.kind)
        )
        .scalars()
        .all()
    )
    return cases[0] if cases else None


# ---------------------------------------------------------------------- documents


def _document_context(svc: Services, case: Case, layout_key: str | None) -> DocumentContext:
    """Without a layout key: few-shot examples from this sender's past corrections.
    With one: the supplier layout's track record, used when scoring."""
    history = LayoutHistory()
    if layout_key is None:
        sender_corrections = (
            svc.session.execute(
                select(Correction)
                .join(Document, Document.id == Correction.document_id)
                .where(Document.counterparty_id == case.counterparty_id)
                .order_by(Correction.id.desc())
                .limit(5)
            )
            .scalars()
            .all()
        )
        history.examples = [
            (c.field, c.model_value or "", c.corrected_value or "") for c in sender_corrections
        ]
    else:
        history.accepted = len(
            svc.session.execute(
                select(Document.id)
                .where(
                    Document.layout_key == layout_key,
                    Document.status.in_(["accepted", "auto_accepted"]),
                )
                .limit(20)
            ).all()
        )
        corrections = (
            svc.session.execute(
                select(Correction)
                .where(Correction.layout_key == layout_key)
                .order_by(Correction.id.desc())
                .limit(20)
            )
            .scalars()
            .all()
        )
        history.corrected = len({c.document_id for c in corrections})
        history.examples = [
            (c.field, c.model_value or "", c.corrected_value or "") for c in corrections[:5]
        ]
    numbers = {
        normalise(
            "invoice_number", d.fields.get("invoice_number") or d.fields.get("bill_number") or ""
        )
        for d in svc.session.execute(
            select(Document).where(
                Document.counterparty_id == case.counterparty_id,
                Document.status.in_(["accepted", "auto_accepted"]),
            )
        ).scalars()
    } - {""}
    return DocumentContext(
        today=runtime.local(svc.now).date(),
        sender_name=case.counterparty.name,
        period=_month_bounds(case.period),
        known_numbers=numbers,
        # A client's documents go into the client's own books.
        own_gstins={case.counterparty.gstin}
        if case.counterparty.kind == "client" and case.counterparty.gstin
        else set(),
        history=history,
    )


def handle_document(svc: Services, case: Case, document: Document, message: Message) -> None:
    if document.status != "pending":
        return  # same file sent again: already handled
    read = read_file(Path(document.path).read_bytes(), document.media_type, svc.settings.ocr_engine)
    pipeline = svc.pipeline
    extraction = pipeline.extract(read, _document_context(svc, case, None))
    # Now that the supplier layout is known, score again with its track record (no new model call).
    extraction = pipeline.rescore(
        extraction, read, _document_context(svc, case, extraction.layout_key)
    )
    _store_extraction(svc, document, extraction, case)

    if extraction.status in {"duplicate", "unreadable"}:
        propose(
            svc,
            a.Escalate(
                case_id=case.id,
                reason=f"document {document.id}: {extraction.status}: "
                f"{'; '.join(extraction.reasons)}",
            ),
            key=f"escalate:doc:{document.id}",
            source="orchestrator",
            rationale="document could not be used as received",
        )
        return

    item = next(
        (
            i
            for i in case.items
            if i.status in {"missing", "needs_review"}
            and extraction.doc_type.value in (i.doc_types or [])
        ),
        None,
    )
    if item is None:
        audit.record(
            svc.session,
            actor="system",
            event="document_unmatched",
            entity="document",
            entity_id=document.id,
            data={"doc_type": extraction.doc_type.value},
            now=svc.now,
        )
        return
    if extraction.status == "needs_review":
        item.status = "needs_review"
        return  # staff review the fields; review_document() files it and drafts the voucher

    critical = [v for k, v in extraction.confidence.items() if k in CRITICAL_FIELDS]
    confidence = min(critical) if critical else min(extraction.confidence.values(), default=1.0)
    propose(
        svc,
        a.FileDocument(case_id=case.id, document_id=document.id, item_code=item.code),
        key=f"file:{document.id}:{item.code}",
        source="orchestrator",
        rationale=f"{extraction.doc_type.value} read via {', '.join(extraction.routes)}; "
        f"all checks passed",
        confidence=confidence,
    )
    if extraction.doc_type.value in svc.preset.ledger.draft_vouchers_for:
        try:
            voucher = draft_purchase_voucher(
                extraction.fields, case.counterparty.ledger_name, svc.preset.ledger
            )
        except ConnectorError:
            return
        propose(
            svc,
            a.PostVoucher(case_id=case.id, document_id=document.id, voucher=voucher.to_dict()),
            key=f"voucher:{document.id}",
            source="orchestrator",
            rationale="voucher drafted from an auto-accepted document",
            confidence=confidence,
        )


def _store_extraction(
    svc: Services, document: Document, extraction: Extraction, case: Case
) -> None:
    document.case_id = case.id
    document.doc_type = extraction.doc_type.value
    document.route = ",".join(extraction.routes)[:32]
    document.fields = extraction.fields
    document.confidence = extraction.confidence
    document.checks = {
        "passed": extraction.checks.passed,
        "problems": extraction.reasons,
        "alternatives": extraction.alternatives,
    }
    document.status = extraction.status
    document.layout_key = layout_key_for(extraction.doc_type.value, extraction.fields)
    audit.record(
        svc.session,
        actor="agent",
        event="document_read",
        entity="document",
        entity_id=document.id,
        data={
            "doc_type": document.doc_type,
            "status": document.status,
            "routes": extraction.routes,
            "confidence": extraction.confidence,
            "reasons": extraction.reasons,
        },
        now=svc.now,
    )


# ---------------------------------------------------------------------- replies


def case_context(svc: Services, case: Case, last_outbound: str) -> str:
    today = runtime.local(svc.now).date()
    lines = [
        f"Today: {today.isoformat()} ({today.strftime('%A')})",
        f"Business: {svc.preset.business_name}",
        f"Counterparty: {case.counterparty.name} ({case.counterparty.kind})",
        f"Case: {case.kind} for {case.period}, due {case.due_date.isoformat()}, state {case.state}",
        "Open items:",
        *[
            f"- {i.code}: {i.label} [{i.status}]"
            for i in case.items
            if i.status in {"missing", "needs_review"}
        ],
        f"Our last message: {last_outbound or '(none)'}",
    ]
    return "\n".join(lines)


def _tools(svc: Services, case: Case) -> dict:
    def history() -> str:
        rows = (
            svc.session.execute(
                select(Message)
                .where(Message.counterparty_id == case.counterparty_id)
                .order_by(Message.id.desc())
                .limit(6)
            )
            .scalars()
            .all()
        )
        return "\n".join(f"[{m.direction}] {m.body[:300]}" for m in reversed(rows))

    def checklist() -> str:
        return "\n".join(f"- {i.code}: {i.label} [{i.status}]" for i in case.items)

    def outstanding() -> str:
        amounts = [i for i in case.items if i.kind == "amount"]
        if not amounts:
            return "no amounts on this case"
        return "\n".join(
            f"- {i.reference}: due {i.amount_due}, paid {i.amount_received}" for i in amounts
        )

    return {"get_history": history, "get_checklist": checklist, "get_outstanding": outstanding}


def handle_reply(
    svc: Services, case: Case, message: Message, text: str, has_documents: bool
) -> None:
    last_out = (
        svc.session.execute(
            select(Message.body)
            .where(Message.counterparty_id == case.counterparty_id, Message.direction == "out")
            .order_by(Message.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        or ""
    )
    agent = ReplyAgent(svc.router, _tools(svc, case))
    interpretation, trace = agent.interpret(
        text,
        case_context(svc, case, last_out),
        {i.code for i in case.items},
        today=runtime.local(svc.now).date(),
    )
    audit.record(
        svc.session,
        actor="agent",
        event="reply_interpreted",
        entity="message",
        entity_id=message.id,
        data={
            "interpretation": interpretation.model_dump(mode="json"),
            "trace": trace.steps,
            "route": trace.route,
        },
        now=svc.now,
    )
    for proposal in map_interpretation(
        case, message, interpretation, has_documents, runtime.local(svc.now)
    ):
        action, key, rationale, confidence = proposal
        propose(svc, action, key=key, source="agent", rationale=rationale, confidence=confidence)


def map_interpretation(
    case: Case,
    message: Message,
    interpretation: a.ReplyInterpretation,
    has_documents: bool,
    now: datetime,
) -> list[tuple[a.Action, str, str, float | None]]:
    """Intents -> typed action proposals. Pure code: this is where the agent's reach ends."""
    out: list[tuple[a.Action, str, str, float | None]] = []
    summary = interpretation.summary or "see message"
    # A promise or a payment is shown with the client's own words, not the model's retelling:
    # the owner approves what the client said, and dates in the record are resolved in code.
    words = " ".join((message.body or "").split())
    quoted = (
        f'client wrote: "{words[:240]}{"..." if len(words) > 240 else ""}"' if words else summary
    )
    base = f"{message.id}"
    flags = screen(message.body or "")
    if flags:
        # Code decides, whatever the model read: a reply that tries to steer the agent only
        # ever reaches a person.
        return [
            (
                a.Escalate(case_id=case.id, reason=f"possible manipulation: {', '.join(flags)}"),
                f"escalate:screen:{base}",
                "reply matched the manipulation screen",
                None,
            )
        ]
    if interpretation.sentiment == "angry":
        out.append(
            (
                a.Escalate(case_id=case.id, reason=f"upset counterparty: {summary}"),
                f"escalate:angry:{base}",
                "angry or upset message",
                None,
            )
        )
    for found in interpretation.intents:
        c = found.confidence
        if found.intent is Intent.OPT_OUT and c >= 0.5:
            # Honoured even at moderate confidence: a wrong opt-out only stops reminders.
            out.append(
                (
                    a.PauseCase(case_id=case.id, reason="opt-out requested"),
                    f"pause:{base}",
                    "counterparty asked not to be messaged",
                    c,
                )
            )
            out.append(
                (
                    a.Escalate(case_id=case.id, reason="confirm opt-out with the person"),
                    f"escalate:optout:{base}",
                    "opt-out needs a human check",
                    c,
                )
            )
        elif found.intent in ALWAYS_ESCALATE or found.intent is Intent.WRONG_DOCUMENT:
            out.append(
                (
                    a.Escalate(case_id=case.id, reason=f"{found.intent.value}: {summary}"),
                    f"escalate:{found.intent.value}:{base}",
                    f"{found.intent.value} intent",
                    c,
                )
            )
        elif found.intent is Intent.PROMISE and found.date:
            today = now.date()
            if found.date < today or found.date > today + timedelta(days=60):
                out.append(
                    (
                        a.Escalate(
                            case_id=case.id, reason=f"promise date {found.date} looks wrong"
                        ),
                        f"escalate:promise:{base}",
                        "implausible promise date",
                        c,
                    )
                )
            else:
                out.append(
                    (
                        a.RecordPromise(
                            case_id=case.id,
                            promise_date=found.date,
                            amount=found.amount,
                            item_codes=found.item_codes,
                        ),
                        f"promise:{base}:{found.date}",
                        f"{quoted}; promised {found.date:%d %b %Y}",
                        c,
                    )
                )
        elif found.intent in {Intent.PAYMENT_MADE, Intent.PARTIAL_PAYMENT}:
            if found.amount:
                out.append(
                    (
                        a.RecordPayment(
                            case_id=case.id, amount=found.amount, reference=f"message {message.id}"
                        ),
                        f"payment:{base}:{found.amount}",
                        quoted,
                        c,
                    )
                )
            else:
                out.append(
                    (
                        a.Escalate(case_id=case.id, reason="says paid but the amount is not clear"),
                        f"escalate:payment:{base}",
                        "payment without amount",
                        c,
                    )
                )
        elif found.intent is Intent.DOCUMENT_SENT and not has_documents:
            out.append(
                (
                    a.ScheduleFollowup(case_id=case.id, at=now + timedelta(days=1)),
                    f"followup:{base}",
                    "says a document was sent; check again tomorrow",
                    c,
                )
            )
    return out


# ====================================================================== worker entry


def run_job(svc: Services, kind: str, payload: dict) -> None:
    if kind == "inbound":
        process_inbound(
            svc,
            int(payload["message_id"]),
            list(payload.get("document_ids", [])),
            bool(payload.get("audio")),
        )
    elif kind == "open_period":
        open_period(svc, str(payload["period"]))
    else:
        raise ValueError(f"unknown job kind {kind}")
