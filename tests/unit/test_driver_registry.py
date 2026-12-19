import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from testos_api import driver_routes
from testos_contracts import (
    DriverManifest,
    DriverResult,
    DriverSettings,
    EngineProbe,
    ExecutionBinding,
    ExecutionResources,
    PerformanceScenario,
    Run,
    RunObservations,
)
from testos_driver_sdk import DriverRegistry
from testos_evidence import FileSystemEvidenceStore
from testos_worker import RunService

MANIFEST = DriverManifest(
    id="third", name="Third-party engine", version="1", engine="third", kinds=["performance"]
)


class ThirdDriver:
    manifest = MANIFEST
    executions = 0

    def probe(self):
        return EngineProbe(available=True, version="engine-1", fingerprint="abc")

    def validate(self, request):
        return ExecutionResources(duration_seconds=1, concurrency=1, rate=1)

    def prepare(self, context):
        context.workdir.mkdir(parents=True, exist_ok=True)

    def execute(self, context, request):
        type(self).executions += 1
        return DriverResult(
            performance=RunObservations(
                run_id=context.run_id,
                metrics={"http_req_failed.rate": 0},
                request_count=10,
                steady_state_seconds=1,
                generator_cpu_max=0.1,
            )
        )

    def cleanup(self, context):
        pass


def test_factories_are_independent_under_concurrent_creation():
    registry = DriverRegistry()
    registry.register(MANIFEST, ThirdDriver)
    with ThreadPoolExecutor(max_workers=4) as pool:
        instances = list(pool.map(lambda _: registry.create("third"), range(25)))
    assert len({id(x) for x in instances}) == 25
    singleton = ThirdDriver()
    registry = DriverRegistry()
    registry.register(MANIFEST, lambda: singleton)
    registry.create("third")
    with pytest.raises(ValueError, match="independent"):
        registry.create("third")


@pytest.mark.parametrize(
    "failure", [None, "driver_version", "engine_version", "engine_fingerprint", "disabled", "limit"]
)
def test_third_driver_uses_generic_worker_and_pinning(monkeypatch, tmp_path, failure):
    scenario = PerformanceScenario(
        id="third-test",
        target="reference-target",
        environment="local",
        authorization="local-reference-target",
        target_url="http://127.0.0.1:9001/work",
        executor="third",
        stages=[{"duration": "1s", "target": 1}],
        measurement={"min_samples": 1},
        slo=[{"metric": "http_req_failed", "expression": "rate<0.01"}],
    )
    settings = DriverSettings()
    binding = ExecutionBinding(
        driver_id="third",
        driver_version="1",
        engine_version="engine-1",
        engine_fingerprint="abc",
        node_id="test-node",
        configuration=settings,
        configuration_hash=hashlib.sha256(settings.model_dump_json().encode()).hexdigest(),
        bound_at=datetime.now(UTC),
    )
    if failure in ("driver_version", "engine_version", "engine_fingerprint"):
        binding = binding.model_copy(update={failure: "changed"})
    current = DriverSettings(enabled=failure != "disabled")
    if failure == "limit":
        current.limits.max_concurrency = 1
    run = Run(
        id="run-third",
        scenario_id=scenario.id,
        scenario_version="v1",
        environment="local",
        executor_version="1",
        config_hash="hash",
        idempotency_key="key",
        execution_binding=binding,
    )
    monkeypatch.setattr("testos_worker.service.get_run", lambda _: run)
    monkeypatch.setattr("testos_worker.service.get_scenario", lambda *_: scenario)
    monkeypatch.setattr("testos_worker.service.update_run", lambda _: None)
    monkeypatch.setattr("testos_worker.service.get_driver_settings", lambda *_: current)
    monkeypatch.setattr("testos_worker.service.claim_bound_run", lambda *_: "CLAIMED")

    class Driver(ThirdDriver):
        def validate(self, request):
            return ExecutionResources(
                duration_seconds=1, concurrency=2 if failure == "limit" else 1, rate=1
            )

    Driver.executions = 0
    registry = DriverRegistry()
    registry.register(MANIFEST, Driver)
    service = RunService(
        driver_registry=registry,
        evidence_store=FileSystemEvidenceStore(tmp_path),
        node_id="test-node",
        address_resolver=lambda *_: ["127.0.0.1"],
    )
    if failure:
        with pytest.raises((RuntimeError, PermissionError)):
            service.execute(run.id)
        assert Driver.executions == 0
        assert run.execution_status.value == "ERROR"
    else:
        service.execute(run.id)
        assert Driver.executions == 1
        assert run.outcome.value == "PASS"
        report = json.loads((tmp_path / run.id / "report.json").read_text(encoding="utf8"))
        view = report["details"]["verification"]
        assert view["gate"] == "PASS" and view["evidence_ref"] == run.id
        assert view["plan"]["drivers"] == ["third"]
        assert view["plan"]["metrics"] == ["http_req_failed"]
        assert view["plan"]["plan_ref"] == run.config_hash


