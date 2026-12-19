import json
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from testos_contracts import (
    AccessContext,
    AccessDecision,
    AuditEvent,
    BrowserScenario,
    DatasetInput,
    PerformanceScenario,
    Permission,
    PrincipalKind,
    RequirementInput,
    ResourceKind,
    ResourceRef,
    TestAsset,
    TestCaseInput,
)
from testos_contracts.traceability import BrowserCaseCheck
from testos_kernel.traceability import project_coverage
from testos_policy import authorize
from testos_storage import append_audit_event, get_run
from testos_storage.traceability import (
    AssetConflict,
    get_asset,
    list_assets,
    list_run_traces,
    save_asset,
)

from .dependencies import get_access_context

router = APIRouter()
KINDS = {
    "requirement": ResourceKind.REQUIREMENT,
    "test_case": ResourceKind.TEST_CASE,
    "dataset": ResourceKind.DATASET,
}


def _resource(context: AccessContext, kind: str, asset_id: str) -> ResourceRef:
    return ResourceRef(kind=KINDS[kind], id=asset_id, tenant_id=context.tenant_id)


def _require(context: AccessContext, permission: Permission, resource: ResourceRef) -> None:
    decision = authorize(context, permission, resource)
    if decision.decision != AccessDecision.ALLOW:
        append_audit_event(
            AuditEvent(
                event_id=str(uuid4()),
                tenant_id=context.tenant_id,
                actor_principal_id=context.principal_id,
                actor_kind=context.principal_kind,
                action="test_asset.access_denied",
                resource=resource,
                decision=decision.decision,
                reason=decision.reason,
            )
        )
        raise HTTPException(status_code=403, detail=decision.reason)


def _load(context: AccessContext, kind: str, asset_id: str, version: int) -> TestAsset:
    asset = get_asset(context.tenant_id, kind, asset_id, version)
    if asset is None:
        raise HTTPException(status_code=422, detail=f"{kind} {asset_id}@{version} not found")
    _require(context, Permission.SCENARIO_READ, _resource(context, kind, asset_id))
    return asset


def _list(context: AccessContext, kind: str, latest: bool) -> list[TestAsset]:
    _require(context, Permission.SCENARIO_READ, _resource(context, kind, "collection"))
    return list(list_assets(context.tenant_id, kind, latest=latest))


def _save(context: AccessContext, kind: str, payload: Any, base: int | None = None) -> TestAsset:
    resource = _resource(context, kind, payload.id)
    _require(context, Permission.SCENARIO_CREATE, resource)
    if (
        kind == "requirement"
        and payload.confirmed
        and context.principal_kind != PrincipalKind.HUMAN
    ):
        raise HTTPException(status_code=403, detail="only humans can confirm a requirement")
    if kind == "test_case":
        for check in payload.checks:
            ref = check.requirement
            requirement = _load(context, "requirement", ref.id, ref.version)
            if ref.criterion_id not in {
                c.id for c in RequirementInput.model_validate(requirement.content).criteria
            }:
                raise HTTPException(
                    status_code=422, detail="criterion does not exist in requirement version"
                )
        if payload.dataset:
            _load(context, "dataset", payload.dataset.id, payload.dataset.version)
    event = AuditEvent(
        event_id=str(uuid4()),
        tenant_id=context.tenant_id,
        actor_principal_id=context.principal_id,
        actor_kind=context.principal_kind,
        action=f"{kind}.version_created",
        resource=resource,
        decision=AccessDecision.ALLOW,
        reason="immutable test asset version created",
    )
    return save_asset(
        context.tenant_id,
        kind,
        payload.id,
        payload.model_dump(mode="json"),
        context.principal_id,
        event,
        expected_version=base,
    )


@router.post("/desktop/assets/{base_version}", response_model=TestAsset)
def publish(
    base_version: int,
    payload: RequirementInput | DatasetInput | TestCaseInput,
    context: Annotated[AccessContext, Depends(get_access_context)],
) -> TestAsset:
    kind = {RequirementInput: "requirement", DatasetInput: "dataset", TestCaseInput: "test_case"}[
        type(payload)
    ]
    try:
        return _save(context, kind, payload, base_version)
    except AssetConflict as exc:
        raise HTTPException(409, "Cloud version changed; review both versions") from exc


@router.get("/requirements", response_model=list[TestAsset])
def requirements(
    context: Annotated[AccessContext, Depends(get_access_context)], latest: bool = True
) -> list[TestAsset]:
    return _list(context, "requirement", latest)


@router.post("/requirements", response_model=TestAsset)
def new_requirement(
    payload: RequirementInput, context: Annotated[AccessContext, Depends(get_access_context)]
) -> TestAsset:
    return _save(context, "requirement", payload)


