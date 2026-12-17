import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import select, text
from testos_contracts import (
    AccessContext,
    AuditEvent,
    Permission,
    PrincipalKind,
    RequirementInput,
    ResourceKind,
    ResourceRef,
    Scenario,
    TestCaseInput,
)
from testos_contracts.references import VersionRef
from testos_contracts.regression import BaselineInput, RegressionExecute, RegressionInput
from testos_contracts.traceability import BrowserCaseCheck
from testos_kernel.comparison import assess_report, compare_reports, contract
from testos_kernel.performance_series import compare_series
from testos_storage import get_run, get_scenario_record
from testos_storage.models import RegressionExecutionModel, RegressionModel
from testos_storage.regressions import (
    execution,
    get_regression,
    list_executions,
    list_regressions,
    record,
)
from testos_storage.repository import _audit_model
from testos_storage.session import SessionLocal
from testos_storage.tenancy import tenant_scope
from testos_storage.traceability import get_asset

from .assets import _load, _save, resolve_trace
from .dependencies import get_access_context
from .deployment import deployment_status
from .routes import (
    _authorize,
    _scenario_audit,
    _submit_run,
    create_scenario_record,
    read_report,
)

router = APIRouter()
Context = Annotated[AccessContext, Depends(get_access_context)]


def _permission(
    context: AccessContext, permission: Permission, identifier: str = "collection"
) -> None:
    _authorize(
        context,
        permission,
        ResourceRef(kind=ResourceKind.REGRESSION, id=identifier, tenant_id=context.tenant_id),
        "regression." + permission.value,
    )


def _human(context: AccessContext) -> None:
    if context.principal_kind != PrincipalKind.HUMAN:
        raise HTTPException(
            status_code=403, detail="A human must approve regression scope and baseline"
        )


def _event(
    context: AccessContext, identifier: str, action: str, metadata: dict[str, Any] | None = None
) -> AuditEvent:
    return _scenario_audit(
        context,
        ResourceRef(kind=ResourceKind.REGRESSION, id=identifier, tenant_id=context.tenant_id),
        action,
        "regression workflow",
        metadata,
    )


def _load_regression(identifier: str, context: AccessContext) -> dict[str, Any]:
    _permission(context, Permission.SCENARIO_READ, identifier)
    row = get_regression(context.tenant_id, identifier)
    if not row:
        raise HTTPException(status_code=404, detail="Regression not found")
    return row


