"""Typed action proposals and their permission tiers.

Nothing in the system changes the outside world except by turning a proposal into an action
through the policy engine and the executor. Destructive actions (deleting or editing posted
entries, starting payments, changing bank details, messaging numbers that have not opted in) do
not exist as types, so no model output can ask for them.
"""

from __future__ import annotations

import datetime as dt
from datetime import date, datetime
from decimal import Decimal
from enum import IntEnum, StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


class Tier(StrEnum):
    INTERNAL = "internal"  # bookkeeping inside the system; always allowed (escalate, pause)
    LOW_RISK = "low_risk"  # may run automatically at autonomy level 2, within limits
    APPROVAL = "approval"  # always needs a human in v1


class Autonomy(IntEnum):
    SHADOW = 0  # propose only; nothing is sent or written
    SUGGEST = 1  # proposals go to the review queue
    ACT = 2  # low-risk actions run automatically within policy limits


class _Action(BaseModel):
    case_id: int


class SendTemplateReminder(_Action):
    type: Literal["send_template_reminder"] = "send_template_reminder"
    template: str
    slots: dict[str, str] = Field(default_factory=dict)


class FileDocument(_Action):
    type: Literal["file_document"] = "file_document"
    document_id: int
    item_code: str


class RecordPromise(_Action):
    type: Literal["record_promise"] = "record_promise"
    promise_date: date
    amount: Decimal | None = None
    item_codes: list[str] = Field(default_factory=list)


class ScheduleFollowup(_Action):
    type: Literal["schedule_followup"] = "schedule_followup"
    at: datetime


class PostVoucher(_Action):
    type: Literal["post_voucher"] = "post_voucher"
    document_id: int
    voucher: dict[str, Any]


class SendFreeformMessage(_Action):
    type: Literal["send_freeform_message"] = "send_freeform_message"
    text: str


class RecordPayment(_Action):
    type: Literal["record_payment"] = "record_payment"
    amount: Decimal
    reference: str = ""


class WaiveItem(_Action):
    type: Literal["waive_item"] = "waive_item"
    item_code: str
    reason: str


class ChangeDueDate(_Action):
    type: Literal["change_due_date"] = "change_due_date"
    due_date: date


class Escalate(_Action):
    type: Literal["escalate"] = "escalate"
    reason: str


class PauseCase(_Action):
    type: Literal["pause_case"] = "pause_case"
    reason: str


Action = Annotated[
    SendTemplateReminder
    | FileDocument
    | RecordPromise
    | ScheduleFollowup
    | PostVoucher
    | SendFreeformMessage
    | RecordPayment
    | WaiveItem
    | ChangeDueDate
    | Escalate
    | PauseCase,
    Field(discriminator="type"),
]


class ActionEnvelope(BaseModel):
    """Wrapper used to (de)serialise an action stored as JSON."""

    action: Action


TIERS: dict[str, Tier] = {
    "send_template_reminder": Tier.LOW_RISK,
    "file_document": Tier.LOW_RISK,
    "record_promise": Tier.LOW_RISK,
    "schedule_followup": Tier.LOW_RISK,
    "post_voucher": Tier.APPROVAL,
    "send_freeform_message": Tier.APPROVAL,
    "record_payment": Tier.APPROVAL,
    "waive_item": Tier.APPROVAL,
    "change_due_date": Tier.APPROVAL,
    "escalate": Tier.INTERNAL,
    "pause_case": Tier.INTERNAL,
}

MONEY_ACTIONS = frozenset({"post_voucher", "record_payment", "waive_item"})
OUTBOUND_ACTIONS = frozenset({"send_template_reminder", "send_freeform_message"})


def tier_of(action_type: str) -> Tier:
    return TIERS[action_type]


class Intent(StrEnum):
    DOCUMENT_SENT = "document_sent"
    PAYMENT_MADE = "payment_made"
    PARTIAL_PAYMENT = "partial_payment"
    PROMISE = "promise"
    QUESTION = "question"
    DISPUTE = "dispute"
    WRONG_DOCUMENT = "wrong_document"
    OPT_OUT = "opt_out"
    SMALLTALK = "smalltalk"
    UNCLEAR = "unclear"


# Intents that always go to a person, whatever the confidence.
ALWAYS_ESCALATE = frozenset({Intent.DISPUTE, Intent.UNCLEAR, Intent.QUESTION})


class InterpretedIntent(BaseModel):
    intent: Intent
    confidence: float = Field(ge=0.0, le=1.0)
    amount: Decimal | None = None
    # `dt.date`, not `date`: a field named `date` would hide the type while Pydantic resolves it.
    date: dt.date | None = None
    item_codes: list[str] = Field(default_factory=list)


class ReplyInterpretation(BaseModel):
    intents: list[InterpretedIntent]
    language: str = "en"
    sentiment: Literal["neutral", "positive", "negative", "angry"] = "neutral"
    summary: str = ""
