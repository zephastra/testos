"""W4.1: terminal workflow events count only inside the approved window."""

import json
from pathlib import Path

import pytest
from testos_contracts import DriverResult, PerformanceScenario
from testos_k6.parser import parse_points
from testos_worker.evaluation import performance_evaluator


@pytest.mark.parametrize(
    ("vus", "failed", "outcome", "reason"),
    [
        (["1", "2"], False, "PASS", ""),
        (["1", "2"], True, "FAIL", ""),
        (["1", "1"], False, "NOT_ASSESSED", "workflow_participating_vus.count"),
        (["1"], False, "NOT_ASSESSED", "workflow_completed.count"),
        (["1", None], False, "NOT_ASSESSED", "missing or invalid"),
        (["1", "01"], False, "NOT_ASSESSED", "missing or invalid"),
        ([], False, "NOT_ASSESSED", "missing or invalid"),
    ],
)
def test_sampling(
    tmp_path: Path, vus: list[str | None], failed: bool, outcome: str, reason: str
) -> None:
    scenario = PerformanceScenario.model_validate(
        {
            "id": "sample",
            "target": "local",
            "environment": "test",
            "authorization": "local",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "4s", "target": 2}],
            "measurement": {"start_after_seconds": 1, "steady_state_seconds": 2, "min_samples": 4},
            "slo": [{"metric": "workflow_failed", "expression": "rate<=0"}],
            "driver_options": {
                "operations": [{"id": "query", "path": "/work", "contains": "ready"}],
                "min_workflows": 2,
                "min_participating_vus": 2,
            },
        }
    )
    path = tmp_path / "points.json"

    def point(metric: str, at: int, value: int, vu: str | None = None) -> str:
        return json.dumps(
            {
                "metric": metric,
                "type": "Point",
                "data": {
                    "time": f"2026-12-15T00:00:0{at}Z",
                    "value": value,
                    "tags": {"testos_vu": vu} if vu else {},
                },
            }
        )

    event = "testos_workflow_failed"
    rows = [point(event, 0, 1, "2"), point(event, 3, 1, "2")]
    for _ in range(4):
        rows.extend([point("http_req_duration", 1, 10), point("http_req_failed", 1, 0)])
    rows.extend(point(event, 2, int(failed), vu) for vu in vus)
    path.write_text("\n".join(rows))
    observed = parse_points(path, run_id="run", scenario=scenario, generator_cpu_max=0.1)
    assert observed.request_count == 4
    assert observed.metrics["http_req_failed.rate"] == 0
    verdict = performance_evaluator(scenario, DriverResult(performance=observed), None).verdict
    assert verdict.outcome.value == outcome
    if reason:
        assert verdict.validity.value == "INVALID"
        assert any(reason in item for item in verdict.reasons)
    else:
        assert verdict.validity.value == "VALID"