@router.get("/test-cases", response_model=list[TestAsset])
def test_cases(
    context: Annotated[AccessContext, Depends(get_access_context)], latest: bool = True
) -> list[TestAsset]:
    return _list(context, "test_case", latest)


@router.post("/test-cases", response_model=TestAsset)
def new_test_case(
    payload: TestCaseInput, context: Annotated[AccessContext, Depends(get_access_context)]
) -> TestAsset:
    return _save(context, "test_case", payload)


@router.get("/datasets", response_model=list[TestAsset])
def datasets(
    context: Annotated[AccessContext, Depends(get_access_context)], latest: bool = True
) -> list[TestAsset]:
    return _list(context, "dataset", latest)


@router.post("/datasets", response_model=TestAsset)
def new_dataset(
    payload: DatasetInput, context: Annotated[AccessContext, Depends(get_access_context)]
) -> TestAsset:
    return _save(context, "dataset", payload)


def resolve_trace(
    scenario: PerformanceScenario | BrowserScenario,
    context: AccessContext,
    data_prepared: bool | None = None,
) -> dict[str, Any] | None:
    if not scenario.test_cases:
        return None
    cases: list[dict[str, Any]] = []
    requirements: dict[tuple[str, int], dict[str, Any]] = {}
    dataset = None
    dataset_refs: set[tuple[str, int] | None] = set()
    preparation_needed = False
    latest_requirements = {r.id: r.version for r in list_assets(context.tenant_id, "requirement")}
    latest_cases = {c.id: c.version for c in list_assets(context.tenant_id, "test_case")}
    review_reasons: set[str] = set()
    for case_ref in scenario.test_cases:
        asset = _load(context, "test_case", case_ref.id, case_ref.version)
        case = TestCaseInput.model_validate(asset.content)
        if latest_cases.get(asset.id) != asset.version:
            review_reasons.add(f"test case {asset.id}@{asset.version} is not the current version")
        cases.append(asset.model_dump(mode="json"))
        preparation_needed |= bool(case.preconditions.strip())
        for check in case.checks:
            if isinstance(scenario, BrowserScenario):
                if not isinstance(check, BrowserCaseCheck) or check.step_index >= len(
                    scenario.steps
                ):
                    raise HTTPException(
                        status_code=422, detail="浏览器场景需要有效的浏览器检查绑定"
                    )
                step = scenario.steps[check.step_index]
                if (
                    step.get("type") != "assert"
                    or json.dumps(
                        step.get("assertion"),
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=False,
                    )
                    != check.expression
                ):
                    raise HTTPException(status_code=422, detail="场景断言与用例冻结的断言不一致")
            elif isinstance(check, BrowserCaseCheck):
                raise HTTPException(status_code=422, detail="性能场景不能绑定浏览器检查")
            ref = check.requirement
            requirement = _load(context, "requirement", ref.id, ref.version)
            if latest_requirements.get(ref.id) != ref.version:
                review_reasons.add(f"requirement {ref.id}@{ref.version} is not the current version")
            requirements[(ref.id, ref.version)] = requirement.model_dump(mode="json")
        dataset_refs.add((case.dataset.id, case.dataset.version) if case.dataset else None)
        if case.dataset:
            dataset = _load(context, "dataset", case.dataset.id, case.dataset.version).model_dump(
                mode="json"
            )
    if len(dataset_refs) != 1:
        raise HTTPException(
            status_code=422, detail="cases in one run must use the same dataset version"
        )
    preparation_needed |= bool(dataset and dataset["content"]["preparation"].strip())
    if preparation_needed and data_prepared is False:
        raise HTTPException(
            status_code=422, detail="confirm preconditions and dataset preparation before running"
        )
    return {
        "cases": cases,
        "requirements": list(requirements.values()),
        "dataset": dataset,
        "preparation_confirmed_by": context.principal_id if data_prepared else None,
        "cleanup_status": "NOT_RECORDED",
        "review_reasons": sorted(review_reasons),
    }


@router.get("/requirements/coverage")
def coverage(
    context: Annotated[AccessContext, Depends(get_access_context)],
) -> list[dict[str, Any]]:
    requirements = _list(context, "requirement", True)
    cases = _list(context, "test_case", True)
    traces = []
    for trace in list_run_traces(context.tenant_id):
        run = get_run(trace["run_id"], context.tenant_id)
        if run is None:
            continue
        resource = ResourceRef(
            kind=ResourceKind.REPORT,
            id=run.id,
            tenant_id=context.tenant_id,
            owner_principal_id=run.created_by,
        )
        if authorize(context, Permission.REPORT_READ, resource).decision == AccessDecision.ALLOW:
            traces.append({**trace, "execution_status": run.execution_status.value})
    return project_coverage(requirements, cases, traces)
