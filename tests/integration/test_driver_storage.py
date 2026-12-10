import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from testos_contracts import (
    AccessDecision,
    AuditEvent,
    DriverSettings,
    ExecutionBinding,
    PerformanceScenario,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    Run,
)
from testos_storage import create_run_with_scenario
from testos_storage.drivers import (
    claim_bound_run,
    create_driver_task,
    get_driver_settings,
    get_driver_task,
    save_driver_settings,
)
from testos_storage.models import TenantModel
from testos_storage.session import SessionLocal

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL"), reason="requires isolated PostgreSQL"
)


def event(tenant):
    return AuditEvent(
        event_id=str(uuid4()),
        tenant_id=tenant,
        actor_principal_id="owner",
        actor_kind=PrincipalKind.HUMAN,
        action="test",
        resource=ResourceRef(kind=ResourceKind.DRIVER, id="third", tenant_id=tenant),
        decision=AccessDecision.ALLOW,
    )


def test_tenant_configuration_tasks_and_atomic_parallel_admission():
    tenant = "drivers-" + uuid4().hex
    other = tenant + "-other"
    with SessionLocal() as session:
        session.add_all([TenantModel(id=t, name=t, status="ACTIVE") for t in (tenant, other)])
        session.commit()
    settings = DriverSettings()
    save_driver_settings(tenant, "third", settings, event(tenant))
    binding = ExecutionBinding(
        driver_id="third",
        driver_version="1",
        engine_version="1",
        engine_fingerprint="abc",
        node_id="node",
        configuration=settings,
        configuration_hash=hashlib.sha256(settings.model_dump_json().encode()).hexdigest(),
        bound_at=datetime.now(UTC),
    )
    scenario = PerformanceScenario(
        id="scenario-" + uuid4().hex,
        target="reference-target",
        environment="local",
        authorization="local-reference-target",
        target_url="http://127.0.0.1:9001/work",
        executor="third",
        stages=[{"duration": "1s", "target": 1}],
        slo=[{"metric": "http_req_failed", "expression": "rate<0.01"}],
    )
    ids = [str(uuid4()), str(uuid4())]
    for run_id in ids:
        run = Run(
            id=run_id,
            tenant_id=tenant,
            created_by="owner",
            scenario_id=scenario.id,
            scenario_version="1",
            environment="local",
            executor_version="1",
            config_hash="hash",
            idempotency_key=run_id,
            execution_binding=binding,
        )
        create_run_with_scenario(run, scenario, event(tenant), event(tenant))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda rid: claim_bound_run(tenant, rid, binding), ids))
    assert sorted(results) == ["BUSY", "CLAIMED"]
    save_driver_settings(tenant, "third", DriverSettings(enabled=False), event(tenant))
    assert get_driver_settings(other, "third").enabled
    assert not get_driver_settings(tenant, "third").enabled
    from testos_storage import get_run

    assert get_run(ids[results.index("CLAIMED")], tenant).execution_status.value == "RUNNING"
    with pytest.raises(PermissionError):
        claim_bound_run(tenant, ids[results.index("BUSY")], binding)
    task = create_driver_task(tenant, "node", "third", event(tenant))
    assert get_driver_task(other, task["id"]) is None
    assert get_driver_task(tenant, task["id"])["status"] == "PENDING"
