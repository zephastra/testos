from testos_contracts import PerformanceScenario
from testos_k6.compiler import compile_scenario


def test_compiler_embeds_thresholds_and_stages() -> None:
    scenario = PerformanceScenario.model_validate(
        {
            "id": "test",
            "target": "reference-target",
            "environment": "test",
            "authorization": "test-auth",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [
                {"duration": "1s", "target": 1},
                {"duration": "1s", "target": 2},
                {"duration": "5s", "target": 2},
            ],
            "measurement": {"start_after_seconds": 2, "steady_state_seconds": 5},
            "slo": [
                {"metric": "http_req_failed", "expression": "rate<0.01"},
                {"metric": "http_req_duration", "expression": "p(95)<500"},
            ],
        }
    )

    script = compile_scenario(scenario)
    assert "rate<0.01" in script
    assert "p(95)<500" in script
    assert '"duration": "5s"' in script
    assert "__ENV.TARGET_URL" in script
