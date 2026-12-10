from testos_contracts import (
    AccessContext,
    AccessDecision,
    AuthorizationDecision,
    Permission,
    PrincipalStatus,
    ResourceRef,
    Role,
    TenantStatus,
)

_ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    "owner": frozenset(Permission),
    # Member, tenant, workspace and approval administration are owner-only in v1.
    "admin": frozenset(Permission),
    "operator": frozenset(
        {
            Permission.SCENARIO_CREATE,
            Permission.SCENARIO_READ,
            Permission.RUN_SUBMIT,
            Permission.RUN_READ,
            Permission.REPORT_READ,
            Permission.DRIVER_READ,
        }
    ),
    "viewer": frozenset(
        {
            Permission.SCENARIO_READ,
            Permission.RUN_READ,
            Permission.REPORT_READ,
            Permission.DRIVER_READ,
        }
    ),
    "agent": frozenset(
        {Permission.RUN_SUBMIT, Permission.RUN_READ, Permission.REPORT_READ, Permission.DRIVER_READ}
    ),
    # Access management is intentionally not delegatable through object grants.
}


def _deny(
    permission: Permission,
    resource: ResourceRef | None,
    reason: str,
) -> AuthorizationDecision:
    return AuthorizationDecision(
        decision=AccessDecision.DENY,
        permission=permission,
        resource=resource,
        reason=reason,
    )


def authorize(
    context: AccessContext,
    permission: Permission,
    resource: ResourceRef | None = None,
) -> AuthorizationDecision:
    if context.tenant_status != TenantStatus.ACTIVE:
        return _deny(permission, resource, "tenant is suspended")
    if context.principal_status != PrincipalStatus.ACTIVE:
        return _deny(permission, resource, "principal is disabled")
    if resource is not None and resource.tenant_id != context.tenant_id:
        return _deny(permission, resource, "resource belongs to a different tenant")

    role_permissions: set[Permission] = set()
    for role in context.roles:
        role_permissions.update(_ROLE_PERMISSIONS[role])
    if permission in role_permissions:
        return AuthorizationDecision(
            decision=AccessDecision.ALLOW,
            permission=permission,
            resource=resource,
            reason="role grants permission",
        )

    if resource is not None and permission != Permission.ACCESS_MANAGE:
        for grant in context.object_grants:
            if (
                grant.principal_id == context.principal_id
                and grant.resource.kind == resource.kind
                and grant.resource.id == resource.id
                and grant.resource.tenant_id == resource.tenant_id
                and permission in grant.permissions
            ):
                return AuthorizationDecision(
                    decision=AccessDecision.ALLOW,
                    permission=permission,
                    resource=resource,
                    reason="object grant permits access",
                )

    return _deny(permission, resource, "no role or object grant permits access")


def require_permission(
    context: AccessContext,
    permission: Permission,
    resource: ResourceRef | None = None,
) -> AuthorizationDecision:
    decision = authorize(context, permission, resource)
    if decision.decision == AccessDecision.DENY:
        raise PermissionError(decision.reason)
    return decision
