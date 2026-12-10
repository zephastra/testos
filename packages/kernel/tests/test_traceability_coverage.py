from datetime import UTC, datetime
from typing import Any, cast

from testos_contracts import RunObservations, Validity
from testos_contracts import TestAsset as Asset
from testos_kernel.traceability import evaluate_linked_checks, project_coverage
from testos_kernel.validity import ValidityResult


def assets(
    confirmed: bool = True, requirement_version: int = 1, case_version: int = 1
) -> tuple[Asset, Asset]:
    requirement = Asset(
        kind="requirement",
        id="req",
        version=requirement_version,
        tenant_id="tenant",
        owner_principal_id="owner",
        created_at=datetime.now(UTC),
        content={
            "id": "req",
            "title": "Latency",
            "description": "Response latency",
            "source_kind": "human_spec",
            "source_ref": "spec#latency",
            "source_version": "v1",
            "confirmed": confirmed,
            "criteria": [{"id": "latency", "description": "p95 below 500"}],
        },
    )
    case = Asset(
        kind="test_case",
        id="case",
        version=case_version,
        tenant_id="tenant",
        owner_principal_id="owner",
        created_at=datetime.now(UTC),
        content={
            "id": "case",
            "title": "Latency check",
            "preconditions": "",
            "steps": ["Apply load"],
            "expected_result": "p95 below 500",
            "dataset": None,
            "checks": [
                {
                    "metric": "http_req_duration",
                    "expression": "p(95)<500",
                    "requirement": {"id": "req", "version": 1, "criterion_id": "latency"},
                }
            ],
        },
    )
    return requirement, case


def trace(
    case: Asset,
    outcome: str = "PASS",
    state: str = "COMPLETED",
    created: str = "2026-12-10T00:00:00Z",
) -> dict[str, Any]:
    check = cast(list[dict[str, Any]], case.content["checks"])[0]
    return {
        "run_id": "run",
        "created_at": created,
        "execution_status": state,
        "snapshot": {"cases": [case.model_dump()]},
        "results": [
            {
                "case_id": case.id,
                "case_version": case.version,
                "requirement": check["requirement"],
                "metric": check["metric"],
                "expression": check["expression"],
                "outcome": outcome,
            }
        ],
    }


def status(requirement: Asset, cases: list[Asset], traces: list[dict[str, Any]]) -> str:
    return str(project_coverage([requirement], cases, traces)[0]["status"])


def test_design_is_not_execution() -> None:
    req, case = assets()
    assert status(req, [], []) == "NOT_DESIGNED"
    assert status(req, [case], []) == "NOT_RUN"


def test_pass_requires_confirmed_current_requirement_and_case() -> None:
    req, case = assets()
    assert status(req, [case], [trace(case)]) == "PASS"
    req, _ = assets(confirmed=False)
    assert status(req, [case], [trace(case)]) == "NEEDS_REVIEW"
    req, _ = assets(requirement_version=2)
    assert status(req, [case], [trace(case)]) == "NEEDS_REVIEW"
    req, new_case = assets(case_version=2)
    assert status(req, [new_case], [trace(case)]) == "NOT_RUN"


def test_invalid_or_newer_pending_run_does_not_reuse_old_pass() -> None:
    req, case = assets()
    assert status(req, [case], [trace(case, state="ERROR")]) == "NOT_ASSESSED"
    assert status(req, [case], [trace(case, outcome="NOT_ASSESSED")]) == "NOT_ASSESSED"
    newer = trace(case, state="PENDING", created="2026-12-11T00:00:00Z")
    assert status(req, [case], [trace(case), newer]) == "NOT_RUN"
    assert status(req, [case], [trace(case, outcome="FAIL")]) == "FAIL"


def test_each_criterion_uses_its_own_actual_check_result() -> None:
    req, case = assets()
    criteria = cast(list[dict[str, Any]], req.content["criteria"])
    checks = cast(list[dict[str, Any]], case.content["checks"])
    criteria.append({"id": "errors", "description": "Error rate below 1%"})
    checks.append(
        {
            "metric": "http_req_failed",
            "expression": "rate<0.01",
            "requirement": {"id": "req", "version": 1, "criterion_id": "errors"},
        }
    )
    snapshot = {"cases": [case.model_dump()]}
    observations = RunObservations(
        run_id="run",
        request_count=100,
        metrics={"http_req_duration.p95": 42, "http_req_failed.rate": 0.5},
    )
    results = evaluate_linked_checks(snapshot, observations, ValidityResult(Validity.VALID, ()))
    live = trace(case)
    live["results"] = results
    projected = project_coverage([req], [case], [live])[0]
    assert projected["status"] == "FAIL"
    assert projected["criteria"][0]["status"] == "PASS"
    assert projected["criteria"][1]["status"] == "FAIL"
