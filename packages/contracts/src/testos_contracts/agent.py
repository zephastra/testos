from datetime import datetime, timezone
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .access import ResourceRef
from .enums import (
    AgentActionOutcome,
    AgentCapability,
    ApprovalStatus,
    CapabilityLevel,
    PrincipalKind,
    PrincipalStatus,
)

_NON_DELEGABLE_CAPABILITIES = frozenset(
    {
        AgentCapability.ORACLE_CHANGE,
        AgentCapability.APPROVAL_DECIDE,
        AgentCapability.PERMISSION_CHANGE,
        AgentCapability.EVIDENCE_DELETE,
        AgentCapability.PRODUCTION_EXECUTE,
        AgentCapability.SECRET_READ,
        AgentCapability.WAIVER,
    }
)


class AgentProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    principal_id: str = Field(min_length=1, max_length=128)
    status: PrincipalStatus = PrincipalStatus.ACTIVE
    capabilities: dict[AgentCapability, CapabilityLevel] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_capabilities(self) -> Self:
        for capability, level in self.capabilities.items():
            if capability in _NON_DELEGABLE_CAPABILITIES and level != CapabilityLevel.BLOCK:
                raise ValueError(f"capability cannot be delegated to an agent: {capability.value}")
        return self


class AgentActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request_id: str = Field(min_length=1, max_length=128)
    agent_principal_id: str = Field(min_length=1, max_length=128)
    capability: AgentCapability
    resource: ResourceRef | None = None
    parameters: dict[str, object] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_parameter_size(self) -> Self:
        payload = self.model_dump_json()
        if len(payload.encode("utf-8")) > 16384:
            raise ValueError("agent action parameters exceed 16 KiB")
        return self


class HumanApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    approval_id: str = Field(min_length=1, max_length=128)
    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    tenant_id: str = Field(min_length=1, max_length=128)
    requester_principal_id: str = Field(min_length=1, max_length=128)
    requested_at: datetime
    expires_at: datetime
    status: ApprovalStatus = ApprovalStatus.PENDING
    approved_by: str | None = Field(default=None, max_length=128)
    approver_kind: PrincipalKind | None = None
    approved_at: datetime | None = None
    consumed_at: datetime | None = None
    reason: str = Field(default="", max_length=2048)

    @model_validator(mode="after")
    def validate_approval(self) -> Self:
        timestamps = (
            self.requested_at,
            self.expires_at,
            self.approved_at,
            self.consumed_at,
        )
        if any(value is not None and value.tzinfo is None for value in timestamps):
            raise ValueError("approval timestamps must be timezone-aware")
        if self.expires_at <= self.requested_at:
            raise ValueError("approval expiry must be after request time")
        if self.status in {ApprovalStatus.APPROVED, ApprovalStatus.CONSUMED}:
            if not self.approved_by or self.approver_kind != PrincipalKind.HUMAN:
                raise ValueError("approval requires a named human approver")
            if self.approved_by == self.requester_principal_id:
                raise ValueError("requester cannot approve their own action")
            if self.approved_at is None:
                raise ValueError("approved approval requires approved_at")
            if not self.requested_at <= self.approved_at <= self.expires_at:
                raise ValueError("approval time must be within the request validity window")
        if self.status == ApprovalStatus.CONSUMED and self.consumed_at is None:
            raise ValueError("consumed approval requires consumed_at")
        return self


class AgentActionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    outcome: AgentActionOutcome
    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    capability: AgentCapability
    reasons: tuple[str, ...] = ()
    approval_id: str | None = None
    policy_version: str = "agent-policy-v1"
    decided_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
