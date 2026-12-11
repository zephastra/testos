import os
from uuid import uuid4

import pytest
from testos_contracts import (
    AccessDecision,
    AuditEvent,
    ObjectGrant,
    PerformanceScenario,
    Permission,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
    Run,
)
from testos_storage import (
    create_run_with_scenario,
    create_scenario,
    list_audit_events,
    list_object_grants,
    list_scenarios,
    revoke_object_grant,
    save_object_grant,
    seal_audit_event,
)

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL"),
    reason="set TESTOS_DATABASE_URL to run PostgreSQL storage integration tests",
)


def _scenario() -> PerformanceScenario:
    return PerformanceScenario.model_validate(
        {
            "id": f"scenario-{uuid4()}",
            "target": "reference-target",
            "environment": "ci",
            "authorization": "ci-only",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "1s", "target": 1}],
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
        }
    )


def _event(tenant_id: str, resource: ResourceRef, event_id: str) -> AuditEvent:
    return AuditEvent(
        event_id=event_id,
        tenant_id=tenant_id,
        actor_principal_id="admin-1",
        actor_kind=PrincipalKind.HUMAN,
        action="test.event",
        resource=resource,
        decision=AccessDecision.ALLOW,
    )


def test_object_grants_are_tenant_scoped_and_revocable() -> None:
    tenant_id = f"tenant-{uuid4()}"
    scenario = _scenario()
    resource = ResourceRef(
        kind=ResourceKind.SCENARIO,
        id=scenario.id,
        tenant_id=tenant_id,
        owner_principal_id="admin-1",
    )
    create_scenario(
        scenario,
        tenant_id,
        "admin-1",
        _event(tenant_id, resource, str(uuid4())),
    )
    grant = ObjectGrant(
        resource=resource,
        principal_id="operator-1",
        permissions={Permission.SCENARIO_READ, Permission.RUN_SUBMIT},
    )
    save_object_grant(grant, _event(tenant_id, resource, str(uuid4())))

    returned = list_object_grants(tenant_id, "operator-1")
    assert returned == [
        grant.model_copy(
            update={"resource": resource.model_copy(update={"owner_principal_id": None})}
        )
    ]
    assert list_object_grants(f"other-{tenant_id}", "operator-1") == []
    assert [record.id for record in list_scenarios(tenant_id)] == [scenario.id]
    assert list_scenarios(f"other-{tenant_id}") == []

    revoke_object_grant(resource, "operator-1", _event(tenant_id, resource, str(uuid4())))
    assert list_object_grants(tenant_id, "operator-1") == []


def test_run_and_scenario_audits_commit_in_one_chain() -> None:
    tenant_id = f"tenant-{uuid4()}"
    scenario = _scenario()
    scenario_resource = ResourceRef(
        kind=ResourceKind.SCENARIO,
        id=scenario.id,
        tenant_id=tenant_id,
        owner_principal_id="admin-1",
    )
    run = Run(
        id=f"run-{uuid4()}",
        tenant_id=tenant_id,
        created_by="admin-1",
        scenario_id=scenario.id,
        scenario_version="a" * 64,
        environment="ci",
        executor_version="0.1.0",
        config_hash="a" * 64,
        idempotency_key=str(uuid4()),
    )
    run_resource = ResourceRef(
        kind=ResourceKind.RUN,
        id=run.id,
        tenant_id=tenant_id,
        owner_principal_id="admin-1",
    )
    create_run_with_scenario(
        run,
        scenario,
        _event(tenant_id, run_resource, str(uuid4())),
        _event(tenant_id, scenario_resource, str(uuid4())),
    )

    events = list(list_audit_events(tenant_id))
    assert len(events) == 2
    assert events[0].previous_hash == events[1].event_hash
    assert events[1].previous_hash is None
    for event in events:
        assert seal_audit_event(event, event.previous_hash).event_hash == event.event_hash
