import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from testos_contracts import (
    AuditEvent,
    ObjectGrant,
    Permission,
    ResourceKind,
    ResourceRef,
    Run,
    Scenario,
    ScenarioRecord,
    parse_scenario,
)

from .models import (
    AuditAnchorModel,
    AuditEventModel,
    ObjectGrantModel,
    RunModel,
    RunTraceModel,
    ScenarioModel,
)
from .session import SessionLocal
from .tenancy import tenant_scope


def scenario_hash(scenario: Scenario) -> str:
    excluded = {"created_at"}
    if not getattr(scenario, "test_cases", None):
        excluded.add("test_cases")
    if getattr(scenario, "data_policy", None) is None:
        excluded.add("data_policy")
    if not scenario.driver_options:
        excluded.add("driver_options")
    payload = scenario.model_dump_json(exclude=excluded)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _save_scenario(
    session: Session,
    scenario: Scenario,
    tenant_id: str,
    owner_principal_id: str,
) -> str:
    spec_hash = scenario_hash(scenario)
    existing = session.get(ScenarioModel, scenario.id)
    if existing is not None:
        if existing.tenant_id != tenant_id:
            raise ValueError(f"scenario id already exists in another tenant: {scenario.id}")
        if existing.spec_hash != spec_hash:
            raise ValueError(f"scenario already exists with different spec: {scenario.id}")
        return existing.spec_hash
    session.add(
        ScenarioModel(
            id=scenario.id,
            tenant_id=tenant_id,
            owner_principal_id=owner_principal_id,
            spec=scenario.model_dump(mode="json"),
            spec_hash=spec_hash,
        )
    )
    session.flush()
    return spec_hash


def save_scenario(
    scenario: Scenario,
    tenant_id: str = "default",
    owner_principal_id: str = "system",
) -> str:
    with tenant_scope(tenant_id), SessionLocal() as session:
        spec_hash = _save_scenario(session, scenario, tenant_id, owner_principal_id)
        session.commit()
        return spec_hash


def _scenario_record(model: ScenarioModel) -> ScenarioRecord:
    return ScenarioRecord(
        id=model.id,
        tenant_id=model.tenant_id,
        owner_principal_id=model.owner_principal_id,
        spec_hash=model.spec_hash,
        created_at=model.created_at,
        spec=model.spec,
    )


def get_scenario_record(
    scenario_id: str,
    tenant_id: str = "default",
) -> ScenarioRecord | None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(ScenarioModel).where(
                ScenarioModel.id == scenario_id,
                ScenarioModel.tenant_id == tenant_id,
            )
        )
        return _scenario_record(model) if model else None


def list_scenarios(tenant_id: str = "default") -> Sequence[ScenarioRecord]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = session.scalars(
            select(ScenarioModel)
            .where(ScenarioModel.tenant_id == tenant_id)
            .order_by(ScenarioModel.created_at, ScenarioModel.id)
        ).all()
        return [_scenario_record(model) for model in models]


def get_scenario(scenario_id: str, tenant_id: str = "default") -> Scenario | None:
    with tenant_scope(tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(ScenarioModel).where(
                ScenarioModel.id == scenario_id,
                ScenarioModel.tenant_id == tenant_id,
            )
        )
        return parse_scenario(model.spec) if model else None


def _to_run(model: RunModel) -> Run:
    return Run.model_validate(
        {
            "id": model.id,
            "tenant_id": model.tenant_id,
            "created_by": model.created_by,
            "scenario_id": model.scenario_id,
            "scenario_version": model.scenario_version,
            "environment": model.environment,
            "dataset_version": model.dataset_version,
            "executor_version": model.executor_version,
            "config_hash": model.config_hash,
            "seed": model.seed,
            "execution_status": model.execution_status,
            "validity": model.validity,
            "outcome": model.outcome,
            "release_decision": model.release_decision,
            "idempotency_key": model.idempotency_key,
            "started_at": model.started_at,
            "finished_at": model.finished_at,
            "reasons": model.reasons,
            "evidence_refs": model.evidence_refs,
            "execution_binding": model.execution_binding,
        }
    )


def _run_model(run: Run) -> RunModel:
    return RunModel(
        id=run.id,
        tenant_id=run.tenant_id,
        created_by=run.created_by,
        scenario_id=run.scenario_id,
        scenario_version=run.scenario_version,
        environment=run.environment,
        dataset_version=run.dataset_version,
        executor_version=run.executor_version,
        config_hash=run.config_hash,
        seed=run.seed,
        execution_status=run.execution_status.value,
        validity=run.validity.value,
        outcome=run.outcome.value,
        release_decision=run.release_decision.value,
        idempotency_key=run.idempotency_key,
        started_at=run.started_at,
        finished_at=run.finished_at,
        reasons=run.reasons,
        evidence_refs=run.evidence_refs,
        execution_binding=run.execution_binding.model_dump(mode="json")
        if run.execution_binding
        else None,
    )


