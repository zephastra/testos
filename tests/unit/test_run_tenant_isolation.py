import pytest
from fastapi import HTTPException
from testos_contracts import AccessContext, PrincipalKind, Run

from testos_api import routes


def _context() -> AccessContext:
    return AccessContext(
        tenant_id="tenant-a",
        principal_id="user-1",
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
    )


def _run() -> Run:
    return Run(
        id="run-1",
        tenant_id="tenant-a",
        created_by="user-1",
        scenario_id="scenario-1",
        scenario_version="v1",
        environment="test",
        executor_version="0.1.0",
        config_hash="hash",
        idempotency_key="key-1",
    )


def test_read_run_filters_by_tenant(monkeypatch) -> None:
    captured: dict[str, str | None] = {}

    def fake_get_run(run_id: str, tenant_id: str | None = None) -> Run | None:
        captured["run_id"] = run_id
        captured["tenant_id"] = tenant_id
        return _run()

    monkeypatch.setattr(routes, "get_run", fake_get_run)
    monkeypatch.setattr(routes, "_record_audit", lambda *args, **kwargs: None)

    result = routes.read_run("run-1", _context())

    assert result.id == "run-1"
    assert captured == {"run_id": "run-1", "tenant_id": "tenant-a"}


def test_missing_run_in_tenant_returns_404_and_audits_deny(monkeypatch) -> None:
    decisions: list[object] = []

    monkeypatch.setattr(routes, "get_run", lambda run_id, tenant_id=None: None)
    monkeypatch.setattr(
        routes,
        "_record_audit",
        lambda context, action, resource, decision, metadata=None: decisions.append(
            decision.decision
        ),
    )

    with pytest.raises(HTTPException) as error:
        routes.read_run("run-from-other-tenant", _context())

    assert error.value.status_code == 404
    assert decisions == ["DENY"]
