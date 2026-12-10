from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Any
from testos_contracts import TestCaseInput
from testos_contracts.traceability import BrowserCaseCheck

from testos_contracts import BrowserScenario, DriverResult, PerformanceScenario, Scenario
from testos_kernel import decide, evaluate_validity
from testos_kernel.functional import decide_functional
from testos_kernel.traceability import evaluate_linked_checks
from testos_kernel.verdict import VerdictDecision


@dataclass(frozen=True)
class Evaluation:
    verdict: VerdictDecision
    observations: dict[str, Any] | None
    linked_results: list[dict[str, Any]]


Evaluator = Callable[[Scenario, DriverResult, dict[str, Any] | None], Evaluation]


def performance_evaluator(
    scenario: Scenario, result: DriverResult, trace: dict[str, Any] | None
) -> Evaluation:
    if not isinstance(scenario, PerformanceScenario) or result.performance is None:
        raise ValueError("performance driver did not return performance observations")
    validity = evaluate_validity(
        result.performance, scenario.validity, min_samples=scenario.measurement.min_samples
    )
    verdict = decide(result.performance, scenario.slo, validity)
    linked = (
        evaluate_linked_checks(trace["snapshot"], result.performance, validity) if trace else []
    )
    return Evaluation(verdict, result.performance.model_dump(mode="json"), linked)


def browser_evaluator(
    scenario: Scenario, result: DriverResult, trace: dict[str, Any] | None
) -> Evaluation:
    if not isinstance(scenario, BrowserScenario):
        raise ValueError("browser evaluator requires a browser scenario")
    verdict = decide_functional(
        assertions=len(result.checks),
        failed=any(not c.passed for c in result.checks),
        execution_error=result.error,
    )
    linked = []
    if trace:
        observed = {c.index: c for c in result.checks}
        for record in trace["snapshot"]["cases"]:
            for check in TestCaseInput.model_validate(record["content"]).checks:
                if not isinstance(check, BrowserCaseCheck):
                    raise ValueError("browser trace contains a non-browser check")
                actual = observed.get(check.step_index + 1)
                linked.append(
                    {
                        "case_id": record["id"],
                        "case_version": record["version"],
                        "requirement": check.requirement.model_dump(),
                        "metric": check.metric,
                        "expression": check.expression,
                        "outcome": "NOT_ASSESSED"
                        if actual is None
                        else "PASS"
                        if actual.passed
                        else "FAIL",
                        "validity": "INCONCLUSIVE" if actual is None else "VALID",
                        "reasons": [] if actual else ["断言步骤未执行"],
                    }
                )
    return Evaluation(verdict, None, linked)


class EvaluationRegistry:
    def __init__(self) -> None:
        self._evaluators: dict[str, Evaluator] = {}

    def register(self, kind: str, evaluator: Evaluator) -> None:
        if kind in self._evaluators:
            raise ValueError(f"evaluator already registered: {kind}")
        self._evaluators[kind] = evaluator

    def evaluate(
        self, scenario: Scenario, result: DriverResult, trace: dict[str, Any] | None
    ) -> Evaluation:
        return self._evaluators[scenario.model_dump(mode="json")["kind"]](scenario, result, trace)


def discover_evaluators() -> EvaluationRegistry:
    registry = EvaluationRegistry()
    for point in entry_points(group="testos.evaluators"):
        registry.register(point.name, point.load())
    return registry
