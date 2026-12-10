from testos_contracts import RunObservations, Validity, ValidityPolicy
from testos_kernel import evaluate_validity


def _observations(**overrides: object) -> RunObservations:
    data = {
        "run_id": "run-1",
        "request_count": 100,
        "steady_state_seconds": 5.0,
        "generator_cpu_max": 0.2,
        "expected_rps": 10.0,
        "achieved_rps": 10.0,
    }
    data.update(overrides)
    return RunObservations.model_validate(data)


def test_low_sample_count_is_invalid() -> None:
    result = evaluate_validity(_observations(request_count=5), ValidityPolicy(), min_samples=10)
    assert result.validity == Validity.INVALID
    assert any("insufficient samples" in reason for reason in result.reasons)


def test_cpu_saturation_is_invalid() -> None:
    result = evaluate_validity(
        _observations(generator_cpu_max=0.99, generator_cpu_sustained_max_seconds=11.0),
        ValidityPolicy(),
        min_samples=10,
    )
    assert result.validity == Validity.INVALID


def test_brief_cpu_spike_does_not_invalidate_run() -> None:
    result = evaluate_validity(
        _observations(generator_cpu_max=0.99, generator_cpu_sustained_max_seconds=0.2),
        ValidityPolicy(),
        min_samples=10,
    )
    assert result.validity == Validity.VALID


def test_load_shortfall_is_invalid() -> None:
    result = evaluate_validity(
        _observations(achieved_rps=2.0), ValidityPolicy(), min_samples=10
    )
    assert result.validity == Validity.INVALID


def test_valid_observations() -> None:
    result = evaluate_validity(_observations(), ValidityPolicy(), min_samples=10)
    assert result.validity == Validity.VALID


def test_missing_cpu_observation_is_invalid() -> None:
    result = evaluate_validity(
        _observations(generator_cpu_max=None), ValidityPolicy(), min_samples=10
    )
    assert result.validity == Validity.INVALID
    assert "generator CPU observation is missing" in result.reasons
