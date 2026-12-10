from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .access import Role
from .enums import PrincipalStatus, TenantStatus

AuthProvider = Literal["local", "oidc"]


class UserIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    display_name: str = Field(min_length=1, max_length=256)
    provider: AuthProvider = "local"
    subject: str = Field(min_length=1, max_length=512)
    status: PrincipalStatus = PrincipalStatus.ACTIVE
    created_at: datetime


class TenantMembership(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=128)
    principal_id: str = Field(min_length=1, max_length=128)
    roles: frozenset[Role]
    status: PrincipalStatus = PrincipalStatus.ACTIVE


class TenantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    status: TenantStatus = TenantStatus.ACTIVE


class Workspace(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    status: TenantStatus = TenantStatus.ACTIVE
    created_at: datetime


class Project(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    workspace_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    status: TenantStatus = TenantStatus.ACTIVE
    created_at: datetime


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    email: str = Field(min_length=3, max_length=320, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=1024)
    tenant_id: str = Field(min_length=1, max_length=128)


class LoginResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    access_token: str = Field(min_length=32, max_length=512)
    token_type: Literal["Bearer"] = "Bearer"
    expires_at: datetime
    tenant_id: str
    principal_id: str
    display_name: str
    roles: frozenset[Role]


class MemberInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    email: str = Field(min_length=3, max_length=320, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    display_name: str = Field(min_length=1, max_length=256)
    roles: frozenset[Role] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_roles(self) -> Self:
        if "owner" in self.roles and len(self.roles) > 1:
            raise ValueError("owner role must not be combined with other roles")
        return self


class PasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    password: str = Field(min_length=12, max_length=1024, repr=False)


class MembershipUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    roles: frozenset[Role] | None = Field(default=None, min_length=1)
    status: PrincipalStatus | None = None

    @model_validator(mode="after")
    def validate_owner(self) -> Self:
        if self.roles and "owner" in self.roles and len(self.roles) > 1:
            raise ValueError("owner role must not be combined with other roles")
        return self


class WorkspaceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9-]{1,126}$")
    name: str = Field(min_length=1, max_length=256)


class ProjectInput(WorkspaceInput):
    workspace_id: str = Field(min_length=1, max_length=128)


class OIDCConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Literal["oidc"] = "oidc"
    configured: bool
    issuer: str | None = None
    client_id: str | None = None
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    jwks_uri: str | None = None
    note: str = "Discovery and callback integration require deployment configuration."
