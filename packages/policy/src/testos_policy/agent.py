import hashlib
import json
from datetime import datetime, timezone

from testos_contracts import (
    AccessContext,
    AccessDecision,
    AgentActionDecision,
    AgentActionOutcome,
    AgentActionRequest,
    AgentCapability,
    AgentProfile,
    ApprovalStatus,
    CapabilityLevel,
    HumanApproval,
    Permission,
    PrincipalKind,
    PrincipalStatus,
    TenantStatus,
)

from .authorization import authorize

_REQUIRED_PERMISSIONS: dict[AgentCapability, Permission | None] = {
    AgentCapability.SCENARIO_DRAFT: None,
    AgentCapability.SCENARIO_READ: Permission.SCENARIO_READ,
    AgentCapability.RUN_SUBMIT: Permission.RUN_SUBMIT,
    AgentCapability.REPORT_READ: Permission.REPORT_READ,
}


def agent_request_hash(request: AgentActionRequest) -> str:
    payload = request.model_dump(mode="json")
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _decision(
    request: AgentActionRequest,
    outcome: AgentActionOutcome,
    *reasons: str,
    approval_id: str | None = None,
) -> AgentActionDecision:
    return AgentActionDecision(
        outcome=outcome,
        request_hash=agent_request_hash(request),
        capability=request.capability,
        reasons=reasons,
        approval_id=approval_id,
    )


def evaluate_agent_action(
    profile: AgentProfile,
    context: AccessContext,
    request: AgentActionRequest,
    approval: HumanApproval | None = None,
    now: datetime | None = None,
) -> AgentActionDecision:
    evaluated_at = now or datetime.now(timezone.utc)
    if profile.tenant_id != context.tenant_id:
        return _decision(request, AgentActionOutcome.DENY, "agent profile tenant mismatch")
    if context.principal_kind != PrincipalKind.AGENT:
        return _decision(request, AgentActionOutcome.DENY, "caller is not an agent principal")
    if profile.principal_id != context.principal_id:
        return _decision(request, AgentActionOutcome.DENY, "agent profile does not match caller")
    if request.agent_principal_id != context.principal_id:
        return _decision(request, AgentActionOutcome.DENY, "request agent does not match caller")
    if context.tenant_status != TenantStatus.ACTIVE:
        return _decision(request, AgentActionOutcome.DENY, "tenant is suspended")
    if context.principal_status != PrincipalStatus.ACTIVE or profile.status != (
        PrincipalStatus.ACTIVE
    ):
        return _decision(request, AgentActionOutcome.DENY, "agent is disabled")
    if request.resource is not None and request.resource.tenant_id != context.tenant_id:
        return _decision(request, AgentActionOutcome.DENY, "resource belongs to another tenant")

    level = profile.capabilities.get(request.capability, CapabilityLevel.BLOCK)
    if level == CapabilityLevel.BLOCK:
        return _decision(request, AgentActionOutcome.DENY, "capability is blocked by policy")

    required_permission = _REQUIRED_PERMISSIONS.get(request.capability)
    if required_permission is not None:
        access = authorize(context, required_permission, request.resource)
        if access.decision == AccessDecision.DENY:
            return _decision(request, AgentActionOutcome.DENY, access.reason)

    if level == CapabilityLevel.ALLOW:
        return _decision(request, AgentActionOutcome.ALLOW, "capability and access checks passed")
    if approval is None:
        return _decision(request, AgentActionOutcome.REQUIRE_APPROVAL, "human approval required")

    request_hash = agent_request_hash(request)
    if approval.tenant_id != context.tenant_id:
        return _decision(request, AgentActionOutcome.DENY, "approval tenant mismatch")
    if approval.requester_principal_id != context.principal_id:
        return _decision(request, AgentActionOutcome.DENY, "approval belongs to another requester")
    if approval.request_hash != request_hash:
        return _decision(request, AgentActionOutcome.DENY, "approval does not match this request")
    if approval.status != ApprovalStatus.APPROVED:
        return _decision(request, AgentActionOutcome.DENY, "approval is not currently approved")
    if approval.expires_at <= evaluated_at:
        return _decision(request, AgentActionOutcome.DENY, "approval has expired")
    if approval.approver_kind != PrincipalKind.HUMAN or not approval.approved_by:
        return _decision(request, AgentActionOutcome.DENY, "approval is not human")
    if approval.approved_by == context.principal_id:
        return _decision(request, AgentActionOutcome.DENY, "agent cannot approve its own request")

    return _decision(
        request,
        AgentActionOutcome.ALLOW,
        "human approval and access checks passed",
        approval_id=approval.approval_id,
    )


def consume_agent_approval(
    approval: HumanApproval,
    now: datetime | None = None,
) -> HumanApproval:
    consumed_at = now or datetime.now(timezone.utc)
    if approval.status != ApprovalStatus.APPROVED:
        raise ValueError("only an approved approval can be consumed")
    if approval.expires_at <= consumed_at:
        raise ValueError("cannot consume an expired approval")
    return approval.model_copy(
        update={"status": ApprovalStatus.CONSUMED, "consumed_at": consumed_at}
    )
