import re
from dataclasses import dataclass

from testos_contracts import (
    Outcome,
    ReleaseDecision,
    RunObservations,
    Slo,
    Validity,
)

from .validity import ValidityResult

_SLO_PATTERN = re.compile(r"^(rate|p\(\d+\))\s*(<=|<|>=|>|==)\s*([0-9]+(?:\.[0-9]+)?)$")


@dataclass(frozen=True)
class SloEvaluation:
    invalid_reasons: tuple[str, ...]
    failures: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.invalid_reasons and not self.failures


@dataclass(frozen=True)
class VerdictDecision:
    validity: Validity
    outcome: Outcome
    release_decision: ReleaseDecision
    reasons: tuple[str, ...]


def _metric_key(metric: str, statistic: str) -> str:
    if statistic.startswith("p("):
        percentile = statistic[2:-1]
        return f"{metric}.p{percentile}"
    return f"{metric}.{statistic}"


def _compare(value: float, operator: str, threshold: float) -> bool:
    if operator == "<":
        return value < threshold
    if operator == "<=":
        return value <= threshold
    if operator == ">":
        return value > threshold
    if operator == ">=":
        return value >= threshold
    if operator == "==":
        return value == threshold
    raise ValueError(f"unsupported operator: {operator}")


def evaluate_slo(observations: RunObservations, slos: list[Slo]) -> SloEvaluation:
    invalid_reasons: list[str] = []
    failures: list[str] = []
    for slo in slos:
        match = _SLO_PATTERN.match(slo.expression.strip())
        if match is None:
            invalid_reasons.append(f"malformed SLO expression: {slo.expression}")
            continue
        statistic, operator, raw_threshold = match.groups()
        key = _metric_key(slo.metric, statistic)
        if key not in observations.metrics:
            invalid_reasons.append(f"missing metric for SLO: {key}")
            continue
        value = observations.metrics[key]
        threshold = float(raw_threshold)
        if not _compare(value, operator, threshold):
            failures.append(f"SLO violated: {key}={value:.4f}, expected {slo.expression}")
    return SloEvaluation(tuple(invalid_reasons), tuple(failures))


def decide(
    observations: RunObservations,
    slos: list[Slo],
    validity: ValidityResult,
) -> VerdictDecision:
    if validity.validity != Validity.VALID:
        return VerdictDecision(
            validity=validity.validity,
            outcome=Outcome.NOT_ASSESSED,
            release_decision=ReleaseDecision.UNDECIDED,
            reasons=validity.reasons,
        )

    evaluation = evaluate_slo(observations, slos)
    if evaluation.invalid_reasons:
        return VerdictDecision(
            validity=Validity.INVALID,
            outcome=Outcome.NOT_ASSESSED,
            release_decision=ReleaseDecision.UNDECIDED,
            reasons=evaluation.invalid_reasons,
        )
    if evaluation.passed:
        return VerdictDecision(
            validity=Validity.VALID,
            outcome=Outcome.PASS,
            release_decision=ReleaseDecision.RELEASE,
            reasons=("all SLOs satisfied",),
        )
    return VerdictDecision(
        validity=Validity.VALID,
        outcome=Outcome.FAIL,
        release_decision=ReleaseDecision.BLOCK,
        reasons=evaluation.failures,
    )
