import pytest
from fastapi import HTTPException
from testos_api.dependencies import get_access_context
from testos_contracts import PrincipalKind


def test_development_mode_uses_local_owner(monkeypatch) -> None:
    monkeypatch.setenv("TESTOS_AUTH_MODE", "development")
    monkeypatch.setenv("TESTOS_DEV_TENANT_ID", "tenant-dev")
    monkeypatch.setenv("TESTOS_DEV_PRINCIPAL_ID", "developer")

    context = get_access_context()

    assert context.tenant_id == "tenant-dev"
    assert context.principal_id == "developer"
    assert context.principal_kind == PrincipalKind.HUMAN
    assert context.roles == {"owner"}
    assert context.authentication_mode == "development"


def test_trusted_header_mode_requires_identity(monkeypatch) -> None:
    monkeypatch.setenv("TESTOS_AUTH_MODE", "trusted_headers")
    with pytest.raises(HTTPException) as error:
        get_access_context()
    assert error.value.status_code == 401


def test_trusted_header_mode_rejects_unknown_role(monkeypatch) -> None:
    monkeypatch.setenv("TESTOS_AUTH_MODE", "trusted_headers")
    with pytest.raises(HTTPException) as error:
        get_access_context(
            x_testos_tenant_id="tenant-a",
            x_testos_principal_id="user-1",
            x_testos_principal_kind="HUMAN",
            x_testos_roles="owner,root",
        )
    assert error.value.status_code == 401


def test_trusted_header_mode_builds_context(monkeypatch) -> None:
    def load_grants(tenant_id: str, principal_id: str) -> list[object]:
        assert (tenant_id, principal_id) == ("tenant-a", "agent-1")
        return []

    monkeypatch.setattr("testos_api.dependencies.list_object_grants", load_grants)
    monkeypatch.setenv("TESTOS_AUTH_MODE", "trusted_headers")
    context = get_access_context(
        x_testos_tenant_id="tenant-a",
        x_testos_principal_id="agent-1",
        x_testos_principal_kind="AGENT",
        x_testos_roles="agent",
    )
    assert context.tenant_id == "tenant-a"
    assert context.principal_id == "agent-1"
    assert context.principal_kind == PrincipalKind.AGENT
    assert context.roles == {"agent"}
    assert context.authentication_mode == "trusted_headers"
