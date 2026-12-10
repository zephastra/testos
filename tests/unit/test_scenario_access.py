from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from testos_contracts import (
    AccessContext,
    ObjectGrant,
    Permission,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    ScenarioRecord,
)

from testos_api import routes


def _record(scenario_id: str) -> ScenarioRecord:
    return ScenarioRecord(
        id=scenario_id,
        tenant_id="tenant-a",
        owner_principal_id="owner-1",
        spec_hash="a" * 64,
        created_at=datetime.now(timezone.utc),
    )


def _context(granted_id: str | None) -> AccessContext:
    grants = (
        {
            ObjectGrant(
                resource=ResourceRef(
                    kind=ResourceKind.SCENARIO,
                    id=granted_id,
                    tenant_id="tenant-a",
                ),
                principal_id="user-1",
                permissions={Permission.SCENARIO_READ},
            )
        }
        if granted_id
        else set()
    )
    return AccessContext(
        tenant_id="tenant-a",
        principal_id="user-1",
        principal_kind=PrincipalKind.HUMAN,
        roles=set(),
        object_grants=grants,
    )


def test_scenario_list_allows_grant_only_principal_and_filters(monkeypatch) -> None:
    monkeypatch.setattr(
        routes,
        "list_scenarios",
        lambda tenant_id: [_record("scenario-1"), _record("scenario-2")],
    )
    monkeypatch.setattr(routes, "_record_audit", lambda *args, **kwargs: None)

    result = routes.read_scenarios(_context("scenario-2"))

    assert [record.id for record in result] == ["scenario-2"]


def test_scenario_list_without_role_or_grant_is_denied(monkeypatch) -> None:
    monkeypatch.setattr(routes, "_record_audit", lambda *args, **kwargs: None)

    with pytest.raises(HTTPException) as error:
        routes.read_scenarios(_context(None))

    assert error.value.status_code == 403
