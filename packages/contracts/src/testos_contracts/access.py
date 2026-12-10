from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .enums import (
    AccessDecision,
    Permission,
    PrincipalKind,
    PrincipalStatus,
    ResourceKind,
    TenantStatus,
)

Role = Literal["owner", "admin", "operator", "viewer", "agent"]


class Tenant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    status: TenantStatus = TenantStatus.ACTIVE


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    kind: PrincipalKind
    display_name: str = Field(min_length=1, max_length=256)
    status: PrincipalStatus = PrincipalStatus.ACTIVE


class ResourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: ResourceKind
    id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    owner_principal_id: str | None = Field(default=None, max_length=128)


class ObjectGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    resource: ResourceRef
    principal_id: str = Field(min_length=1, max_length=128)
    permissions: frozenset[Permission]


class AccessContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str = Field(min_length=1, max_length=128)
    principal_id: str = Field(min_length=1, max_length=128)
    principal_kind: PrincipalKind
    principal_status: PrincipalStatus = PrincipalStatus.ACTIVE
    tenant_status: TenantStatus = TenantStatus.ACTIVE
    roles: frozenset[Role] = Field(default_factory=frozenset)
    object_grants: frozenset[ObjectGrant] = Field(default_factory=frozenset)
    authentication_mode: Literal["development", "trusted_headers", "local"] = "development"
    user_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)


class ScenarioRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    owner_principal_id: str = Field(min_length=1, max_length=128)
    spec_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    spec: dict[str, object] | None = None


class AuthorizationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: AccessDecision
    permission: Permission
    resource: ResourceRef | None = None
    reason: str
    policy_version: str = "access-v1"


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(min_length=1, max_length=128)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tenant_id: str = Field(min_length=1, max_length=128)
    actor_principal_id: str = Field(min_length=1, max_length=128)
    actor_kind: PrincipalKind
    action: str = Field(min_length=1, max_length=128)
    resource: ResourceRef
    decision: AccessDecision
    reason: str = Field(default="", max_length=2048)
    policy_version: str = Field(default="access-v1", max_length=64)
    metadata: dict[str, object] = Field(default_factory=dict)
    previous_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    event_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
