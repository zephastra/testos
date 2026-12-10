import pytest
from fastapi import HTTPException
from testos_contracts import PrincipalKind

from testos_api.dependencies import get_access_context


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
        get_access_context("tenant-a", "user-1", "HUMAN", "owner,root")
    assert error.value.status_code == 401


def test_trusted_header_mode_builds_context(monkeypatch) -> None:
    monkeypatch.setenv("TESTOS_AUTH_MODE", "trusted_headers")
    context = get_access_context("tenant-a", "agent-1", "AGENT", "agent")
    assert context.tenant_id == "tenant-a"
    assert context.principal_id == "agent-1"
    assert context.principal_kind == PrincipalKind.AGENT
    assert context.roles == {"agent"}
    assert context.authentication_mode == "trusted_headers"
