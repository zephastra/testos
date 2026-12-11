import pytest
from testos_contracts import (
    AccessContext,
    AccessDecision,
    ObjectGrant,
    Permission,
    PrincipalKind,
    PrincipalStatus,
    ResourceKind,
    ResourceRef,
    TenantStatus,
)
from testos_policy import authorize, require_permission


def _context(**updates: object) -> AccessContext:
    payload: dict[str, object] = {
        "tenant_id": "tenant-a",
        "principal_id": "user-1",
        "principal_kind": PrincipalKind.HUMAN,
        "roles": {"viewer"},
    }
    payload.update(updates)
    return AccessContext.model_validate(payload)


def _resource(tenant_id: str = "tenant-a") -> ResourceRef:
    return ResourceRef(kind=ResourceKind.RUN, id="run-1", tenant_id=tenant_id)


def test_role_permission_allows_read() -> None:
    decision = authorize(_context(), Permission.RUN_READ, _resource())
    assert decision.decision == AccessDecision.ALLOW


def test_cross_tenant_access_is_denied_before_role_check() -> None:
    decision = authorize(_context(roles={"owner"}), Permission.RUN_READ, _resource("tenant-b"))
    assert decision.decision == AccessDecision.DENY
    assert "different tenant" in decision.reason


def test_disabled_principal_is_denied() -> None:
    context = _context(principal_status=PrincipalStatus.DISABLED)
    assert authorize(context, Permission.RUN_READ, _resource()).decision == AccessDecision.DENY


def test_suspended_tenant_is_denied() -> None:
    context = _context(tenant_status=TenantStatus.SUSPENDED)
    assert authorize(context, Permission.RUN_READ, _resource()).decision == AccessDecision.DENY


def test_viewer_cannot_submit_run() -> None:
    decision = authorize(_context(), Permission.RUN_SUBMIT, _resource())
    assert decision.decision == AccessDecision.DENY


def test_object_grant_allows_specific_resource_only() -> None:
    resource = _resource()
    grant = ObjectGrant(
        resource=resource,
        principal_id="user-1",
        permissions=frozenset({Permission.RUN_SUBMIT}),
    )
    context = _context(object_grants={grant})
    assert authorize(context, Permission.RUN_SUBMIT, resource).decision == AccessDecision.ALLOW

    other = resource.model_copy(update={"id": "run-2"})
    assert authorize(context, Permission.RUN_SUBMIT, other).decision == AccessDecision.DENY


def test_grant_matching_ignores_cached_owner_metadata() -> None:
    resource = _resource().model_copy(update={"owner_principal_id": "owner-1"})
    grant = ObjectGrant(
        resource=_resource(),
        principal_id="user-1",
        permissions=frozenset({Permission.RUN_READ}),
    )
    context = _context(roles=set(), object_grants={grant})
    assert authorize(context, Permission.RUN_READ, resource).decision == AccessDecision.ALLOW


def test_access_management_cannot_be_delegated() -> None:
    resource = _resource()
    grant = ObjectGrant(
        resource=resource,
        principal_id="user-1",
        permissions=frozenset({Permission.ACCESS_MANAGE}),
    )
    context = _context(roles=set(), object_grants={grant})
    assert authorize(context, Permission.ACCESS_MANAGE, resource).decision == AccessDecision.DENY


def test_require_permission_raises_on_deny() -> None:
    with pytest.raises(PermissionError):
        require_permission(_context(), Permission.RUN_SUBMIT, _resource())