def create_run(run: Run, audit_event: AuditEvent | None = None) -> Run:
    with tenant_scope(run.tenant_id), SessionLocal() as session:
        session.add(_run_model(run))
        if audit_event is not None:
            audit_model, _ = _audit_model(session, audit_event)
            session.add(audit_model)
        session.commit()
        return run


def create_scenario(
    scenario: Scenario,
    tenant_id: str,
    owner_principal_id: str,
    audit_event: AuditEvent,
) -> ScenarioRecord:
    with tenant_scope(tenant_id), SessionLocal() as session:
        _save_scenario(session, scenario, tenant_id, owner_principal_id)
        model = session.get(ScenarioModel, scenario.id)
        assert model is not None
        record = _scenario_record(model)
        audit_model, _ = _audit_model(session, audit_event)
        session.add(audit_model)
        session.commit()
        return record


def create_run_with_scenario(
    run: Run,
    scenario: Scenario,
    audit_event: AuditEvent,
    scenario_audit_event: AuditEvent,
    traceability: dict[str, object] | None = None,
) -> Run:
    with tenant_scope(run.tenant_id), SessionLocal() as session:
        _save_scenario(session, scenario, run.tenant_id, run.created_by)
        session.add(_run_model(run))
        if traceability is not None:
            session.flush()
            session.add(
                RunTraceModel(
                    tenant_id=run.tenant_id,
                    run_id=run.id,
                    snapshot=traceability,
                    results=[],
                    created_at=datetime.now(UTC),
                )
            )
        for event in (scenario_audit_event, audit_event):
            audit_model, _ = _audit_model(session, event)
            session.add(audit_model)
        session.commit()
        return run


def get_run(run_id: str, tenant_id: str | None = None) -> Run | None:
    tenant_ids = [tenant_id] if tenant_id is not None else _tenant_ids()
    for candidate in tenant_ids:
        with tenant_scope(candidate), SessionLocal() as session:
            model = session.scalar(
                select(RunModel).where(RunModel.id == run_id, RunModel.tenant_id == candidate)
            )
            if model:
                return _to_run(model)
    return None


def get_run_by_idempotency_key(
    idempotency_key: str,
    tenant_id: str | None = None,
) -> Run | None:
    candidate_tenants = [tenant_id] if tenant_id is not None else _tenant_ids()
    for candidate in candidate_tenants:
        with tenant_scope(candidate), SessionLocal() as session:
            model = session.scalar(
                select(RunModel).where(
                    RunModel.idempotency_key == idempotency_key,
                    RunModel.tenant_id == candidate,
                )
            )
            if model:
                return _to_run(model)
    return None


def list_runs(tenant_id: str, limit: int = 200) -> Sequence[Run]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = session.scalars(
            select(RunModel)
            .where(RunModel.tenant_id == tenant_id)
            .order_by(RunModel.started_at.desc().nulls_last(), RunModel.id.desc())
            .limit(limit)
        ).all()
        return [_to_run(model) for model in models]


def _tenant_ids() -> list[str]:
    from .models import TenantModel

    with tenant_scope("__auth_lookup__"), SessionLocal() as session:
        return list(session.scalars(select(TenantModel.id).order_by(TenantModel.id)).all())


def list_pending_runs(limit: int = 20) -> list[Run]:
    pending: list[Run] = []
    for tenant_id in _tenant_ids():
        with tenant_scope(tenant_id), SessionLocal() as session:
            models = session.scalars(
                select(RunModel)
                .where(RunModel.tenant_id == tenant_id, RunModel.execution_status == "PENDING")
                .order_by(RunModel.started_at)
                .limit(limit)
            ).all()
            pending.extend(_to_run(model) for model in models)
    return pending


def update_run(run: Run) -> Run:
    with tenant_scope(run.tenant_id), SessionLocal() as session:
        model = session.scalar(
            select(RunModel).where(RunModel.id == run.id, RunModel.tenant_id == run.tenant_id)
        )
        if model is None:
            raise KeyError(f"run not found: {run.id}")
        model.execution_status = run.execution_status.value
        model.validity = run.validity.value
        model.outcome = run.outcome.value
        model.release_decision = run.release_decision.value
        model.started_at = run.started_at
        model.finished_at = run.finished_at
        model.reasons = run.reasons
        model.evidence_refs = run.evidence_refs
        session.commit()
        return run


