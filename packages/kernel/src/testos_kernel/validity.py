import math
from dataclasses import dataclass

from testos_contracts import PerformanceScenario, RunObservations, Validity, ValidityPolicy


@dataclass(frozen=True)
class ValidityResult:
    validity: Validity
    reasons: tuple[str, ...]


def evaluate_validity(
    observations: RunObservations,
    policy: ValidityPolicy,
    min_samples: int,
    *,
    minimum_counts: dict[str, int] | None = None,
) -> ValidityResult:
    reasons: list[str] = []

    if observations.request_count < min_samples:
        reasons.append(f"insufficient samples: {observations.request_count} < {min_samples}")

    for name, minimum in (minimum_counts or {}).items():
        value = observations.metrics.get(name)
        if type(minimum) is not int or minimum < 1:
            reasons.append(f"invalid sample requirement: {name}")
        elif value is None or not math.isfinite(value) or not float(value).is_integer():
            reasons.append(f"missing or invalid sample count: {name}")
        elif value < minimum:
            reasons.append(f"insufficient {name}: {value:g} < {minimum}")

    if observations.steady_state_seconds is None or observations.steady_state_seconds <= 0:
        reasons.append("steady-state window is missing or empty")

    if observations.dropped_iterations > 0:
        reasons.append(f"dropped iterations: {observations.dropped_iterations}")

    if (
        observations.generator_cpu_max is None
        and observations.generator_cpu_sustained_max_seconds is None
    ):
        reasons.append("generator CPU observation is missing")

    if observations.generator_cpu_sustained_max_seconds is not None:
        sustained = observations.generator_cpu_sustained_max_seconds
        if sustained >= policy.generator_cpu_sustained_seconds:
            reasons.append(
                "generator CPU saturated for too long: "
                f"{sustained:.2f}s >= {policy.generator_cpu_sustained_seconds:.2f}s"
            )
    elif observations.generator_cpu_max is not None:
        if observations.generator_cpu_max > policy.generator_cpu_max:
            reasons.append(
                "generator CPU saturated and saturation duration is missing: "
                f"{observations.generator_cpu_max:.2f} > {policy.generator_cpu_max:.2f}"
            )

    if observations.expected_rps is not None:
        if observations.achieved_rps is None:
            reasons.append("expected RPS was set but achieved RPS is missing")
        else:
            ratio = observations.achieved_rps / observations.expected_rps
            if ratio < policy.achieved_rate_min_ratio:
                reasons.append(
                    "target load not reached: "
                    f"ratio {ratio:.2f} < {policy.achieved_rate_min_ratio:.2f}"
                )

    if observations.clock_skew_ms is not None:
        if observations.clock_skew_ms > policy.clock_skew_max_ms:
            reasons.append(
                "clock skew too large: "
                f"{observations.clock_skew_ms:.1f}ms > {policy.clock_skew_max_ms:.1f}ms"
            )

    if reasons:
        return ValidityResult(Validity.INVALID, tuple(reasons))
    return ValidityResult(Validity.VALID, ())


def performance_validity(
    scenario: PerformanceScenario, observations: RunObservations
) -> ValidityResult:
    minimum_counts: dict[str, int] = {}
    if scenario.executor == "k6":
        for key, metric in (
            ("min_workflows", "workflow_completed.count"),
            ("min_participating_vus", "workflow_participating_vus.count"),
        ):
            requirement = scenario.driver_options.get(key)
            if requirement is not None:
                if type(requirement) is not int or requirement < 1:
                    raise ValueError(f"invalid sampling requirement: {key}")
                minimum_counts[metric] = requirement
    return evaluate_validity(
        observations,
        scenario.validity,
        min_samples=scenario.measurement.min_samples,
        minimum_counts=minimum_counts,
    )
