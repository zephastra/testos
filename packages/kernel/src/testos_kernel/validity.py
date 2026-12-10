from dataclasses import dataclass

from testos_contracts import RunObservations, Validity, ValidityPolicy


@dataclass(frozen=True)
class ValidityResult:
    validity: Validity
    reasons: tuple[str, ...]


def evaluate_validity(
    observations: RunObservations,
    policy: ValidityPolicy,
    min_samples: int,
) -> ValidityResult:
    reasons: list[str] = []

    if observations.request_count < min_samples:
        reasons.append(
            f"insufficient samples: {observations.request_count} < {min_samples}"
        )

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
