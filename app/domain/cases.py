"""Case state machine.

A case is one counterparty, one period and one checklist (documents and/or amounts due).
Transitions are deterministic code: the model only supplies interpretations, never a new state.
"""

from __future__ import annotations

from enum import StrEnum


class CaseState(StrEnum):
    OPEN = "open"
    REMINDED = "reminded"
    PARTIAL = "partial"
    PROMISED = "promised"
    ESCALATED = "escalated"
    PAUSED = "paused"
    COMPLETE = "complete"


class CaseEvent(StrEnum):
    REMINDER_SENT = "reminder_sent"
    ITEM_RECEIVED = "item_received"  # some required items still missing
    ALL_RECEIVED = "all_received"
    PROMISE_RECORDED = "promise_recorded"
    PROMISE_LAPSED = "promise_lapsed"
    FOLLOW_UP_DUE = "follow_up_due"
    ESCALATE = "escalate"
    RESOLVED = "resolved"  # staff resolved an escalation
    PAUSE = "pause"  # opt-out or staff pause
    RESUME = "resume"


ACTIVE_STATES = frozenset(
    {CaseState.OPEN, CaseState.REMINDED, CaseState.PARTIAL, CaseState.PROMISED}
)

# (from state, event) -> to state. Anything not listed is an illegal transition.
_TRANSITIONS: dict[tuple[CaseState, CaseEvent], CaseState] = {
    (CaseState.OPEN, CaseEvent.REMINDER_SENT): CaseState.REMINDED,
    (CaseState.OPEN, CaseEvent.ITEM_RECEIVED): CaseState.PARTIAL,
    (CaseState.OPEN, CaseEvent.ALL_RECEIVED): CaseState.COMPLETE,
    (CaseState.OPEN, CaseEvent.PROMISE_RECORDED): CaseState.PROMISED,
    (CaseState.OPEN, CaseEvent.PAUSE): CaseState.PAUSED,
    (CaseState.OPEN, CaseEvent.ESCALATE): CaseState.ESCALATED,
    (CaseState.REMINDED, CaseEvent.REMINDER_SENT): CaseState.REMINDED,
    (CaseState.REMINDED, CaseEvent.ITEM_RECEIVED): CaseState.PARTIAL,
    (CaseState.REMINDED, CaseEvent.ALL_RECEIVED): CaseState.COMPLETE,
    (CaseState.REMINDED, CaseEvent.PROMISE_RECORDED): CaseState.PROMISED,
    (CaseState.REMINDED, CaseEvent.ESCALATE): CaseState.ESCALATED,
    (CaseState.REMINDED, CaseEvent.PAUSE): CaseState.PAUSED,
    (CaseState.PARTIAL, CaseEvent.ITEM_RECEIVED): CaseState.PARTIAL,
    (CaseState.PARTIAL, CaseEvent.ALL_RECEIVED): CaseState.COMPLETE,
    (CaseState.PARTIAL, CaseEvent.FOLLOW_UP_DUE): CaseState.REMINDED,
    (CaseState.PARTIAL, CaseEvent.REMINDER_SENT): CaseState.REMINDED,
    (CaseState.PARTIAL, CaseEvent.PROMISE_RECORDED): CaseState.PROMISED,
    (CaseState.PARTIAL, CaseEvent.ESCALATE): CaseState.ESCALATED,
    (CaseState.PARTIAL, CaseEvent.PAUSE): CaseState.PAUSED,
    (CaseState.PROMISED, CaseEvent.PROMISE_LAPSED): CaseState.REMINDED,
    (CaseState.PROMISED, CaseEvent.ITEM_RECEIVED): CaseState.PARTIAL,
    (CaseState.PROMISED, CaseEvent.ALL_RECEIVED): CaseState.COMPLETE,
    (CaseState.PROMISED, CaseEvent.PROMISE_RECORDED): CaseState.PROMISED,
    (CaseState.PROMISED, CaseEvent.ESCALATE): CaseState.ESCALATED,
    (CaseState.PROMISED, CaseEvent.PAUSE): CaseState.PAUSED,
    (CaseState.ESCALATED, CaseEvent.RESOLVED): CaseState.REMINDED,
    (CaseState.ESCALATED, CaseEvent.ALL_RECEIVED): CaseState.COMPLETE,
    (CaseState.ESCALATED, CaseEvent.ITEM_RECEIVED): CaseState.ESCALATED,
    (CaseState.ESCALATED, CaseEvent.ESCALATE): CaseState.ESCALATED,
    (CaseState.ESCALATED, CaseEvent.PAUSE): CaseState.PAUSED,
    (CaseState.PAUSED, CaseEvent.RESUME): CaseState.REMINDED,
    (CaseState.PAUSED, CaseEvent.ALL_RECEIVED): CaseState.COMPLETE,
    (CaseState.PAUSED, CaseEvent.ITEM_RECEIVED): CaseState.PAUSED,
}


class IllegalTransition(ValueError):
    pass


def transition(state: CaseState, event: CaseEvent) -> CaseState:
    try:
        return _TRANSITIONS[(state, event)]
    except KeyError:
        raise IllegalTransition(f"{event} is not allowed in state {state}") from None


def can(state: CaseState, event: CaseEvent) -> bool:
    return (state, event) in _TRANSITIONS
