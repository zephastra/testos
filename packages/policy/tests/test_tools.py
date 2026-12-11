from datetime import UTC, datetime, timedelta

import pytest
from testos_contracts import (
    AccessContext,
    AgentActionRequest,
    AgentCapability,
    AgentProfile,
    ApprovalStatus,
    CapabilityLevel,
    ExecutionBudget,
    HumanApproval,
    ObjectGrant,
    Permission,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    ToolDefinition,
    ToolInvocation,
)
from testos_policy import (
    AgentBudget,
    ToolArgumentError,
    ToolExecutor,
    agent_request_hash,
    consume_agent_approval,
    validate_tool_arguments,
)

_NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def _context() -> AccessContext:
    return AccessContext(
        tenant_id="tenant-a",
        principal_id="agent-1",
        principal_kind=PrincipalKind.AGENT,
        roles=frozenset({"agent"}),
        object_grants=frozenset(
            {
                ObjectGrant(
                    resource=ResourceRef(
                        kind=ResourceKind.SCENARIO, id="scenario-1", tenant_id="tenant-a"
                    ),
                    principal_id="agent-1",
                    permissions=frozenset({Permission.SCENARIO_READ}),
                ),
            }
        ),
    )


def _profile(level: CapabilityLevel = CapabilityLevel.ALLOW) -> AgentProfile:
    return AgentProfile(
        id="profile-1",
        tenant_id="tenant-a",
        principal_id="agent-1",
        capabilities={AgentCapability.SCENARIO_READ: level},
    )


def _invocation(**updates: object) -> ToolInvocation:
    payload: dict[str, object] = {
        "invocation_id": "invocation-1",
        "request": AgentActionRequest(
            request_id="request-1",
            agent_principal_id="agent-1",
            capability=AgentCapability.SCENARIO_READ,
            resource=ResourceRef(kind=ResourceKind.SCENARIO, id="scenario-1", tenant_id="tenant-a"),
        ),
        "tool_name": "scenario_get",
    }
    payload.update(updates)
    return ToolInvocation.model_validate(payload)


def _tool(**updates: object) -> ToolDefinition:
    payload: dict[str, object] = {
        "name": "scenario_get",
        "capability": AgentCapability.SCENARIO_READ,
        "parameter_schema": {
            "type": "object",
            "properties": {"scenario_id": {"type": "string", "minLength": 1}},
            "required": ["scenario_id"],
            "additionalProperties": False,
        },
    }
    payload.update(updates)
    return ToolDefinition.model_validate(payload)


def _approval(invocation: ToolInvocation) -> HumanApproval:
    return HumanApproval(
        approval_id="approval-1",
        request_hash=agent_request_hash(invocation.request),
        tenant_id="tenant-a",
        requester_principal_id="agent-1",
        requested_at=_NOW - timedelta(minutes=1),
        expires_at=_NOW + timedelta(minutes=5),
        status=ApprovalStatus.APPROVED,
        approved_by="human-1",
        approver_kind=PrincipalKind.HUMAN,
        approved_at=_NOW,
    )


def test_tool_schema_rejects_unknown_and_wrong_types() -> None:
    with pytest.raises(ToolArgumentError):
        validate_tool_arguments({"scenario_id": "x", "extra": True}, _tool().parameter_schema)
    with pytest.raises(ToolArgumentError):
        validate_tool_arguments({"scenario_id": 1}, _tool().parameter_schema)
    validate_tool_arguments({"scenario_id": "scenario-1"}, _tool().parameter_schema)


def test_tools_are_disabled_by_default() -> None:
    executor = ToolExecutor()
    executor.register(_tool())
    result = executor.execute(
        _invocation(arguments={"scenario_id": "scenario-1"}), _profile(), _context(), now=_NOW
    )
    assert result.status == "FAILED"
    assert result.reasons == ("tool is disabled",)
    assert executor.audit_event(result).decision.value == "DENY"


def test_idempotent_tool_execution_does_not_repeat_side_effects() -> None:
    calls: list[str] = []
    executor = ToolExecutor()

    def handler(invocation: ToolInvocation, context: AccessContext) -> dict[str, bool]:
        calls.append("called")
        return {"ok": True}

    executor.register(_tool(enabled=True), handler)
    invocation = _invocation(arguments={"scenario_id": "scenario-1"})
    first = executor.execute(invocation, _profile(), _context(), now=_NOW)
    second = executor.execute(invocation, _profile(), _context(), now=_NOW)
    assert first.status == second.status == "SUCCEEDED"
    assert first.result_digest == second.result_digest
    assert calls == ["called"]
    assert executor.budget.tool_calls == 1


def test_invocation_id_cannot_be_reused_with_different_arguments() -> None:
    executor = ToolExecutor()
    executor.register(_tool(enabled=True), lambda invocation, context: {"ok": True})
    first = _invocation(arguments={"scenario_id": "scenario-1"})
    assert executor.execute(first, _profile(), _context(), now=_NOW).status == "SUCCEEDED"
    with pytest.raises(ToolArgumentError, match="reused"):
        executor.execute(
            first.model_copy(update={"arguments": {"scenario_id": "scenario-2"}}),
            _profile(),
            _context(),
            now=_NOW,
        )


