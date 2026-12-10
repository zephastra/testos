from fastapi.testclient import TestClient

from testos_api.dependencies import get_access_context
from testos_api.main import app
from testos_contracts import AccessContext, PerformanceScenario, PrincipalKind, Run


def _context() -> AccessContext:
    return AccessContext(
        tenant_id="default",
        principal_id="local-admin",
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
        authentication_mode="development",
    )


def _client() -> TestClient:
    app.dependency_overrides[get_access_context] = _context
    return TestClient(app)


def test_health() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def _scenario_payload() -> dict[str, object]:
    return {
        "id": "scenario-1",
        "target": "reference-target",
        "environment": "test",
        "authorization": "test-auth",
        "target_url": "http://127.0.0.1:9001/work",
        "stages": [{"duration": "1s", "target": 1}],
        "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
    }


def _existing_run(config_hash: str) -> Run:
    return Run(
        id="run-1",
        tenant_id="default",
        created_by="local-admin",
        scenario_id="scenario-1",
        scenario_version=config_hash,
        environment="test",
        executor_version="0.1.0",
        config_hash=config_hash,
        idempotency_key="key-1",
    )


def test_idempotency_key_rejects_different_scenario(monkeypatch) -> None:
    monkeypatch.setattr("testos_api.routes.select_execution_binding", lambda *args: None)
    monkeypatch.setattr(
        "testos_api.routes.get_run_by_idempotency_key",
        lambda key, tenant_id=None: _existing_run("different-hash"),
    )
    monkeypatch.setattr("testos_api.routes._record_audit", lambda *args, **kwargs: None)
    response = _client().post(
        "/runs",
        json=_scenario_payload(),
        headers={"Idempotency-Key": "key-1"},
    )

    assert response.status_code == 409
    app.dependency_overrides.clear()


def test_idempotency_key_returns_same_run(monkeypatch) -> None:
    monkeypatch.setattr("testos_api.routes.select_execution_binding", lambda *args: None)
    from testos_storage import scenario_hash

    payload = _scenario_payload()
    expected_hash = scenario_hash(PerformanceScenario.model_validate(payload))
    monkeypatch.setattr(
        "testos_api.routes.get_run_by_idempotency_key",
        lambda key, tenant_id=None: _existing_run(expected_hash),
    )
    monkeypatch.setattr("testos_api.routes._record_audit", lambda *args, **kwargs: None)
    response = _client().post(
        "/runs",
        json=payload,
        headers={"Idempotency-Key": "key-1"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == "run-1"
    app.dependency_overrides.clear()
