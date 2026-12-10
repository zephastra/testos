import os
from uuid import uuid4

import pytest
from sqlalchemy import text

from testos_contracts import (
    AccessDecision,
    AuditEvent,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
)
from testos_storage import (
    anchor_audit_head,
    append_audit_event,
    verify_audit_chain,
)
from testos_storage.models import TenantModel
from testos_storage.session import SessionLocal

pytestmark = pytest.mark.skipif(
    not os.getenv("TESTOS_DATABASE_URL"),
    reason="set TESTOS_DATABASE_URL to run PostgreSQL integration tests",
)


def test_audit_chain_verification_and_anchor() -> None:
    tenant_id = f"audit-tenant-{uuid4()}"
    with SessionLocal() as session:
        session.add(TenantModel(id=tenant_id, name="Audit Test", status="ACTIVE"))
        session.commit()
    resource = ResourceRef(kind=ResourceKind.SCENARIO, id="test", tenant_id=tenant_id)
    for _ in range(3):
        append_audit_event(
            AuditEvent(
                event_id=str(uuid4()),
                tenant_id=tenant_id,
                actor_principal_id="tester",
                actor_kind=PrincipalKind.HUMAN,
                action="test.event",
                resource=resource,
                decision=AccessDecision.ALLOW,
            )
        )
    result = verify_audit_chain(tenant_id)
    assert result["valid"] is True
    assert result["checked_count"] == 3
    anchor = anchor_audit_head(tenant_id)
    assert anchor["anchor_hash"] == anchor_audit_head(tenant_id)["anchor_hash"]

    with SessionLocal() as session:
        session.execute(
            text("UPDATE audit_events SET reason = 'tampered' WHERE tenant_id = :tenant_id"),
            {"tenant_id": tenant_id},
        )
        session.commit()
    assert verify_audit_chain(tenant_id)["valid"] is False