def list_runs_for_scenario(
    scenario_id: str,
    tenant_id: str | None = None,
) -> Sequence[Run]:
    runs: list[Run] = []
    for candidate in [tenant_id] if tenant_id is not None else _tenant_ids():
        with tenant_scope(candidate), SessionLocal() as session:
            models = session.scalars(
                select(RunModel).where(
                    RunModel.scenario_id == scenario_id, RunModel.tenant_id == candidate
                )
            ).all()
            runs.extend(_to_run(model) for model in models)
    return runs


def _to_object_grant(model: ObjectGrantModel) -> ObjectGrant:
    return ObjectGrant(
        resource=ResourceRef(
            kind=ResourceKind(model.resource_kind),
            id=model.resource_id,
            tenant_id=model.tenant_id,
        ),
        principal_id=model.principal_id,
        permissions=frozenset(Permission(value) for value in model.permissions),
    )


def list_object_grants(
    tenant_id: str,
    principal_id: str | None = None,
) -> Sequence[ObjectGrant]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        statement = select(ObjectGrantModel).where(ObjectGrantModel.tenant_id == tenant_id)
        if principal_id is not None:
            statement = statement.where(ObjectGrantModel.principal_id == principal_id)
        models = session.scalars(
            statement.order_by(
                ObjectGrantModel.resource_kind,
                ObjectGrantModel.resource_id,
                ObjectGrantModel.principal_id,
            )
        ).all()
        return [_to_object_grant(model) for model in models]


def _validate_grant_audit_resource(resource: ResourceRef, event: AuditEvent) -> None:
    if resource.tenant_id != event.tenant_id or resource.kind != event.resource.kind:
        raise ValueError("audit event does not match grant resource")
    if resource.id != event.resource.id:
        raise ValueError("audit event does not match grant resource id")


def save_object_grant(grant: ObjectGrant, audit_event: AuditEvent) -> ObjectGrant:
    _validate_grant_audit_resource(grant.resource, audit_event)
    if not grant.permissions:
        raise ValueError("object grant must contain at least one permission")
    with tenant_scope(grant.resource.tenant_id), SessionLocal() as session:
        model = session.get(
            ObjectGrantModel,
            (
                grant.resource.tenant_id,
                grant.resource.kind.value,
                grant.resource.id,
                grant.principal_id,
            ),
        )
        permissions = sorted(permission.value for permission in grant.permissions)
        if model is None:
            session.add(
                ObjectGrantModel(
                    tenant_id=grant.resource.tenant_id,
                    resource_kind=grant.resource.kind.value,
                    resource_id=grant.resource.id,
                    principal_id=grant.principal_id,
                    permissions=permissions,
                )
            )
        else:
            model.permissions = permissions
        audit_model, _ = _audit_model(session, audit_event)
        session.add(audit_model)
        session.commit()
        return grant


def revoke_object_grant(
    resource: ResourceRef,
    principal_id: str,
    audit_event: AuditEvent,
) -> None:
    _validate_grant_audit_resource(resource, audit_event)
    with tenant_scope(resource.tenant_id), SessionLocal() as session:
        model = session.get(
            ObjectGrantModel,
            (resource.tenant_id, resource.kind.value, resource.id, principal_id),
        )
        if model is not None:
            session.delete(model)
        audit_model, _ = _audit_model(session, audit_event)
        session.add(audit_model)
        session.commit()


def _audit_hash(event: AuditEvent) -> str:
    # PostgreSQL can return the same instant with the session's timezone offset.
    timestamp = event.occurred_at
    if timestamp.tzinfo is not None:
        event = event.model_copy(update={"occurred_at": timestamp.astimezone(UTC)})
    payload = event.model_dump(mode="json", exclude={"event_hash"})
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def seal_audit_event(event: AuditEvent, previous_hash: str | None = None) -> AuditEvent:
    sealed = event.model_copy(update={"previous_hash": previous_hash})
    return sealed.model_copy(update={"event_hash": _audit_hash(sealed)})


def _audit_model(session: Session, event: AuditEvent) -> tuple[AuditEventModel, AuditEvent]:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:tenant_id))"),
        {"tenant_id": event.tenant_id},
    )
    previous_hash = session.scalar(
        select(AuditEventModel.event_hash)
        .where(AuditEventModel.tenant_id == event.tenant_id)
        .order_by(AuditEventModel.sequence.desc())
        .limit(1)
    )
    sealed = seal_audit_event(event, previous_hash)
    assert sealed.event_hash is not None
    model = AuditEventModel(
        event_id=sealed.event_id,
        tenant_id=sealed.tenant_id,
        occurred_at=sealed.occurred_at,
        actor_principal_id=sealed.actor_principal_id,
        actor_kind=sealed.actor_kind.value,
        action=sealed.action,
        resource_kind=sealed.resource.kind.value,
        resource_id=sealed.resource.id,
        resource_owner_principal_id=sealed.resource.owner_principal_id,
        decision=sealed.decision.value,
        reason=sealed.reason,
        policy_version=sealed.policy_version,
        event_metadata=sealed.metadata,
        previous_hash=sealed.previous_hash,
        event_hash=sealed.event_hash,
    )
    return model, sealed


