from datetime import datetime, timedelta, timezone

import pytest

from testos_contracts import ExecutionBudget
from testos_policy import AgentBudget, BudgetExceeded

_NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def test_reservation_prevents_double_spend() -> None:
    budget = AgentBudget(
        ExecutionBudget(max_input_tokens=100, max_output_tokens=10, max_cost=1, max_tool_calls=1)
    )
    budget.start(_NOW)
    reservation = budget.reserve(input_tokens=80, cost=0.8, tool_calls=1, now=_NOW)
    with pytest.raises(BudgetExceeded):
        budget.reserve(input_tokens=30, cost=0.3, tool_calls=1, now=_NOW)
    budget.settle(reservation.reservation_id)
    assert budget.input_tokens == 80
    assert budget.tool_calls == 1
    with pytest.raises(BudgetExceeded):
        budget.reserve(tool_calls=1, now=_NOW)


def test_release_restores_capacity() -> None:
    budget = AgentBudget(ExecutionBudget(max_cost=1))
    reservation = budget.reserve(cost=1, now=_NOW)
    assert budget.release(reservation.reservation_id)
    assert budget.available(_NOW)[2] == 1
    assert not budget.release(reservation.reservation_id)


def test_wall_budget_expires() -> None:
    budget = AgentBudget(ExecutionBudget(max_wall_seconds=10))
    budget.start(_NOW)
    with pytest.raises(BudgetExceeded, match="wall time"):
        budget.reserve(wall_seconds=1, now=_NOW + timedelta(seconds=11))


def test_actual_cost_cannot_exceed_reservation() -> None:
    budget = AgentBudget(ExecutionBudget(max_cost=1))
    reservation = budget.reserve(cost=0.5, now=_NOW)
    with pytest.raises(BudgetExceeded):
        budget.settle(reservation.reservation_id, actual_cost=0.6)
    assert budget.reservations
    budget.settle(reservation.reservation_id, actual_cost=0.4)
    assert budget.cost == 0.4


def test_invalid_reservations_are_rejected() -> None:
    budget = AgentBudget(ExecutionBudget(max_cost=1))
    with pytest.raises(ValueError):
        budget.reserve(cost=float("nan"), now=_NOW)
    with pytest.raises(ValueError):
        budget.reserve(input_tokens=-1, now=_NOW)
