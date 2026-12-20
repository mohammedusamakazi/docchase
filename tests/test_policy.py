from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.domain.actions import Autonomy
from app.domain.cases import CaseState
from app.domain.policy import Outcome, PolicyContext, evaluate

IST = ZoneInfo("Asia/Kolkata")
NOON = datetime(2026, 12, 2, 12, 0, tzinfo=IST)


def ctx(**overrides):
    base = dict(
        now_local=NOON, kill_switch=False, autonomy=Autonomy.ACT, case_state=CaseState.REMINDED
    )
    base.update(overrides)
    return PolicyContext(**base)


def test_low_risk_action_at_level_two_is_allowed():
    assert evaluate("send_template_reminder", ctx()).outcome is Outcome.ALLOW


def test_internal_actions_run_even_with_the_kill_switch_on():
    assert evaluate("escalate", ctx(kill_switch=True)).outcome is Outcome.ALLOW


def test_kill_switch_denies_everything_else():
    assert evaluate("send_template_reminder", ctx(kill_switch=True)).outcome is Outcome.DENY


@pytest.mark.parametrize(
    "override",
    [
        dict(counterparty_opted_out=True),
        dict(counterparty_opted_in=False),
        dict(case_state=CaseState.COMPLETE),
        dict(reminders_sent=4),
    ],
)
def test_outbound_hard_stops(override):
    assert evaluate("send_template_reminder", ctx(**override)).outcome is Outcome.DENY


def test_shadow_mode_records_only():
    assert evaluate("file_document", ctx(autonomy=Autonomy.SHADOW)).outcome is Outcome.SHADOW


@pytest.mark.parametrize(
    "action",
    ["post_voucher", "record_payment", "waive_item", "change_due_date", "send_freeform_message"],
)
def test_money_and_freeform_actions_always_need_approval(action):
    decision = evaluate(action, ctx())
    assert decision.outcome is Outcome.APPROVE
    if action in {"post_voucher", "record_payment", "waive_item"}:
        assert decision.approver_role == "owner"


def test_low_confidence_goes_to_review():
    decision = evaluate("record_promise", ctx(confidence=0.6))
    assert decision.outcome is Outcome.APPROVE
    assert any("confidence" in r for r in decision.reasons)


def test_quiet_hours_defer_to_the_morning():
    late = datetime(2026, 12, 2, 21, 30, tzinfo=IST)
    decision = evaluate("send_template_reminder", ctx(now_local=late))
    assert decision.outcome is Outcome.DEFER
    assert decision.retry_at == datetime(2026, 12, 3, 9, 0, tzinfo=IST)


def test_weekly_and_daily_limits_defer():
    assert (
        evaluate("send_template_reminder", ctx(sent_to_counterparty_last_7_days=2)).outcome
        is Outcome.DEFER
    )
    assert evaluate("send_template_reminder", ctx(outbound_today=200)).outcome is Outcome.DEFER