def append_audit_event(event: AuditEvent) -> AuditEvent:
    with tenant_scope(event.tenant_id), SessionLocal() as session:
        model, sealed = _audit_model(session, event)
        session.add(model)
        session.commit()
        return sealed


def verify_audit_chain(tenant_id: str) -> dict[str, object]:
    """Recompute every event hash and link; independent anchoring is a separate check."""
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = list(
            session.scalars(
                select(AuditEventModel)
                .where(AuditEventModel.tenant_id == tenant_id)
                .order_by(AuditEventModel.sequence.asc())
            ).all()
        )
        previous_hash: str | None = None
        for expected_sequence, model in enumerate(models, start=1):
            event = AuditEvent.model_validate(
                {
                    "event_id": model.event_id,
                    "occurred_at": model.occurred_at,
                    "tenant_id": model.tenant_id,
                    "actor_principal_id": model.actor_principal_id,
                    "actor_kind": model.actor_kind,
                    "action": model.action,
                    "resource": {
                        "kind": model.resource_kind,
                        "id": model.resource_id,
                        "tenant_id": model.tenant_id,
                        "owner_principal_id": model.resource_owner_principal_id,
                    },
                    "decision": model.decision,
                    "reason": model.reason,
                    "policy_version": model.policy_version,
                    "metadata": model.event_metadata,
                    "previous_hash": model.previous_hash,
                    "event_hash": model.event_hash,
                }
            )
            if model.previous_hash != previous_hash or _audit_hash(event) != model.event_hash:
                return {
                    "valid": False,
                    "checked_count": expected_sequence - 1,
                    "broken_event_id": model.event_id,
                    "reason": "hash or previous link mismatch",
                }
            previous_hash = model.event_hash
        return {
            "valid": True,
            "checked_count": len(models),
            "head_sequence": models[-1].sequence if models else None,
            "head_hash": previous_hash,
            "external_anchor_verified": False,
        }


def anchor_audit_head(tenant_id: str, external_reference: str | None = None) -> dict[str, object]:
    """Persist a checkpoint that can be copied to external immutable storage."""
    with tenant_scope(tenant_id), SessionLocal() as session:
        result = verify_audit_chain(tenant_id)
        if not result["valid"] or result["head_hash"] is None:
            raise ValueError("cannot anchor an invalid or empty audit chain")
        head_sequence = int(str(result["head_sequence"]))
        head_hash = str(result["head_hash"])
        payload = f"{tenant_id}:{head_sequence}:{head_hash}".encode()
        anchor_hash = hashlib.sha256(payload).hexdigest()
        existing = session.scalar(
            select(AuditAnchorModel).where(
                AuditAnchorModel.tenant_id == tenant_id,
                AuditAnchorModel.sequence == head_sequence,
            )
        )
        if existing is None:
            session.add(
                AuditAnchorModel(
                    id=str(uuid4()),
                    tenant_id=tenant_id,
                    sequence=head_sequence,
                    event_hash=head_hash,
                    anchor_hash=anchor_hash,
                    external_reference=external_reference,
                )
            )
            session.commit()
        return {
            "sequence": head_sequence,
            "event_hash": head_hash,
            "anchor_hash": anchor_hash,
            "external_reference": external_reference,
        }


def list_audit_events(tenant_id: str, limit: int = 100) -> Sequence[AuditEvent]:
    with tenant_scope(tenant_id), SessionLocal() as session:
        models = session.scalars(
            select(AuditEventModel)
            .where(AuditEventModel.tenant_id == tenant_id)
            .order_by(AuditEventModel.sequence.desc())
            .limit(limit)
        ).all()
        return [
            AuditEvent.model_validate(
                {
                    "event_id": model.event_id,
                    "occurred_at": model.occurred_at,
                    "tenant_id": model.tenant_id,
                    "actor_principal_id": model.actor_principal_id,
                    "actor_kind": model.actor_kind,
                    "action": model.action,
                    "resource": {
                        "kind": model.resource_kind,
                        "id": model.resource_id,
                        "tenant_id": model.tenant_id,
                        "owner_principal_id": model.resource_owner_principal_id,
                    },
                    "decision": model.decision,
                    "reason": model.reason,
                    "policy_version": model.policy_version,
                    "metadata": model.event_metadata,
                    "previous_hash": model.previous_hash,
                    "event_hash": model.event_hash,
                }
            )
            for model in models
        ]
