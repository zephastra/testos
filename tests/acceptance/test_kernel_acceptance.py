from testos_contracts import (
    ComparisonResult,
    Outcome,
    ReleaseDecision,
    RunObservations,
    Slo,
    Validity,
    ValidityPolicy,
)
from testos_kernel import compare_median, decide, evaluate_validity


def _decide(observations: RunObservations):
    validity = evaluate_validity(observations, ValidityPolicy(), min_samples=1)
    return decide(
        observations,
        [Slo(metric="http_req_duration", expression="p(95)<500")],
        validity,
    )


def test_a6_empty_load_cannot_pass() -> None:
    observations = RunObservations(
        run_id="empty",
        request_count=0,
        metrics={"http_req_duration.p95": 0.0},
        steady_state_seconds=5.0,
        generator_cpu_max=0.2,
        generator_cpu_sustained_max_seconds=0.0,
    )
    result = _decide(observations)
    assert result.validity == Validity.INVALID
    assert result.outcome == Outcome.NOT_ASSESSED
    assert result.release_decision == ReleaseDecision.UNDECIDED


def test_a7_known_latency_regression_fails() -> None:
    observations = RunObservations(
        run_id="latency",
        request_count=100,
        metrics={"http_req_duration.p95": 520.0},
        steady_state_seconds=5.0,
        generator_cpu_max=0.2,
        generator_cpu_sustained_max_seconds=0.0,
    )
    result = _decide(observations)
    assert result.outcome == Outcome.FAIL
    assert result.release_decision == ReleaseDecision.BLOCK


def test_a4_generator_saturation_is_invalid() -> None:
    observations = RunObservations(
        run_id="saturated",
        request_count=100,
        metrics={"http_req_duration.p95": 100.0},
        steady_state_seconds=5.0,
        generator_cpu_max=0.99,
        generator_cpu_sustained_max_seconds=11.0,
    )
    result = _decide(observations)
    assert result.validity == Validity.INVALID
    assert result.outcome == Outcome.NOT_ASSESSED


def test_a8_high_variance_is_inconclusive() -> None:
    baseline = [100.0] * 20
    current = [105.0, 115.0] * 10
    assert (
        compare_median(current, baseline, threshold_absolute=10.0)
        == ComparisonResult.INCONCLUSIVE
    )