def _spec(run_id: str, context: AccessContext) -> dict[str, Any]:
    run = get_run(run_id, context.tenant_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    scenario = get_scenario_record(run.scenario_id, context.tenant_id)
    if not scenario or not scenario.spec:
        raise HTTPException(status_code=409, detail="Frozen scenario is unavailable")
    return dict(scenario.spec)


@router.get("/comparisons")
def comparison(baseline_run_id: str, candidate_run_id: str, context: Context) -> dict[str, Any]:
    before = read_report(baseline_run_id, context)
    after = read_report(candidate_run_id, context)
    return compare_reports(
        before, after, _spec(baseline_run_id, context), _spec(candidate_run_id, context)
    )


@router.get("/regressions")
def regressions(context: Context) -> list[dict[str, Any]]:
    _permission(context, Permission.SCENARIO_READ)
    return list_regressions(context.tenant_id)


@router.get("/regressions/{identifier}")
def regression(identifier: str, context: Context) -> dict[str, Any]:
    row = _load_regression(identifier, context)
    return {**row, "executions": list_executions(context.tenant_id, identifier)}


@router.post("/regressions")
def save_regression(payload: RegressionInput, context: Context) -> dict[str, Any]:
    _human(context)
    _permission(context, Permission.SCENARIO_CREATE)
    source = cast(dict[str, Any], read_report(payload.source_run_id, context))
    if source["run"]["execution_status"] != "COMPLETED":
        raise HTTPException(status_code=422, detail="Only completed runs can become regressions")
    if payload.kind == "defect" and (
        source["run"]["outcome"] != "FAIL" or source["run"]["validity"] != "VALID"
    ):
        raise HTTPException(
            status_code=422, detail="A defect regression requires an observed failed run"
        )
    spec = _spec(payload.source_run_id, context)
    digest = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
    identifier = str(
        uuid5(
            NAMESPACE_URL, context.tenant_id + ":" + context.principal_id + ":" + payload.request_id
        )
    )
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        s.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": "regression:" + identifier},
        )
        previous = s.get(RegressionModel, (context.tenant_id, identifier))
        if previous:
            if previous.content["request_hash"] != digest:
                raise HTTPException(
                    status_code=409, detail="Request ID already used for different content"
                )
            return record(previous)
        refs = [r.model_dump(mode="json") for r in payload.test_cases] or spec.get("test_cases", [])
        if payload.rule:
            req = _load(context, "requirement", payload.rule.id, payload.rule.version)
            rule = RequirementInput.model_validate(req.content)
            if not rule.confirmed or not any(
                c.id == payload.rule.criterion_id for c in rule.criteria
            ):
                raise HTTPException(status_code=422, detail="Select a confirmed business criterion")
            if (
                spec.get("kind") != "browser"
                or payload.step_index is None
                or payload.step_index >= len(spec["steps"])
                or spec["steps"][payload.step_index]["type"] != "assert"
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Select an existing browser assertion; do not weaken assertions",
                )
            source_dataset = (
                _load(context, "test_case", refs[0]["id"], refs[0]["version"]).content.get(
                    "dataset"
                )
                if refs
                else None
            )
            case = TestCaseInput(
                id="reg-" + identifier[:24],
                title=payload.title,
                dataset=VersionRef.model_validate(source_dataset) if source_dataset else None,
                steps=[json.dumps(step, ensure_ascii=False) for step in spec["steps"][:50]],
                expected_result=next(
                    c.description for c in rule.criteria if c.id == payload.rule.criterion_id
                ),
                checks=[
                    BrowserCaseCheck.model_validate(
                        {
                            "kind": "browser",
                            "step_index": payload.step_index,
                            "expression": json.dumps(
                                spec["steps"][payload.step_index]["assertion"],
                                sort_keys=True,
                                separators=(",", ":"),
                                ensure_ascii=False,
                            ),
                            "requirement": payload.rule.model_dump(mode="json"),
                        }
                    )
                ],
            )
            existing = get_asset(context.tenant_id, "test_case", case.id, 1)
            if existing and existing.content != case.model_dump(mode="json"):
                raise HTTPException(status_code=409, detail="Regression case ID conflict")
            asset = existing or _save(context, "test_case", case)
            refs.append({"id": asset.id, "version": asset.version})
        if not refs:
            raise HTTPException(
                status_code=422,
                detail="Link a confirmed business rule or existing test cases before saving",
            )
        spec = {
            **spec,
            "id": "regression-" + identifier,
            "test_cases": list({(r["id"], r["version"]): r for r in refs}.values()),
        }
        scenario = TypeAdapter(Scenario).validate_python(spec)
        trace = resolve_trace(scenario, context)
        if (
            not trace
            or trace.get("review_reasons")
            or any(not r["content"]["confirmed"] for r in trace["requirements"])
        ):
            raise HTTPException(
                status_code=422, detail="Regression rules must be confirmed and current"
            )
        create_scenario_record(scenario, context)
        row = RegressionModel(
            tenant_id=context.tenant_id,
            id=identifier,
            created_by=context.principal_id,
            content={
                "request_hash": digest,
                "title": payload.title,
                "description": payload.description,
                "kind": payload.kind,
                "source_run_id": payload.source_run_id,
                "scenario": scenario.model_dump(mode="json"),
                "trace_snapshot": trace,
                "approved_at": datetime.now(UTC).isoformat(),
            },
            created_at=datetime.now(UTC),
        )
        s.add(row)
        audit, _ = _audit_model(
            s,
            _event(
                context, identifier, "regression.created", {"source_run_id": payload.source_run_id}
            ),
        )
        s.add(audit)
        s.commit()
        return record(row)


@router.post("/regressions/{identifier}/execute")
def execute_regression(
    identifier: str, payload: RegressionExecute, context: Context
) -> dict[str, Any]:
    row = _load_regression(identifier, context)
    _permission(context, Permission.RUN_SUBMIT, identifier)
    if not payload.confirm_data_effects:
        raise HTTPException(
            status_code=422, detail="Confirm preconditions and data effects before execution"
        )
    spec = row["content"]["scenario"]
    scenario = TypeAdapter(Scenario).validate_python(spec)
    trace = resolve_trace(scenario, context, data_prepared=True)
    if (
        not trace
        or trace.get("review_reasons")
        or any(not r["content"]["confirmed"] for r in trace["requirements"])
    ):
        raise HTTPException(
            status_code=409,
            detail="Business rules changed: review a new regression version before running",
        )
    # Machine execution only submits an existing, human-approved frozen scenario.
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        s.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": "regression-execute:" + context.tenant_id + ":" + identifier},
        )
        previous = s.scalar(
            select(RegressionExecutionModel).where(
                RegressionExecutionModel.tenant_id == context.tenant_id,
                RegressionExecutionModel.regression_id == identifier,
                RegressionExecutionModel.request_id == payload.request_id,
            )
        )
        if previous:
            if (
                previous.build_ref != payload.build_ref
                or previous.commit_sha != payload.commit_sha
                or previous.submitted_by != context.principal_id
            ):
                raise HTTPException(
                    status_code=409, detail="Execution request ID already has different provenance"
                )
            run = get_run(previous.run_id, context.tenant_id)
            if not run:
                raise HTTPException(status_code=409, detail="Submitted run is unavailable")
            return {"run": run.model_dump(mode="json"), "execution": execution(previous)}
        key = "reg:" + str(
            uuid5(NAMESPACE_URL, context.tenant_id + ":" + identifier + ":" + payload.request_id)
        )
        run = _submit_run(scenario, context, key, data_prepared=True)
        current = s.get(RegressionModel, (context.tenant_id, identifier))
        if current is None:
            raise HTTPException(status_code=404, detail="Regression not found")
        item = RegressionExecutionModel(
            tenant_id=context.tenant_id,
            run_id=run.id,
            regression_id=identifier,
            request_id=payload.request_id,
            baseline_run_id=current.baseline_run_id,
            build_ref=payload.build_ref,
            commit_sha=payload.commit_sha,
            submitted_by=context.principal_id,
            created_at=datetime.now(UTC),
        )
        s.add(item)
        audit, _ = _audit_model(
            s,
            _event(
                context,
                identifier,
                "regression.executed",
                {
                    "run_id": run.id,
                    "build_ref": payload.build_ref,
                    "baseline_run_id": item.baseline_run_id,
                },
            ),
        )
        s.add(audit)
        s.commit()
        return {"run": run.model_dump(mode="json"), "execution": execution(item)}


