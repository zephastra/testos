import pytest
from pydantic import ValidationError
from testos_contracts import (
    AgentActionRequest,
    AgentCapability,
    ExecutionBudget,
    ToolDefinition,
    ToolInvocation,
)


def test_budget_rejects_non_finite_limits() -> None:
    with pytest.raises(ValidationError):
        ExecutionBudget(max_cost=float("inf"))
    with pytest.raises(ValidationError):
        ExecutionBudget(max_wall_seconds=float("nan"))


def test_budget_reservations_cannot_exceed_limits() -> None:
    with pytest.raises(ValidationError):
        ExecutionBudget(max_tool_calls=1, reserved_tool_calls=2)
    with pytest.raises(ValidationError):
        ExecutionBudget(max_cost=1, reserved_cost=2)


def test_tool_definition_is_disabled_unless_explicitly_enabled() -> None:
    tool = ToolDefinition(name="scenario_get", capability=AgentCapability.SCENARIO_READ)
    assert not tool.enabled
    assert tool.side_effects == "none"


def test_tool_invocation_rejects_oversized_arguments() -> None:
    request = AgentActionRequest(
        request_id="request-1",
        agent_principal_id="agent-1",
        capability=AgentCapability.SCENARIO_READ,
    )
    with pytest.raises(ValidationError):
        ToolInvocation(
            invocation_id="invocation-1",
            request=request,
            tool_name="scenario_get",
            arguments={"payload": "x" * 17000},
        )
