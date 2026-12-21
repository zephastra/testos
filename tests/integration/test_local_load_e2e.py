"""Run a real k6 binary only when explicitly enabled, against our own temporary server."""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from testos_cli.main import app
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(
    not os.getenv("K6_BIN") or os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1",
    reason="requires the real local k6 test flag and K6_BIN",
)


@pytest.mark.parametrize(
    "profile,users,duration,marker,target,expected",
    [
        ("steady", 1, 4, "ready", None, "INCONCLUSIVE"),
        ("step", 3, 5, "ready", 1000, "PASS"),
        ("stress", 3, 5, "ready", 1, "BLOCK"),
        ("spike", 3, 5, "missing", 1000, "BLOCK"),
        ("soak", 1, 32, "ready", None, "INCONCLUSIVE"),
    ],
)
def test_actual_local_load(
    tmp_path, monkeypatch, profile, users, duration, marker, target, expected
):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    monkeypatch.setenv("K6_VUS", "40")
    monkeypatch.setenv("K6_DURATION", "10m")
    monkeypatch.setenv("K6_OUT", "invalid")
    hits = []

    class Endpoint(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            time.sleep(0.025)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ready")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            args = [
                "performance",
                f"http://127.0.0.1:{server.server_port}/catalog",
                "--profile",
                profile,
                "--users",
                str(users),
                "--seconds",
                str(duration),
                "--project",
                str(tmp_path),
                "--contains",
                marker,
            ]
            if target:
                args += ["--p95-ms", str(target)]
            runner = CliRunner()
            preview = runner.invoke(app, args)
            assert preview.exit_code == 0, preview.output
            plan = json.loads(preview.output)
            assert not hits
            changed = runner.invoke(app, [*args, "--contains", "new", "--approve", plan["digest"]])
            assert changed.exit_code == 2 and not hits
            result = runner.invoke(app, [*args, "--approve", plan["digest"]])
            print(profile, result.output)
            report = json.loads(result.output)
            assert report["gate"] == expected and report["validity"] == "VALID"
            assert report["response"] == ("FAIL" if marker == "missing" else "PASS")
            assert report["release"] == "UNDECIDED" and report["plan"] == plan["digest"]
            assert report["performance"] == (
                "NOT_ASSESSED" if target is None else "FAIL" if target == 1 else "PASS"
            )
            assert result.exit_code == {"PASS": 0, "INCONCLUSIVE": 2, "BLOCK": 1}[expected]
            assert report["observations"]["metrics"]["workflow_participating_vus.count"] == users
            assert set(hits) == {"/catalog"} and len(hits) <= (plan["duration_seconds"] + 1) * users
            assert os.environ["K6_OUT"] == "invalid"
            query = [
                "performance-result",
                report["id"],
                "--sha",
                report["sha"],
                "--project",
                str(tmp_path),
            ]
            lookup = runner.invoke(app, query)
            assert lookup.exit_code == result.exit_code
            assert json.loads(lookup.output)["gate"] == report["gate"]
            if profile == "soak":
                timeline = json.loads(lookup.output)["timeline"]
                assert timeline["windows"][0]["requests"] == report["observations"]["request_count"]
                assert timeline["missing_windows"] == 0
                assert timeline["generator"]["samples"] > 0
                # Even an extra newline changes the pinned raw evidence.
                for name in ("generator.json", "points.json"):
                    artifact = Path(report["folder"]) / name
                    payload = artifact.read_bytes()
                    try:
                        artifact.write_bytes(payload + b"\n")
                        assert "invalid or incomparable" in runner.invoke(app, query).output
                    finally:
                        artifact.write_bytes(payload)
            mismatch = runner.invoke(app, [*query, "--sha", "0" * 64])
            assert mismatch.exit_code == 2 and "INCONCLUSIVE" in mismatch.output
        finally:
            server.shutdown()
            worker.join(3)