def test_tool_session_call_limit_is_enforced() -> None:
    executor = ToolExecutor()
    executor.register(_tool(enabled=True), lambda invocation, context: {"ok": True})
    first = _invocation(arguments={"scenario_id": "scenario-1"})
    second = first.model_copy(update={"invocation_id": "invocation-2"})
    assert executor.execute(first, _profile(), _context(), now=_NOW).status == "SUCCEEDED"
    result = executor.execute(second, _profile(), _context(), now=_NOW)
    assert result.status == "FAILED"
    assert result.reasons == ("tool session call limit reached",)


def test_tool_budget_denial_does_not_call_handler() -> None:
    executor = ToolExecutor(AgentBudget(ExecutionBudget(max_tool_calls=0)))
    executor.register(_tool(enabled=True), lambda invocation, context: {"unexpected": True})
    result = executor.execute(
        _invocation(arguments={"scenario_id": "scenario-1"}), _profile(), _context(), now=_NOW
    )
    assert result.status == "FAILED"
    assert "tool calls" in result.reasons[0]


def test_approval_requires_consumer_and_cannot_be_replayed() -> None:
    executor = ToolExecutor()
    executor.register(
        _tool(enabled=True, max_calls_per_session=2), lambda invocation, context: {"ok": True}
    )
    invocation = _invocation(arguments={"scenario_id": "scenario-1"})
    approval = _approval(invocation)
    first = executor.execute(
        invocation, _profile(CapabilityLevel.ASK_FIRST), _context(), approval, now=_NOW
    )
    assert first.status == "FAILED"
    assert first.reasons == ("approval requires a transactional consumer",)

    second = executor.execute(
        invocation.model_copy(update={"invocation_id": "invocation-2"}),
        _profile(CapabilityLevel.ASK_FIRST),
        _context(),
        approval,
        approval_consumer=lambda approval: consume_agent_approval(approval, now=_NOW),
        now=_NOW,
    )
    assert second.status == "SUCCEEDED"
    third = executor.execute(
        invocation.model_copy(update={"invocation_id": "invocation-3"}),
        _profile(CapabilityLevel.ASK_FIRST),
        _context(),
        approval,
        approval_consumer=lambda approval: consume_agent_approval(approval, now=_NOW),
        now=_NOW,
    )
    assert third.status == "FAILED"
    assert third.reasons == ("approval was already consumed",)


def test_external_side_effects_always_require_approval() -> None:
    executor = ToolExecutor()
    executor.register(
        _tool(enabled=True, side_effects="external"),
        lambda invocation, context: {"unexpected": True},
    )
    result = executor.execute(
        _invocation(arguments={"scenario_id": "scenario-1"}), _profile(), _context(), now=_NOW
    )
    assert result.status == "CANCELLED"
    assert result.reasons == ("human approval required",)
    invocation = _invocation(arguments={"scenario_id": "scenario-1"})
    approved = executor.execute(
        invocation.model_copy(update={"invocation_id": "invocation-approved"}),
        _profile(),
        _context(),
        _approval(invocation),
        approval_consumer=lambda approval: consume_agent_approval(approval, now=_NOW),
        now=_NOW,
    )
    assert approved.status == "SUCCEEDED"
    assert approved.approval_id == "approval-1"


def test_tool_capability_mismatch_is_rejected() -> None:
    executor = ToolExecutor()
    executor.register(
        _tool(enabled=True, capability=AgentCapability.REPORT_READ),
        lambda invocation, context: {"ok": True},
    )
    result = executor.execute(
        _invocation(arguments={"scenario_id": "scenario-1"}), _profile(), _context(), now=_NOW
    )
    assert result.status == "FAILED"
    assert result.reasons == ("tool capability does not match request",)


def test_audit_event_contains_traceability_fields() -> None:
    executor = ToolExecutor()
    executor.register(_tool(enabled=True), lambda invocation, context: {"ok": True})
    invocation = _invocation(arguments={"scenario_id": "scenario-1"})
    result = executor.execute(invocation, _profile(), _context(), now=_NOW)
    event = executor.audit_event(result)
    assert event.action == "agent.tool.execute"
    assert event.metadata["request_hash"] == result.request_hash
    assert event.decision.value == "ALLOW"


def test_tool_requires_scenario_read_grant_for_agent() -> None:
    executor = ToolExecutor()
    executor.register(_tool(enabled=True), lambda invocation, context: {"unexpected": True})
    context = _context().model_copy(update={"object_grants": frozenset()})
    result = executor.execute(
        _invocation(arguments={"scenario_id": "scenario-1"}), _profile(), context, now=_NOW
    )
    assert result.status == "FAILED"
    assert result.reasons == ("no role or object grant permits access",)
