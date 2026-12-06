import pytest

from app.domain.cases import CaseEvent, CaseState, IllegalTransition, can, transition


def test_happy_path():
    state = transition(CaseState.OPEN, CaseEvent.REMINDER_SENT)
    state = transition(state, CaseEvent.ITEM_RECEIVED)
    assert transition(state, CaseEvent.ALL_RECEIVED) is CaseState.COMPLETE


def test_lapsed_promise_returns_to_reminded():
    assert transition(CaseState.PROMISED, CaseEvent.PROMISE_LAPSED) is CaseState.REMINDED


def test_complete_is_final():
    for event in CaseEvent:
        assert not can(CaseState.COMPLETE, event)
    with pytest.raises(IllegalTransition):
        transition(CaseState.COMPLETE, CaseEvent.REMINDER_SENT)


def test_paused_case_cannot_be_reminded():
    assert not can(CaseState.PAUSED, CaseEvent.REMINDER_SENT)
