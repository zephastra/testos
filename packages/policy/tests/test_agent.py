from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from testos_contracts import (
    AccessContext,
    AgentActionOutcome,
    AgentActionRequest,
    AgentCapability,
    AgentProfile,
    ApprovalStatus,
    CapabilityLevel,
    HumanApproval,
    ObjectGrant,
    Permission,
    PrincipalKind,
    PrincipalStatus,
    ResourceKind,
    ResourceRef,
)
from testos_policy import (
    agent_request_hash,
    consume_agent_approval,
    evaluate_agent_action,
)

_NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def _context(**updates: object) -> AccessContext:
    payload: dict[str, object] = {
        "tenant_id": "tenant-a",
        "principal_id": "agent-1",
        "principal_kind": PrincipalKind.AGENT,
        "roles": {"agent"},
    }
    payload.update(updates)
    return AccessContext.model_validate(payload)


def _profile(**updates: object) -> AgentProfile:
    payload: dict[str, object] = {
        "id": "profile-1",
        "tenant_id": "tenant-a",
        "principal_id": "agent-1",
        "capabilities": {AgentCapability.RUN_SUBMIT: CapabilityLevel.ASK_FIRST},
    }
    payload.update(updates)
    return AgentProfile.model_validate(payload)


def _request(**updates: object) -> AgentActionRequest:
    payload: dict[str, object] = {
        "request_id": "request-1",
        "agent_principal_id": "agent-1",
        "capability": AgentCapability.RUN_SUBMIT,
        "resource": ResourceRef(
            kind=ResourceKind.SCENARIO,
            id="scenario-1",
            tenant_id="tenant-a",
        ),
        "parameters": {"environment": "staging"},
    }
    payload.update(updates)
    return AgentActionRequest.model_validate(payload)


def _approval(request: AgentActionRequest, **updates: object) -> HumanApproval:
    payload: dict[str, object] = {
        "approval_id": "approval-1",
        "request_hash": agent_request_hash(request),
        "tenant_id": "tenant-a",
        "requester_principal_id": "agent-1",
        "requested_at": _NOW - timedelta(minutes=1),
        "expires_at": _NOW + timedelta(minutes=5),
        "status": ApprovalStatus.APPROVED,
        "approved_by": "human-1",
        "approver_kind": PrincipalKind.HUMAN,
        "approved_at": _NOW - timedelta(seconds=30),
    }
    payload.update(updates)
    return HumanApproval.model_validate(payload)


def test_request_hash_is_canonical() -> None:
    first = _request(parameters={"a": 1, "b": 2})
    second = _request(parameters={"b": 2, "a": 1})
    assert agent_request_hash(first) == agent_request_hash(second)
    assert agent_request_hash(first) != agent_request_hash(_request(parameters={"a": 2}))


def test_unknown_capability_defaults_to_block() -> None:
    profile = _profile(capabilities={})
    decision = evaluate_agent_action(profile, _context(), _request(), now=_NOW)
    assert decision.outcome == AgentActionOutcome.DENY
    assert "blocked" in decision.reasons[0]


def test_non_delegable_capability_cannot_be_enabled() -> None:
    with pytest.raises(ValidationError, match="cannot be delegated"):
        _profile(capabilities={AgentCapability.ORACLE_CHANGE: CapabilityLevel.ALLOW})


def test_allow_draft_does_not_require_resource_permission() -> None:
    profile = _profile(capabilities={AgentCapability.SCENARIO_DRAFT: CapabilityLevel.ALLOW})
    request = _request(capability=AgentCapability.SCENARIO_DRAFT, resource=None)
    decision = evaluate_agent_action(profile, _context(roles=set()), request, now=_NOW)
    assert decision.outcome == AgentActionOutcome.ALLOW


def test_ask_first_without_approval_requires_human() -> None:
    decision = evaluate_agent_action(_profile(), _context(), _request(), now=_NOW)
    assert decision.outcome == AgentActionOutcome.REQUIRE_APPROVAL


def test_matching_human_approval_allows_once() -> None:
    request = _request()
    approval = _approval(request)
    decision = evaluate_agent_action(_profile(), _context(), request, approval, _NOW)
    assert decision.outcome == AgentActionOutcome.ALLOW
    assert decision.approval_id == "approval-1"

    consumed = consume_agent_approval(approval, _NOW)
    replay = evaluate_agent_action(_profile(), _context(), request, consumed, _NOW)
    assert replay.outcome == AgentActionOutcome.DENY
    assert "not currently approved" in replay.reasons[0]


def test_approval_is_bound_to_request_parameters() -> None:
    approval = _approval(_request())
    changed = _request(parameters={"environment": "production"})
    decision = evaluate_agent_action(_profile(), _context(), changed, approval, _NOW)
    assert decision.outcome == AgentActionOutcome.DENY
    assert "does not match" in decision.reasons[0]


def test_expired_approval_is_denied() -> None:
    request = _request()
    approval = _approval(request, expires_at=_NOW)
    decision = evaluate_agent_action(_profile(), _context(), request, approval, _NOW)
    assert decision.outcome == AgentActionOutcome.DENY
    assert "expired" in decision.reasons[0]


def test_agent_cannot_approve_itself() -> None:
    request = _request()
    with pytest.raises(ValidationError, match="own action"):
        _approval(request, approved_by="agent-1")


def test_agent_review_does_not_count_as_human_approval() -> None:
    request = _request()
    with pytest.raises(ValidationError, match="human approver"):
        _approval(request, approved_by="review-agent", approver_kind=PrincipalKind.AGENT)


def test_approval_does_not_bypass_resource_permission() -> None:
    request = _request()
    approval = _approval(request)
    decision = evaluate_agent_action(
        _profile(), _context(roles={"viewer"}), request, approval, _NOW
    )
    assert decision.outcome == AgentActionOutcome.DENY


def test_cross_tenant_resource_is_denied_before_approval() -> None:
    request = _request(
        resource=ResourceRef(kind=ResourceKind.SCENARIO, id="s1", tenant_id="tenant-b")
    )
    decision = evaluate_agent_action(_profile(), _context(roles={"owner"}), request, now=_NOW)
    assert decision.outcome == AgentActionOutcome.DENY
    assert "another tenant" in decision.reasons[0]


def test_profile_cannot_be_used_by_another_principal() -> None:
    decision = evaluate_agent_action(
        _profile(), _context(principal_id="agent-2"), _request(), now=_NOW
    )
    assert decision.outcome == AgentActionOutcome.DENY
    assert "does not match" in decision.reasons[0]


def test_disabled_agent_is_denied() -> None:
    decision = evaluate_agent_action(
        _profile(status=PrincipalStatus.DISABLED), _context(), _request(), now=_NOW
    )
    assert decision.outcome == AgentActionOutcome.DENY


def test_object_grant_can_authorize_run_submit() -> None:
    request = _request()
    context = _context(roles=set())
    resource = request.resource
    assert resource is not None
    object_grant = ObjectGrant(
        resource=resource,
        principal_id="agent-1",
        permissions=frozenset({Permission.RUN_SUBMIT}),
    )
    grant = context.model_copy(update={"object_grants": {object_grant}})
    decision = evaluate_agent_action(_profile(), grant, request, _approval(request), _NOW)
    assert decision.outcome == AgentActionOutcome.ALLOW
