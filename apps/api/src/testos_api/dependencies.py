import os
from typing import cast

from fastapi import Header, HTTPException
from testos_contracts import AccessContext, PrincipalKind, Role
from testos_storage import context_from_token, list_object_grants

_ALLOWED_ROLES = {"owner", "admin", "operator", "viewer", "agent"}


def get_access_context(
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_testos_tenant_id: str | None = Header(default=None, alias="X-TestOS-Tenant-ID"),
    x_testos_principal_id: str | None = Header(default=None, alias="X-TestOS-Principal-ID"),
    x_testos_principal_kind: str | None = Header(default=None, alias="X-TestOS-Principal-Kind"),
    x_testos_roles: str | None = Header(default=None, alias="X-TestOS-Roles"),
) -> AccessContext:
    mode = os.getenv("TESTOS_AUTH_MODE", "trusted_headers")
    if mode == "local":
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="bearer token is required")
        context = context_from_token(authorization[7:].strip())
        if context is None:
            raise HTTPException(status_code=401, detail="invalid or expired session")
        return context
    if mode == "development":
        return AccessContext(
            tenant_id=os.getenv("TESTOS_DEV_TENANT_ID", "default"),
            principal_id=os.getenv("TESTOS_DEV_PRINCIPAL_ID", "local-admin"),
            principal_kind=PrincipalKind.HUMAN,
            roles=frozenset({"owner"}),
            authentication_mode="development",
        )
    if mode != "trusted_headers":
        raise HTTPException(status_code=503, detail="unsupported authentication mode")

    if not x_testos_tenant_id or not x_testos_principal_id:
        raise HTTPException(status_code=401, detail="trusted identity headers are required")
    try:
        principal_kind = PrincipalKind(x_testos_principal_kind or "HUMAN")
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="invalid principal kind") from exc
    parsed_roles = frozenset(
        role.strip() for role in (x_testos_roles or "").split(",") if role.strip()
    )
    if not parsed_roles or not parsed_roles.issubset(_ALLOWED_ROLES):
        raise HTTPException(status_code=401, detail="invalid or missing roles")
    roles = frozenset(cast(Role, role) for role in parsed_roles)
    grants = list_object_grants(x_testos_tenant_id, x_testos_principal_id)
    return AccessContext(
        tenant_id=x_testos_tenant_id,
        principal_id=x_testos_principal_id,
        principal_kind=principal_kind,
        roles=roles,
        object_grants=frozenset(grants),
        authentication_mode="trusted_headers",
    )
