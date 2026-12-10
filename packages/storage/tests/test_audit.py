from testos_contracts import (
    AccessDecision,
    AuditEvent,
    PrincipalKind,
    ResourceKind,
    ResourceRef,
)
from testos_storage import seal_audit_event


def _event(event_id: str = "event-1") -> AuditEvent:
    return AuditEvent(
        event_id=event_id,
        tenant_id="tenant-a",
        actor_principal_id="user-1",
        actor_kind=PrincipalKind.HUMAN,
        action="run.read",
        resource=ResourceRef(kind=ResourceKind.RUN, id="run-1", tenant_id="tenant-a"),
        decision=AccessDecision.ALLOW,
        reason="role grants permission",
        metadata={"source": "test"},
    )


def test_first_event_has_no_previous_hash() -> None:
    sealed = seal_audit_event(_event())
    assert sealed.previous_hash is None
    assert sealed.event_hash is not None
    assert len(sealed.event_hash) == 64


def test_event_hash_changes_when_metadata_changes() -> None:
    original = seal_audit_event(_event())
    changed = original.model_copy(update={"metadata": {"source": "tampered"}})
    resealed = seal_audit_event(changed, original.previous_hash)
    assert resealed.event_hash != original.event_hash


def test_hash_chain_links_to_previous_event() -> None:
    first = seal_audit_event(_event())
    second = seal_audit_event(_event("event-2"), first.event_hash)
    assert second.previous_hash == first.event_hash
    assert second.event_hash != first.event_hash
