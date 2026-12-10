import json

from testos_api import routes
from testos_contracts import AccessContext, PrincipalKind, Run


def test_report_exposes_only_saved_measurements(monkeypatch, tmp_path) -> None:
    run = Run(
        id="report-run",
        scenario_id="scenario",
        scenario_version="v1",
        environment="local",
        executor_version="test",
        config_hash="hash",
        idempotency_key="key",
        tenant_id="tenant-a",
    )
    context = AccessContext(
        tenant_id="tenant-a",
        principal_id="owner",
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
    )
    monkeypatch.setenv("TESTOS_EVIDENCE_DIR", str(tmp_path))
    monkeypatch.setattr(routes, "get_run", lambda run_id, tenant_id: run)
    monkeypatch.setattr(routes, "_authorize", lambda *args: None)
    monkeypatch.setattr(routes, "get_data_lease", lambda *args: None)
    monkeypatch.setattr(routes, "get_run_trace", lambda *args: None)
    assert routes.read_report(run.id, context)["observations"] is None
    folder = tmp_path / run.id
    folder.mkdir()
    observations = {"metrics": {"http_req_duration.p95": 12.34}, "request_count": 100}
    (folder / "report.json").write_text(
        json.dumps({"run_id": run.id, "observations": observations})
    )
    assert routes.read_report(run.id, context)["observations"] == observations
    (folder / "report.json").write_text(
        json.dumps({"run_id": "another-run", "observations": observations})
    )
    assert routes.read_report(run.id, context)["observations"] is None


def test_artifact_preview_verifies_hash_scope_and_run_reference(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace

    import pytest
    from fastapi import HTTPException

    context = AccessContext(
        tenant_id="tenant-a",
        principal_id="owner",
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
    )
    folder = tmp_path / "run-a"
    folder.mkdir()
    path = folder / "failure.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\nactual-test-bytes")
    item = {
        "path": str(path),
        "kind": "screenshot",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    monkeypatch.setenv("TESTOS_EVIDENCE_DIR", str(tmp_path))
    monkeypatch.setattr(routes, "read_report", lambda run_id, ctx: {"artifacts": [item]})
    monkeypatch.setattr(routes, "get_run", lambda *args: SimpleNamespace(evidence_refs=[str(path)]))
    assert routes.read_artifact("run-a", 0, context).body == path.read_bytes()
    path.write_bytes(b"changed")
    with pytest.raises(HTTPException) as error:
        routes.read_artifact("run-a", 0, context)
    assert error.value.status_code == 409
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    item["path"] = str(outside)
    monkeypatch.setattr(
        routes, "get_run", lambda *args: SimpleNamespace(evidence_refs=[str(outside)])
    )
    with pytest.raises(HTTPException) as error:
        routes.read_artifact("run-a", 0, context)
    assert error.value.status_code == 404


def test_live_preview_requires_active_authorized_run(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import pytest
    from fastapi import HTTPException
    from testos_contracts import AccessDecision, ExecutionStatus

    context = AccessContext(
        tenant_id="tenant-a",
        principal_id="owner",
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
    )
    run = SimpleNamespace(id="run-a", created_by="owner", execution_status=ExecutionStatus.RUNNING)
    folder = tmp_path / run.id
    folder.mkdir()
    content = b"\x89PNG\r\n\x1a\nframe"
    (folder / "live-preview.png").write_bytes(content)
    monkeypatch.setenv("TESTOS_EVIDENCE_DIR", str(tmp_path))
    monkeypatch.setattr(routes, "get_run", lambda *args: run)
    monkeypatch.setattr(
        routes, "authorize", lambda *args: SimpleNamespace(decision=AccessDecision.ALLOW)
    )
    assert routes.read_live_preview(run.id, context).body == content
    run.execution_status = ExecutionStatus.COMPLETED
    with pytest.raises(HTTPException) as error:
        routes.read_live_preview(run.id, context)
    assert error.value.status_code == 404
    run.execution_status = ExecutionStatus.RUNNING
    monkeypatch.setattr(
        routes,
        "authorize",
        lambda *args: SimpleNamespace(decision=AccessDecision.DENY, reason="denied"),
    )
    monkeypatch.setattr(routes, "_record_audit", lambda *args: None)
    with pytest.raises(HTTPException) as error:
        routes.read_live_preview(run.id, context)
    assert error.value.status_code == 403
