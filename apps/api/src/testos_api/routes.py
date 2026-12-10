import json
import os
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from testos_contracts import (
    AccessContext,
    AccessDecision,
    AuditEvent,
    AuthorizationDecision,
    ExecutionBinding,
    ExecutionStatus,
    ObjectGrant,
    Outcome,
    Permission,
    ReleaseDecision,
    ResourceKind,
    ResourceRef,
    Run,
    Scenario,
    ScenarioRecord,
    Validity,
)
from testos_policy import authorize
from testos_storage import (
    append_audit_event,
    create_run_with_scenario,
    create_scenario,
    get_run,
    get_run_by_idempotency_key,
    get_scenario_record,
    list_audit_events,
    list_object_grants,
    list_runs,
    list_scenarios,
    revoke_object_grant,
    save_object_grant,
    scenario_hash,
)
from testos_storage.ai import get_data_lease
from testos_storage.traceability import get_run_trace

from .assets import resolve_trace
from .dependencies import get_access_context
from .driver_routes import select_execution_binding

router = APIRouter()

_DELEGABLE_PERMISSIONS = frozenset(
    {
        Permission.SCENARIO_READ,
        Permission.RUN_SUBMIT,
        Permission.RUN_READ,
        Permission.REPORT_READ,
    }
)


def _record_audit(
    context: AccessContext,
    action: str,
    resource: ResourceRef,
    decision: AuthorizationDecision,
    metadata: dict[str, object] | None = None,
) -> None:
    append_audit_event(
        AuditEvent(
            event_id=str(uuid4()),
            tenant_id=context.tenant_id,
            actor_principal_id=context.principal_id,
            actor_kind=context.principal_kind,
            action=action,
            resource=resource,
            decision=decision.decision,
            reason=decision.reason,
            policy_version=decision.policy_version,
            metadata=metadata or {},
        )
    )


def _authorize(
    context: AccessContext,
    permission: Permission,
    resource: ResourceRef | None,
    action: str,
) -> AuthorizationDecision:
    decision = authorize(context, permission, resource)
    audit_resource = resource or ResourceRef(
        kind=ResourceKind.SCENARIO,
        id="collection",
        tenant_id=context.tenant_id,
    )
    _record_audit(context, action, audit_resource, decision)
    if decision.decision == AccessDecision.DENY:
        raise HTTPException(status_code=403, detail=decision.reason)
    return decision


def _scenario_resource(record: ScenarioRecord) -> ResourceRef:
    return ResourceRef(
        kind=ResourceKind.SCENARIO,
        id=record.id,
        tenant_id=record.tenant_id,
        owner_principal_id=record.owner_principal_id,
    )


def _scenario_audit(
    context: AccessContext,
    resource: ResourceRef,
    action: str,
    reason: str,
    metadata: dict[str, object] | None = None,
) -> AuditEvent:
    return AuditEvent(
        event_id=str(uuid4()),
        tenant_id=context.tenant_id,
        actor_principal_id=context.principal_id,
        actor_kind=context.principal_kind,
        action=action,
        resource=resource,
        decision=AccessDecision.ALLOW,
        reason=reason,
        metadata=metadata or {},
    )