@pytest.mark.parametrize(
    "offline,installed,enabled,expected",
    [
        (False, True, True, "READY"),
        (True, True, True, "NEEDS_CONFIGURATION"),
        (False, False, True, "NEEDS_CONFIGURATION"),
        (False, True, False, "DISABLED"),
    ],
)
def test_catalog_and_admission_use_node_truth(monkeypatch, offline, installed, enabled, expected):
    registry = DriverRegistry()
    registry.register(MANIFEST, ThirdDriver)
    node = {
        "id": "node",
        "platform": "test",
        "heartbeat_at": datetime.now(UTC) - timedelta(seconds=30 if offline else 0),
        "drivers": [
            {
                "manifest": MANIFEST.model_dump(mode="json"),
                "probe": {
                    "available": installed,
                    "version": "engine-1",
                    "fingerprint": "abc",
                    "reason": "test",
                },
            }
        ],
    }
    monkeypatch.setattr(driver_routes, "registry", registry)
    monkeypatch.setattr(driver_routes, "list_nodes", lambda: [node])
    monkeypatch.setattr(
        driver_routes, "get_driver_settings", lambda *_: DriverSettings(enabled=enabled)
    )
    monkeypatch.setattr(driver_routes, "node_access", lambda _: [{"id": "node", "enabled": True}])
    monkeypatch.setattr(
        driver_routes,
        "installations",
        lambda _: [
            {
                "id": "connection",
                "driver_id": "third",
                "node_id": "node",
                "version": "1",
                "revision": 1,
                "enabled": True,
                "status": "READY",
                "probe": node["drivers"][0]["probe"],
                "configuration": {},
            }
        ],
    )
    assert driver_routes.driver_catalog("tenant")[0]["availability"] == expected
    if expected == "READY":
        assert (
            driver_routes.select_execution_binding("tenant", "third", "performance").node_id
            == "node"
        )
    else:
        with pytest.raises(HTTPException):
            driver_routes.select_execution_binding("tenant", "third", "performance")


@pytest.mark.parametrize("role,allowed", [("viewer", False), ("operator", False), ("owner", True)])
def test_driver_management_requires_administrative_role(monkeypatch, role, allowed):
    from testos_contracts import AccessContext, Permission, PrincipalKind

    context = AccessContext(
        tenant_id="tenant", principal_id="user", principal_kind=PrincipalKind.HUMAN, roles={role}
    )
    monkeypatch.setattr(driver_routes, "append_audit_event", lambda _: None)
    if allowed:
        driver_routes._check(context, Permission.DRIVER_MANAGE, "third")
    else:
        with pytest.raises(HTTPException) as exc:
            driver_routes._check(context, Permission.DRIVER_MANAGE, "third")
        assert exc.value.status_code == 403
