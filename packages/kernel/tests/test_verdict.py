from testos_contracts import (
    Outcome,
    ReleaseDecision,
    RunObservations,
    Slo,
    Validity,
    ValidityPolicy,
)
from testos_kernel import decide, evaluate_validity


def _observations(**overrides: object) -> RunObservations:
    data = {
        "run_id": "run-1",
        "metrics": {"http_req_failed.rate": 0.0, "http_req_duration.p95": 120.0},
        "request_count": 100,
        "steady_state_seconds": 5.0,
        "generator_cpu_max": 0.2,
        "expected_rps": 10.0,
        "achieved_rps": 10.0,
    }
    data.update(overrides)
    return RunObservations.model_validate(data)


def _validity() -> ValidityPolicy:
    return ValidityPolicy()


def test_valid_run_passes() -> None:
    result = decide(
        _observations(),
        [Slo(metric="http_req_duration", expression="p(95)<500")],
        evaluate_validity(_observations(), _validity(), min_samples=10),
    )
    assert result.validity == Validity.VALID
    assert result.outcome == Outcome.PASS
    assert result.release_decision == ReleaseDecision.RELEASE


def test_slo_violation_blocks_release() -> None:
    observations = _observations(metrics={"http_req_duration.p95": 520.0})
    result = decide(
        observations,
        [Slo(metric="http_req_duration", expression="p(95)<500")],
        evaluate_validity(observations, _validity(), min_samples=10),
    )
    assert result.outcome == Outcome.FAIL
    assert result.release_decision == ReleaseDecision.BLOCK


def test_invalid_run_is_not_assessed() -> None:
    observations = _observations(generator_cpu_max=0.99)
    result = decide(
        observations,
        [Slo(metric="http_req_duration", expression="p(95)<500")],
        evaluate_validity(observations, _validity(), min_samples=10),
    )
    assert result.validity == Validity.INVALID
    assert result.outcome == Outcome.NOT_ASSESSED
    assert result.release_decision == ReleaseDecision.UNDECIDED


def test_missing_metric_is_invalid() -> None:
    observations = _observations(metrics={})
    result = decide(
        observations,
        [Slo(metric="http_req_duration", expression="p(95)<500")],
        evaluate_validity(observations, _validity(), min_samples=10),
    )
    assert result.validity == Validity.INVALID
    assert result.outcome == Outcome.NOT_ASSESSED
    assert any("missing metric" in reason for reason in result.reasons)
