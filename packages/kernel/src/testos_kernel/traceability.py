from typing import Any

from testos_contracts import RequirementInput, RunObservations, Slo, TestAsset, TestCaseInput

from .validity import ValidityResult
from .verdict import decide


def evaluate_linked_checks(
    snapshot: dict[str, Any],
    observations: RunObservations,
    validity: ValidityResult,
) -> list[dict[str, Any]]:
    results = []
    for record in snapshot["cases"]:
        case = TestCaseInput.model_validate(record["content"])
        for check in case.checks:
            verdict = decide(
                observations, [Slo(metric=check.metric, expression=check.expression)], validity
            )
            results.append(
                {
                    "case_id": record["id"],
                    "case_version": record["version"],
                    "requirement": check.requirement.model_dump(),
                    "metric": check.metric,
                    "expression": check.expression,
                    "outcome": verdict.outcome.value,
                    "validity": verdict.validity.value,
                    "reasons": list(verdict.reasons),
                }
            )
    return results


def _aggregate(states: list[str]) -> str:
    for state in ("FAIL", "NEEDS_REVIEW", "NOT_ASSESSED", "NOT_DESIGNED", "NOT_RUN"):
        if state in states:
            return state
    return "PASS" if states else "NOT_DESIGNED"


def project_coverage(
    requirements: list[TestAsset],
    cases: list[TestAsset],
    traces: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    # Traces arrive newest first. A newer pending/invalid run supersedes an old PASS.
    latest_runs: dict[tuple[str, int], dict[str, Any]] = {}
    for trace in sorted(traces, key=lambda t: t["created_at"], reverse=True):
        for case in trace["snapshot"]["cases"]:
            latest_runs.setdefault((case["id"], case["version"]), trace)
    output = []
    for requirement in requirements:
        criteria = []
        for criterion_model in RequirementInput.model_validate(requirement.content).criteria:
            criterion = criterion_model.model_dump()
            states: list[str] = []
            evidence = []
            stale = False
            for record in cases:
                case = TestCaseInput.model_validate(record.content)
                for check in case.checks:
                    ref = check.requirement
                    if ref.id != requirement.id or ref.criterion_id != criterion["id"]:
                        continue
                    if ref.version != requirement.version:
                        stale = True
                        continue
                    latest_trace = latest_runs.get((record.id, record.version))
                    state = "NOT_RUN"
                    if latest_trace:
                        matches = [
                            result
                            for result in latest_trace["results"]
                            if (
                                result["case_id"] == record.id
                                and result["case_version"] == record.version
                                and result["requirement"] == ref.model_dump()
                                and result["metric"] == check.metric
                                and result["expression"] == check.expression
                            )
                        ]
                        if latest_trace["execution_status"] in {"ERROR", "UNKNOWN", "CANCELLED"}:
                            state = "NOT_ASSESSED"
                        elif latest_trace["execution_status"] == "COMPLETED":
                            state = (
                                _aggregate([r["outcome"] for r in matches])
                                if matches
                                else "NOT_ASSESSED"
                            )
                    states.append(state)
                    evidence.append(
                        {
                            "case_id": record.id,
                            "case_version": record.version,
                            "run_id": latest_trace["run_id"] if latest_trace else None,
                            "status": state,
                        }
                    )
            if not states:
                states = ["NEEDS_REVIEW" if stale else "NOT_DESIGNED"]
            if not requirement.content["confirmed"]:
                states.append("NEEDS_REVIEW")
            criteria.append({**criterion, "status": _aggregate(states), "checks": evidence})
        output.append(
            {
                "requirement": requirement.model_dump(mode="json"),
                "status": _aggregate([c["status"] for c in criteria]),
                "criteria": criteria,
            }
        )
    return output
