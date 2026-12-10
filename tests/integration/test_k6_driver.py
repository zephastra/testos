import os
import shutil
from datetime import datetime, timedelta, timezone
from threading import Event

import pytest
from testos_contracts import PerformanceScenario
from testos_driver_sdk import DriverContext
from testos_k6 import K6Driver

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_INTEGRATION") != "1",
    reason="set TESTOS_RUN_INTEGRATION=1 and install k6 to run real integration tests",
)


def test_k6_binary_is_available() -> None:
    assert shutil.which(os.getenv("K6_BIN", "k6")) is not None


def test_k6_executes_and_exports_raw_points(tmp_path) -> None:
    scenario = PerformanceScenario.model_validate(
        {
            "id": "integration-k6",
            "target": "reference-target",
            "environment": "test",
            "authorization": "integration-only",
            "target_url": os.getenv("TESTOS_TARGET_URL", "http://127.0.0.1:9001/work"),
            "expected_rps": 2,
            "stages": [{"duration": "2s", "target": 2}],
            "measurement": {"min_samples": 1},
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
        }
    )
    context = DriverContext(
        run_id="integration-k6-run",
        workdir=tmp_path,
        deadline=datetime.now(timezone.utc) + timedelta(seconds=30),
        cancel_event=Event(),
    )
    driver = K6Driver()
    driver.validate(scenario)
    driver.prepare(context)
    driver.stimulate(context, scenario)

    health = driver.health(context)
    assert health["returncode"] in (0, 99)
    assert health["timed_out"] is False
    assert health["cancelled"] is False

    observations = driver.observe(context, scenario)
    assert observations.request_count > 0
    assert observations.achieved_rps > 0
    assert (tmp_path / "points.json").stat().st_size > 0
    assert (tmp_path / "summary.json").stat().st_size > 0