def _authorized_resource(
    context: AccessContext,
    resource: ResourceRef,
) -> ResourceRef:
    """Resolve the canonical owner before object-grant matching."""
    if resource.kind == ResourceKind.SCENARIO:
        record = get_scenario_record(resource.id, context.tenant_id)
        if record is not None:
            return _scenario_resource(record)
    elif resource.kind in {ResourceKind.RUN, ResourceKind.REPORT}:
        run = get_run(resource.id, context.tenant_id)
        if run is not None:
            return resource.model_copy(update={"owner_principal_id": run.created_by})
    raise HTTPException(status_code=404, detail="resource not found")


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/scenarios", response_model=list[ScenarioRecord])
def read_scenarios(context: AccessContext = Depends(get_access_context)) -> list[ScenarioRecord]:
    collection_decision = authorize(context, Permission.SCENARIO_READ, None)
    has_scenario_grant = any(
        Permission.SCENARIO_READ in grant.permissions
        and grant.resource.kind == ResourceKind.SCENARIO
        for grant in context.object_grants
    )
    if collection_decision.decision == AccessDecision.DENY and not has_scenario_grant:
        collection = ResourceRef(
            kind=ResourceKind.SCENARIO,
            id="collection",
            tenant_id=context.tenant_id,
        )
        _record_audit(context, "scenario.list", collection, collection_decision)
        raise HTTPException(status_code=403, detail=collection_decision.reason)
    records = list_scenarios(context.tenant_id)
    visible: list[ScenarioRecord] = []
    for record in records:
        decision = authorize(context, Permission.SCENARIO_READ, _scenario_resource(record))
        if decision.decision == AccessDecision.ALLOW:
            _record_audit(context, "scenario.read", _scenario_resource(record), decision)
            visible.append(record)
    return visible