@router.put("/regressions/{identifier}/baseline")
def set_baseline(identifier: str, payload: BaselineInput, context: Context) -> dict[str, Any]:
    _human(context)
    row = _load_regression(identifier, context)
    _permission(context, Permission.SCENARIO_CREATE, identifier)
    report = cast(dict[str, Any], read_report(payload.run_id, context))
    spec = row["content"]["scenario"]
    if (
        contract(_spec(payload.run_id, context)) != contract(spec)
        or assess_report(report, spec)
        or report["run"]["outcome"] != "PASS"
        or report["run"]["release_decision"] != "RELEASE"
        or not report["run"].get("execution_binding")
    ):
        raise HTTPException(
            status_code=422,
            detail="Baseline requires a valid pass of the same frozen test and execution evidence",
        )
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        item = s.get(RegressionModel, (context.tenant_id, identifier))
        if item is None:
            raise HTTPException(status_code=404, detail="Regression not found")
        item.baseline_run_id = payload.run_id
        audit, _ = _audit_model(
            s,
            _event(context, identifier, "regression.baseline_selected", {"run_id": payload.run_id}),
        )
        s.add(audit)
        s.commit()
        return record(item)


@router.get("/regressions/{identifier}/runs/{run_id}/result")
def regression_result(identifier: str, run_id: str, context: Context) -> dict[str, Any]:
    _load_regression(identifier, context)
    with tenant_scope(context.tenant_id), SessionLocal() as s:
        item = s.get(RegressionExecutionModel, (context.tenant_id, run_id))
        if not item or item.regression_id != identifier:
            raise HTTPException(status_code=404, detail="Regression execution not found")
        provenance = execution(item)
    report = read_report(run_id, context)
    baseline = provenance["baseline_run_id"]
    if baseline:
        result = comparison(baseline, run_id, context)
    else:
        result = {
            "gate": "INCONCLUSIVE",
            "comparable": False,
            "warnings": ["baseline_not_selected_at_submission"],
            "checks": [],
            "metrics": [],
            "limitations": [
                "Select a baseline and submit again. Prior submissions retain their baseline."
            ],
        }
    return {"execution": provenance, "report": report, "comparison": result}


class SeriesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repository: str = Field(min_length=1, max_length=256)
    baseline_run_id: str = Field(min_length=1, max_length=128)


@router.post("/regressions/{identifier}/performance-comparison")
def performance_comparison(
    identifier: str, payload: SeriesInput, context: Context
) -> dict[str, Any]:
    """Compare existing alternating executions. Never deploy or submit a run here."""
    record = _load_regression(identifier, context)
    spec = record["content"]["scenario"]
    if spec.get("kind") != "performance":
        raise HTTPException(422, "A frozen performance regression is required")
    anchor = record.get("baseline_run_id")
    if not anchor or anchor != payload.baseline_run_id:
        raise HTTPException(409, "Selected baseline missing or changed")
    count = spec.get("repetition", {}).get("runs", 5)
    if not 2 <= count <= 50:
        raise HTTPException(422, "Series require 2 to 50 planned pairs")
    # Never let a caller skip a failed trial or reorder results.
    history = list(reversed(list_executions(context.tenant_id, identifier)))
    start = next((i for i, v in enumerate(history) if v["run_id"] == anchor), None)
    if start is None:
        raise HTTPException(409, "Choose a baseline among recent executions of this regression")
    rows = []
    for i, meta in enumerate(history[start : start + 2 * count]):
        rid = meta["run_id"]
        if i and meta["baseline_run_id"] != anchor:
            raise HTTPException(409, "The selected baseline changed between executions")
        report = read_report(rid, context)
        actual = _spec(rid, context)
        status = deployment_status(
            {"report": report, "execution": meta}, actual, payload.repository
        )
        rows.append(dict(spec=actual, report=report, version=meta["commit_sha"], deployment=status))
    return {
        **compare_series(spec, rows),
        "baseline_run_id": anchor,
        "repository": payload.repository,
    }
