import json
from pathlib import Path

from testos_contracts import PerformanceScenario
from testos_k6 import parse_points, parse_summary


def _scenario() -> PerformanceScenario:
    return PerformanceScenario.model_validate(
        {
            "id": "test",
            "target": "reference-target",
            "environment": "test",
            "authorization": "test-auth",
            "target_url": "http://127.0.0.1:9001/work",
            "expected_rps": 2,
            "stages": [
                {"duration": "1s", "target": 1},
                {"duration": "1s", "target": 2},
                {"duration": "5s", "target": 2},
            ],
            "measurement": {
                "start_after_seconds": 2,
                "steady_state_seconds": 5,
                "min_samples": 1,
            },
            "slo": [{"metric": "http_req_duration", "expression": "p(95)<500"}],
        }
    )


def test_parse_k6_summary(tmp_path: Path) -> None:
    summary = tmp_path / "summary.json"
    summary.write_text(
        json.dumps(
            {
                "metrics": {
                    "http_req_duration": {
                        "values": {"avg": 100.0, "p(95)": 150.0, "p(99)": 180.0}
                    },
                    "http_req_failed": {"values": {"rate": 0.0, "fails": 0}},
                    "http_reqs": {"values": {"count": 50, "rate": 10.0}},
                    "iterations": {"values": {"count": 50, "rate": 10.0}},
                    "dropped_iterations": {"values": {"count": 0}},
                }
            }
        ),
        encoding="utf-8",
    )

    observations = parse_summary(
        summary,
        run_id="run-1",
        scenario=_scenario(),
        generator_cpu_max=0.2,
    )

    assert observations.request_count == 50
    assert observations.metrics["http_req_duration.p95"] == 150.0
    assert observations.achieved_rps == 10.0
    assert observations.steady_state_seconds == 5.0


def test_parse_points_excludes_warmup(tmp_path: Path) -> None:
    points_path = tmp_path / "points.json"
    lines = [
        {
            "type": "Point",
            "metric": "http_req_duration",
            "data": {"time": "2026-12-09T10:00:01Z", "value": 9999},
        },
        {
            "type": "Point",
            "metric": "http_req_duration",
            "data": {"time": "2026-12-09T10:00:11Z", "value": 200},
        },
        {
            "type": "Point",
            "metric": "http_req_duration",
            "data": {"time": "2026-12-09T10:00:12Z", "value": 300},
        },
        {
            "type": "Point",
            "metric": "http_req_duration",
            "data": {"time": "2026-12-09T10:00:21Z", "value": 8888},
        },
        {
            "type": "Point",
            "metric": "http_req_failed",
            "data": {"time": "2026-12-09T10:00:11Z", "value": 0},
        },
        {
            "type": "Point",
            "metric": "http_req_failed",
            "data": {"time": "2026-12-09T10:00:12Z", "value": 1},
        },
    ]
    points_path.write_text(
        "\n".join(json.dumps(line) for line in lines),
        encoding="utf-8",
    )

    scenario = PerformanceScenario.model_validate(
        {
            **_scenario().model_dump(),
            "stages": [
                {"duration": "5s", "target": 1},
                {"duration": "5s", "target": 2},
                {"duration": "10s", "target": 2},
            ],
            "measurement": {
                "window": "steady_state",
                "start_after_seconds": 10,
                "steady_state_seconds": 10,
                "min_samples": 1,
            },
        }
    )
    observations = parse_points(points_path, run_id="run-points", scenario=scenario)

    assert observations.request_count == 2
    assert observations.error_count == 1
    assert observations.metrics["http_req_duration.p95"] == 295.0
    assert observations.metrics["http_req_failed.rate"] == 0.5
    assert observations.achieved_rps == 0.2