@router.post("/scenarios", response_model=ScenarioRecord)
def create_scenario_record(
    scenario: Scenario,
    context: AccessContext = Depends(get_access_context),
) -> ScenarioRecord:
    resolve_trace(scenario, context)
    existing = get_scenario_record(scenario.id, context.tenant_id)
    if existing is not None and existing.spec_hash != scenario_hash(scenario):
        raise HTTPException(status_code=409, detail="scenario already exists with different spec")
    _authorize(context, Permission.SCENARIO_CREATE, None, "scenario.create")
    resource = ResourceRef(
        kind=ResourceKind.SCENARIO,
        id=scenario.id,
        tenant_id=context.tenant_id,
        owner_principal_id=context.principal_id,
    )
    event = _scenario_audit(
        context,
        resource,
        "scenario.created",
        "scenario saved",
        {"config_hash": scenario_hash(scenario)},
    )
    try:
        return create_scenario(
            scenario,
            tenant_id=context.tenant_id,
            owner_principal_id=context.principal_id,
            audit_event=event,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/scenarios/{scenario_id}", response_model=ScenarioRecord)
def read_scenario(
    scenario_id: str,
    context: AccessContext = Depends(get_access_context),
) -> ScenarioRecord:
    record = get_scenario_record(scenario_id, context.tenant_id)
    resource = ResourceRef(
        kind=ResourceKind.SCENARIO,
        id=scenario_id,
        tenant_id=context.tenant_id,
        owner_principal_id=record.owner_principal_id if record else None,
    )
    if record is None:
        decision = AuthorizationDecision(
            decision=AccessDecision.DENY,
            permission=Permission.SCENARIO_READ,
            resource=resource,
            reason="scenario not found in tenant",
        )
        _record_audit(context, "scenario.read", resource, decision)
        raise HTTPException(status_code=404, detail="scenario not found")
    _authorize(context, Permission.SCENARIO_READ, _scenario_resource(record), "scenario.read")
    return record


@router.post("/runs", response_model=Run)
def submit_run(
    scenario: Scenario,
    context: AccessContext = Depends(get_access_context),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    data_prepared: bool = Query(default=False),
) -> Run:
    return _submit_run(scenario, context, idempotency_key, data_prepared)


def _submit_run(
    scenario: Scenario,
    context: AccessContext,
    idempotency_key: str | None = None,
    data_prepared: bool = False,
    execution_binding: ExecutionBinding | None = None,
    *,
    audit_metadata: dict[str, object] | None = None,
) -> Run:
    key = idempotency_key or str(uuid4())
    requested_hash = scenario_hash(scenario)
    existing_run = get_run_by_idempotency_key(key, context.tenant_id)
    if existing_run is not None:
        resource = ResourceRef(
            kind=ResourceKind.RUN,
            id=existing_run.id,
            tenant_id=context.tenant_id,
            owner_principal_id=existing_run.created_by,
        )
        _authorize(context, Permission.RUN_READ, resource, "run.submit_replayed")
        if existing_run.config_hash != requested_hash:
            raise HTTPException(
                status_code=409,
                detail="idempotency key was already used for a different scenario",
            )
        return existing_run

    traceability = resolve_trace(scenario, context, data_prepared=data_prepared)
    existing_scenario = get_scenario_record(scenario.id, context.tenant_id)
    if existing_scenario is not None and existing_scenario.spec_hash != requested_hash:
        raise HTTPException(status_code=409, detail="scenario already exists with different spec")
    scenario_resource = (
        _scenario_resource(existing_scenario)
        if existing_scenario is not None
        else ResourceRef(
            kind=ResourceKind.SCENARIO,
            id=scenario.id,
            tenant_id=context.tenant_id,
            owner_principal_id=context.principal_id,
        )
    )
    if existing_scenario is None:
        _authorize(context, Permission.SCENARIO_CREATE, None, "scenario.create")
    _authorize(context, Permission.RUN_SUBMIT, scenario_resource, "run.submit")

    binding = execution_binding or select_execution_binding(
        context.tenant_id, scenario.executor, scenario.kind
    )
    run = Run(
        execution_binding=binding,
        id=str(uuid4()),
        tenant_id=context.tenant_id,
        created_by=context.principal_id,
        scenario_id=scenario.id,
        scenario_version=requested_hash,
        environment=scenario.environment,
        dataset_version=(
            f"{traceability['dataset']['id']}@{traceability['dataset']['version']}"
            if traceability and traceability.get("dataset")
            else getattr(scenario, "dataset", None)
        ),
        executor_version=binding.driver_version if binding else "0.1.0",
        config_hash=requested_hash,
        execution_status=ExecutionStatus.PENDING,
        validity=Validity.INVALID,
        outcome=Outcome.NOT_ASSESSED,
        release_decision=ReleaseDecision.UNDECIDED,
        idempotency_key=key,
    )
    run_resource = ResourceRef(
        kind=ResourceKind.RUN,
        id=run.id,
        tenant_id=context.tenant_id,
        owner_principal_id=context.principal_id,
    )
    run_audit = _scenario_audit(
        context,
        run_resource,
        "run.submitted",
        "run created",
        {"scenario_id": scenario.id, "config_hash": requested_hash, **(audit_metadata or {})},
    )
    scenario_audit = _scenario_audit(
        context,
        scenario_resource,
        "scenario.created" if existing_scenario is None else "scenario.reused",
        "scenario saved with run" if existing_scenario is None else "existing scenario reused",
        {"config_hash": requested_hash, "run_id": run.id},
    )
    try:
        if traceability is not None:
            return create_run_with_scenario(
                run, scenario, run_audit, scenario_audit, traceability=traceability
            )
        return create_run_with_scenario(run, scenario, run_audit, scenario_audit)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        existing = get_run_by_idempotency_key(key, context.tenant_id)
        if existing is not None:
            if existing.config_hash != requested_hash:
                raise HTTPException(
                    status_code=409,
                    detail="idempotency key was already used for a different scenario",
                ) from exc
            replay_resource = ResourceRef(
                kind=ResourceKind.RUN,
                id=existing.id,
                tenant_id=context.tenant_id,
                owner_principal_id=existing.created_by,
            )
            _authorize(
                context,
                Permission.RUN_READ,
                replay_resource,
                "run.submit_replayed",
            )
            return existing
        raise HTTPException(status_code=500, detail=f"failed to create run: {exc}") from exc


@router.get("/runs", response_model=list[Run])
def read_runs(context: AccessContext = Depends(get_access_context)) -> list[Run]:
    collection_decision = authorize(context, Permission.RUN_READ, None)
    has_run_grant = any(
        Permission.RUN_READ in grant.permissions and grant.resource.kind == ResourceKind.RUN
        for grant in context.object_grants
    )
    if collection_decision.decision == AccessDecision.DENY and not has_run_grant:
        _authorize(context, Permission.RUN_READ, None, "run.list")
    visible: list[Run] = []
    for run in list_runs(context.tenant_id):
        resource = ResourceRef(
            kind=ResourceKind.RUN,
            id=run.id,
            tenant_id=run.tenant_id,
            owner_principal_id=run.created_by,
        )
        decision = authorize(context, Permission.RUN_READ, resource)
        if decision.decision == AccessDecision.ALLOW:
            _record_audit(context, "run.read", resource, decision)
            visible.append(run)
    return visible


@router.get("/runs/{run_id}", response_model=Run)
def read_run(run_id: str, context: AccessContext = Depends(get_access_context)) -> Run:
    run = get_run(run_id, context.tenant_id)
    resource = ResourceRef(
        kind=ResourceKind.RUN,
        id=run_id,
        tenant_id=context.tenant_id,
        owner_principal_id=run.created_by if run else None,
    )
    if run is None:
        decision = AuthorizationDecision(
            decision=AccessDecision.DENY,
            permission=Permission.RUN_READ,
            resource=resource,
            reason="run not found in tenant",
        )
        _record_audit(context, "run.read", resource, decision)
        raise HTTPException(status_code=404, detail="run not found")
    _authorize(context, Permission.RUN_READ, resource, "run.read")
    return run


@router.get("/runs/{run_id}/report")
def read_report(
    run_id: str,
    context: AccessContext = Depends(get_access_context),
) -> dict[str, object]:
    run = get_run(run_id, context.tenant_id)
    resource = ResourceRef(
        kind=ResourceKind.REPORT,
        id=run_id,
        tenant_id=context.tenant_id,
        owner_principal_id=run.created_by if run else None,
    )
    if run is None:
        decision = AuthorizationDecision(
            decision=AccessDecision.DENY,
            permission=Permission.REPORT_READ,
            resource=resource,
            reason="run not found in tenant",
        )
        _record_audit(context, "report.read", resource, decision)
        raise HTTPException(status_code=404, detail="run not found")
    _authorize(context, Permission.REPORT_READ, resource, "report.read")
    evidence_root = Path(os.getenv("TESTOS_EVIDENCE_DIR", "artifacts")).resolve()
    report_path = (evidence_root / run.id / "report.json").resolve()
    observations: dict[str, object] | None = None
    details: dict[str, object] = {}
    checks: list[object] = []
    artifacts: list[object] = []
    if report_path.is_relative_to(evidence_root) and report_path.is_file():
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8"))
            if payload.get("run_id") == run.id:
                observations = payload.get("observations")
                details = payload.get("details", {})
                checks = payload.get("checks", [])
                artifacts = payload.get("artifacts", [])
        except (OSError, ValueError):
            raise HTTPException(status_code=503, detail="report evidence is unreadable") from None
    return {
        "observations": observations,
        "checks": checks,
        "details": details,
        "artifacts": artifacts,
        "data_lease": get_data_lease(context.tenant_id, run.id),
        "traceability": get_run_trace(context.tenant_id, run.id),
        "run": run.model_dump(mode="json"),
        "summary": {
            "execution_status": run.execution_status.value,
            "validity": run.validity.value,
            "outcome": run.outcome.value,
            "release_decision": run.release_decision.value,
            "reasons": run.reasons,
            "evidence_refs": run.evidence_refs,
        },
    }


@router.get("/access/grants", response_model=list[ObjectGrant])
def read_object_grants(
    context: AccessContext = Depends(get_access_context),
    principal_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> list[ObjectGrant]:
    _authorize(context, Permission.ACCESS_MANAGE, None, "access.grants.read")
    return list(list_object_grants(context.tenant_id, principal_id))


@router.post("/access/grants", response_model=ObjectGrant)
def create_object_grant(
    grant: ObjectGrant,
    context: AccessContext = Depends(get_access_context),
) -> ObjectGrant:
    if not grant.permissions or not grant.permissions.issubset(_DELEGABLE_PERMISSIONS):
        raise HTTPException(status_code=422, detail="grant contains non-delegable permissions")
    resource = _authorized_resource(context, grant.resource)
    _authorize(context, Permission.ACCESS_MANAGE, resource, "access.grant")
    event = _scenario_audit(
        context,
        resource,
        "access.granted",
        "object permissions granted",
        {
            "principal_id": grant.principal_id,
            "permissions": sorted(permission.value for permission in grant.permissions),
        },
    )
    canonical_grant = grant.model_copy(update={"resource": resource})
    save_object_grant(canonical_grant, event)
    return canonical_grant


@router.post("/access/grants/revoke", response_model=ObjectGrant)
def revoke_grant(
    grant: ObjectGrant,
    context: AccessContext = Depends(get_access_context),
) -> ObjectGrant:
    resource = _authorized_resource(context, grant.resource)
    _authorize(context, Permission.ACCESS_MANAGE, resource, "access.revoke")
    event = _scenario_audit(
        context,
        resource,
        "access.revoked",
        "object permissions revoked",
        {"principal_id": grant.principal_id},
    )
    revoke_object_grant(resource, grant.principal_id, event)
    return grant.model_copy(update={"resource": resource})


@router.get("/audit-events", response_model=list[AuditEvent])
def read_audit_events(
    context: AccessContext = Depends(get_access_context),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditEvent]:
    _authorize(context, Permission.AUDIT_READ, None, "audit.read")
    return list(list_audit_events(context.tenant_id, limit))


@router.get("/runs/{run_id}/artifacts/{artifact_index}")
def read_artifact(
    run_id: str, artifact_index: int, context: AccessContext = Depends(get_access_context)
) -> Response:
    import hashlib

    report = read_report(run_id, context)
    artifacts = report["artifacts"]
    if not isinstance(artifacts, list) or artifact_index < 0 or artifact_index >= len(artifacts):
        raise HTTPException(status_code=404, detail="artifact not found")
    item = artifacts[artifact_index]
    root = Path(os.getenv("TESTOS_EVIDENCE_DIR", "artifacts")).resolve() / run_id
    path = Path(item["path"]).resolve()
    run = get_run(run_id, context.tenant_id)
    if (
        not run
        or path not in {Path(ref).resolve() for ref in run.evidence_refs}
        or not path.is_relative_to(root.resolve())
        or not path.is_file()
    ):
        raise HTTPException(status_code=404, detail="artifact not found")
    if path.stat().st_size > 20_000_000:
        raise HTTPException(status_code=413, detail="artifact too large for preview")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != item["sha256"]:
        raise HTTPException(status_code=409, detail="artifact integrity check failed")
    media = (
        "image/png"
        if item.get("kind") == "screenshot" and path.suffix.lower() == ".png"
        else "application/octet-stream"
    )
    return Response(
        content,
        media_type=media,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.get("/runs/{run_id}/preview")
def read_live_preview(
    run_id: str, context: AccessContext = Depends(get_access_context)
) -> Response:
    from email.utils import formatdate

    run = get_run(run_id, context.tenant_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    resource = ResourceRef(
        kind=ResourceKind.REPORT,
        id=run.id,
        tenant_id=context.tenant_id,
        owner_principal_id=run.created_by,
    )
    decision = authorize(context, Permission.REPORT_READ, resource)
    if decision.decision != AccessDecision.ALLOW:
        _record_audit(context, "preview.read", resource, decision)
        raise HTTPException(status_code=403, detail=decision.reason)
    if run.execution_status != ExecutionStatus.RUNNING:
        raise HTTPException(status_code=404, detail="run is not active")
    evidence_root = Path(os.getenv("TESTOS_EVIDENCE_DIR", "artifacts")).resolve()
    path = (evidence_root / run.id / "live-preview.png").resolve()
    if not path.is_relative_to(evidence_root) or not path.is_file():
        raise HTTPException(status_code=404, detail="preview not captured yet")
    if path.stat().st_size > 10_000_000:
        raise HTTPException(status_code=413, detail="preview too large")
    content = path.read_bytes()
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=409, detail="invalid preview format")
    return Response(
        content,
        media_type="image/png",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Last-Modified": formatdate(path.stat().st_mtime, usegmt=True),
        },
    )
