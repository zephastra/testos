import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from pathlib import Path
from threading import Thread

import pytest
from testos_contracts import PerformanceScenario
from testos_k6.compiler import compile_scenario
from testos_k6.parser import parse_points


def flow(port: int) -> PerformanceScenario:
    return PerformanceScenario.model_validate(
        {
            "id": "session",
            "target": "local",
            "environment": "test",
            "authorization": "local",
            "target_url": f"http://127.0.0.1:{port}/",
            "stages": [{"duration": "4s", "target": 2}],
            "measurement": {"min_samples": 2},
            "slo": [{"metric": "workflow_failed", "expression": "rate<=0"}],
            "driver_options": {
                "session_field": "customerId",
                "operations": [
                    {"id": name, "path": "/" + name, "contains": "ready"}
                    for name in ("session", "orders")
                ],
            },
        }
    )


def test_session_plan_validation() -> None:
    plan = flow(8000)
    plan.driver_options["session_field"] = "bad.path"
    with pytest.raises(ValueError):
        compile_scenario(plan)
    plan.driver_options["session_field"] = "key"
    plan.driver_options["operations"] = []
    with pytest.raises(ValueError):
        compile_scenario(plan)


@pytest.mark.skipif(not os.getenv("K6_BIN"), reason="Requires local k6 binary")
@pytest.mark.parametrize("mode", ["valid", "wrong", "missing"])
def test_same_session(tmp_path: Path, mode: str) -> None:
    users = count()
    seen = set()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            self.send_response(200)
            if self.path == "/session":
                user = "sample-" + str(next(users))
                self.send_header("Set-Cookie", f"user={user}; Path=/")
            else:
                user = self.headers.get("Cookie", "").removeprefix("user=")
                seen.add(user)
                if mode == "wrong":
                    user = "different"
            data = {"ok": "ready"}
            if mode != "missing" or self.path == "/session":
                data["customerId"] = user
            body = json.dumps(data).encode()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            scenario = flow(server.server_port)
            scenario.driver_options.update(min_workflows=2, min_participating_vus=2)
            script = tmp_path / "flow.js"
            script.write_text(compile_scenario(scenario))
            points = tmp_path / "points.json"
            subprocess.run(
                [os.environ["K6_BIN"], "run", "--quiet", "--out", f"json={points}", str(script)],
                cwd=tmp_path,
                timeout=30,
                capture_output=True,
                env={**os.environ, "K6_NO_USAGE_REPORT": "true"},
                check=True,
            )
        finally:
            server.shutdown()
            thread.join()
    assert len(seen) >= 2 and "" not in seen
    metrics = parse_points(points, run_id="local", scenario=scenario).metrics
    assert metrics["workflow_participating_vus.count"] == 2
    assert metrics["workflow_completed.count"] >= 2
    assert metrics["http_req_failed.rate"] == 0
    assert metrics["workflow_failed.rate"] == int(mode != "valid")
    assert metrics["operation_orders.session_failed"] == (
        0 if mode == "valid" else metrics["operation_orders.count"]
    )
    assert metrics["operation_orders.p95"] >= 0
    assert "sample-" not in points.read_text(encoding="utf8")


@pytest.mark.parametrize("bad", [0, -1, 3, True, 1.5, "2"])
def test_invalid_participation_requirement(bad: object) -> None:
    plan = flow(8000)
    plan.driver_options["min_participating_vus"] = bad
    with pytest.raises(ValueError):
        compile_scenario(plan)


def test_legacy_session_script_keeps_original_metrics() -> None:
    script = compile_scenario(flow(8000))
    assert "testos_vu" not in script
    assert '"vus": 2' in script and '"startVUs"' not in script
