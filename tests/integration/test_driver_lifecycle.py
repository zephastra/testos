import hashlib
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from testos_api.driver_routes import _event
from testos_contracts import (
    AccessContext,
    DriverManifest,
    DriverSettings,
    EngineProbe,
    ExecutionBinding,
    PerformanceScenario,
    PrincipalKind,
    Run,
)
from testos_driver_sdk import DriverRegistry
from testos_storage import create_run_with_scenario, get_run, update_run
from testos_storage.driver_lifecycle import (
    complete_installation_check,
    get_installation,
    impact,
    installation_action,
    installations,
    refresh_node_installations,
    save_installation,
    save_node_access,
)
from testos_storage.drivers import claim_bound_run, get_driver_task
from testos_storage.models import TenantModel
from testos_storage.session import SessionLocal

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL"), reason="requires isolated PostgreSQL"
)


@pytest.fixture
def workspace():
    tenant = "lifecycle-" + uuid4().hex
    with SessionLocal() as s:
        s.add(TenantModel(id=tenant, name=tenant, status="ACTIVE"))
        s.commit()
    context = AccessContext(
        tenant_id=tenant, principal_id="owner", principal_kind=PrincipalKind.HUMAN, roles={"owner"}
    )
    def event():
        return _event(context, "third", "test")
    save_node_access(tenant, "node", "Lab", True, event())
    return tenant, event


def ready(tenant, event):
    item = save_installation(tenant, "third", "node", "1", {}, event())
    with pytest.raises(ValueError):
        installation_action(tenant, item["id"], "enable", event())
    checking = installation_action(tenant, item["id"], "check", event())
    assert get_driver_task(tenant, checking["task_id"])["payload"]["revision"] == 1
    complete_installation_check(
        tenant, item["id"], 1, {"available": True, "version": "engine-1", "fingerprint": "abc"}
    )
    return installation_action(tenant, item["id"], "enable", event())


def binding(item):
    settings = DriverSettings()
    return ExecutionBinding(
        driver_id="third",
        driver_version="1",
        engine_version="engine-1",
        engine_fingerprint="abc",
        node_id="node",
        configuration=settings,
        configuration_hash=hashlib.sha256(settings.model_dump_json().encode()).hexdigest(),
        bound_at=datetime.now(UTC),
        installation_id=item["id"],
        installation_revision=item["revision"],
        engine_configuration=item["configuration"],
    )


def run_for(tenant, event, item):
    scenario = PerformanceScenario(
        id=uuid4().hex,
        target="reference-target",
        environment="local",
        authorization="local-reference-target",
        target_url="http://127.0.0.1:9001/work",
        executor="third",
        stages=[{"duration": "1s", "target": 1}],
        slo=[{"metric": "http_req_failed", "expression": "rate<0.01"}],
    )
    run = Run(
        id=uuid4().hex,
        tenant_id=tenant,
        created_by="owner",
        scenario_id=scenario.id,
        scenario_version="1",
        environment="local",
        executor_version="1",
        config_hash="hash",
        idempotency_key=uuid4().hex,
        execution_binding=binding(item),
    )
    create_run_with_scenario(run, scenario, event(), event())
    return run


def test_lifecycle_gates_tasks_and_retains_history(workspace):
    tenant, event = workspace
    item = ready(tenant, event)
    run = run_for(tenant, event, item)
    assert len(impact(tenant, "third", "node")["pending_runs"]) == 1
    with pytest.raises(ValueError, match="任务"):
        installation_action(tenant, item["id"], "remove", event(), True)
    installation_action(tenant, item["id"], "disable", event())
    with pytest.raises(PermissionError):
        claim_bound_run(tenant, run.id, run.execution_binding)
    installation_action(tenant, item["id"], "enable", event())
    assert claim_bound_run(tenant, run.id, run.execution_binding) == "CLAIMED"
    with pytest.raises(ValueError, match="执行任务"):
        save_installation(tenant, "third", "node", "2", {}, event())
    installation_action(tenant, item["id"], "disable", event())
    assert get_run(run.id, tenant).execution_status.value == "RUNNING"
    run = get_run(run.id, tenant)
    # Assignment uses enum contract rather than bypassing persistence conversion.
    from testos_contracts import ExecutionStatus

    run.execution_status = ExecutionStatus.COMPLETED
    update_run(run)
    with pytest.raises(ValueError, match="关联场景"):
        installation_action(tenant, item["id"], "remove", event())
    installation_action(tenant, item["id"], "remove", event(), True)
    assert not installations(tenant)
    assert get_run(run.id, tenant) is not None
    assert impact(tenant, "third")["historical_runs"] == 1


def test_reconfiguration_invalidates_old_checks_and_bindings(workspace):
    tenant, event = workspace
    item = ready(tenant, event)
    run = run_for(tenant, event, item)
    edited = save_installation(
        tenant, "third", "node", "1", {"executable_path": "missing"}, event()
    )
    complete_installation_check(
        tenant, item["id"], 1, {"available": True, "version": "engine-1", "fingerprint": "abc"}
    )
    assert get_installation(tenant, item["id"])["status"] == "DRAFT"
    with pytest.raises(PermissionError):
        claim_bound_run(tenant, run.id, run.execution_binding)
    assert edited["revision"] == 2


def test_node_disable_and_cross_tenant_access(workspace):
    tenant, event = workspace
    item = ready(tenant, event)
    run = run_for(tenant, event, item)
    assert get_installation("another-space", item["id"]) is None
    with pytest.raises(ValueError):
        installation_action("another-space", item["id"], "remove", event(), True)
    save_node_access(tenant, "node", "Lab", False, event())
    with pytest.raises(PermissionError):
        claim_bound_run(tenant, run.id, run.execution_binding)


def test_probe_drift_requires_new_self_check(workspace):
    tenant, event = workspace
    item = ready(tenant, event)
    manifest = DriverManifest(
        id="third", name="third", version="1", engine="test", kinds=["performance"]
    )

    class Driver:
        def probe(self):
            return EngineProbe(available=True, version="engine-2", fingerprint="changed")

    Driver.manifest = manifest
    registry = DriverRegistry()
    registry.register(manifest, Driver)
    refresh_node_installations("node", registry)
    result = get_installation(tenant, item["id"])
    assert result["status"] == "FAILED" and not result["enabled"]
