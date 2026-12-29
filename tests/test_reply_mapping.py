from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.domain.actions import Intent, InterpretedIntent, ReplyInterpretation
from app.models import Case, Message
from app.orchestrator import map_interpretation

NOW = datetime(2026, 12, 2, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


def run(*intents, sentiment="neutral", has_documents=False):
    case = Case(id=7)
    message = Message(id=99, body="")
    interpretation = ReplyInterpretation(intents=list(intents), sentiment=sentiment, summary="x")
    return [
        p[0].type for p in map_interpretation(case, message, interpretation, has_documents, NOW)
    ]


def test_promise_with_a_plausible_date():
    assert run(
        InterpretedIntent(intent=Intent.PROMISE, confidence=0.9, date=date(2026, 12, 4))
    ) == ["record_promise"]


def test_promise_far_in_the_future_escalates():
    assert run(InterpretedIntent(intent=Intent.PROMISE, confidence=0.9, date=date(2027, 6, 1))) == [
        "escalate"
    ]


def test_payment_claim_becomes_a_proposal_not_a_fact():
    assert run(
        InterpretedIntent(intent=Intent.PAYMENT_MADE, confidence=0.99, amount=Decimal("23600"))
    ) == ["record_payment"]
    assert run(InterpretedIntent(intent=Intent.PAYMENT_MADE, confidence=0.99)) == ["escalate"]


def test_disputes_questions_and_anger_go_to_a_person():
    assert run(InterpretedIntent(intent=Intent.DISPUTE, confidence=0.9)) == ["escalate"]
    assert run(InterpretedIntent(intent=Intent.QUESTION, confidence=0.9)) == ["escalate"]
    assert run(InterpretedIntent(intent=Intent.SMALLTALK, confidence=0.9), sentiment="angry") == [
        "escalate"
    ]


def test_opt_out_pauses_and_escalates():
    assert run(InterpretedIntent(intent=Intent.OPT_OUT, confidence=0.6)) == [
        "pause_case",
        "escalate",
    ]


def test_no_intent_can_produce_a_filing_or_waiver():
    produced = set()
    for intent in Intent:
        produced |= set(
            run(
                InterpretedIntent(
                    intent=intent, confidence=1.0, amount=Decimal("1"), date=date(2026, 12, 4)
                )
            )
        )
    assert not produced & {
        "file_document",
        "waive_item",
        "change_due_date",
        "post_voucher",
        "send_freeform_message",
    }


def test_money_and_promise_cards_quote_the_client_not_the_model():
    message = Message(id=99, body="Paid 10,000 today,   balance by the 20th.")
    interpretation = ReplyInterpretation(
        intents=[
            InterpretedIntent(intent=Intent.PAYMENT_MADE, confidence=0.9, amount=Decimal("10000")),
            InterpretedIntent(intent=Intent.PROMISE, confidence=0.9, date=date(2026, 12, 20)),
        ],
        summary="balance due on a date the model got wrong",
    )
    reasons = [p[2] for p in map_interpretation(Case(id=7), message, interpretation, False, NOW)]
    assert reasons == [
        'client wrote: "Paid 10,000 today, balance by the 20th."',
        'client wrote: "Paid 10,000 today, balance by the 20th."; promised 20 Dec 2026',
    ]
