import pytest
from pydantic import ValidationError

from testos_contracts import PerformanceScenario


def _payload() -> dict[str, object]:
    return {
        "id": "scenario-1",
        "target": "reference-target",
        "environment": "test",
        "authorization": "test-auth",
        "target_url": "http://127.0.0.1:9001/work",
        "stages": [
            {"duration": "2s", "target": 1},
            {"duration": "2s", "target": 2},
            {"duration": "5s", "target": 2},
        ],
        "measurement": {"start_after_seconds": 4, "steady_state_seconds": 5},
        "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
    }


def test_explicit_steady_state_window_is_preserved() -> None:
    scenario = PerformanceScenario.model_validate(_payload())

    assert scenario.measurement.start_after_seconds == 4.0
    assert scenario.steady_state_seconds == 5.0
    assert scenario.total_duration_seconds == 9.0


def test_multi_stage_scenario_requires_explicit_window() -> None:
    payload = _payload()
    payload["measurement"] = {"min_samples": 10}

    with pytest.raises(ValidationError, match="explicit"):
        PerformanceScenario.model_validate(payload)


def test_measurement_window_cannot_exceed_scenario_duration() -> None:
    payload = _payload()
    payload["measurement"] = {"start_after_seconds": 5, "steady_state_seconds": 5}

    with pytest.raises(ValidationError, match="beyond"):
        PerformanceScenario.model_validate(payload)


def test_measurement_window_cannot_include_ramp_stage() -> None:
    payload = _payload()
    payload["measurement"] = {"start_after_seconds": 2, "steady_state_seconds": 5}

    with pytest.raises(ValidationError, match="constant-load"):
        PerformanceScenario.model_validate(payload)


def test_stage_duration_must_be_positive() -> None:
    payload = _payload()
    payload["stages"] = [{"duration": "0s", "target": 1}]

    with pytest.raises(ValidationError, match="positive"):
        PerformanceScenario.model_validate(payload)
