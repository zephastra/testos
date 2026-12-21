"""Run a real k6 ramp against a disposable rate-limited service."""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread

import pytest
from testos_cli.main import app
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1" or not os.getenv("K6_BIN"), reason="requires local k6"
)


def test_approved_series_and_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    hits = []
    lock = Lock()

    class Service(BaseHTTPRequestHandler):
        def do_GET(self):
            with lock:
                now = time.monotonic()
                allowed = sum(h > now - 0.95 for h in hits) < 3
                hits.append(now)
            self.send_response(200 if allowed else 429)
            self.end_headers()
            self.wfile.write(b"ready" if allowed else b"limited")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Service) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            runner = CliRunner()

            def command(*args, code=0):
                result = runner.invoke(app, [*args, "--project", str(tmp_path)])
                assert result.exit_code == code, (result.output, result.exception)
                return result.output

            base = [
                "performance",
                f"http://127.0.0.1:{server.server_port}/probe",
                "--contains",
                "ready",
                "--seconds",
                "5",
                "--p95-ms",
                "2000",
            ]
            soak = [*base, "--profile", "soak", "--segments", "2"]
            draft = json.loads(command(*soak))
            assert draft["measured_seconds"] == 10 and not hits
            command(*soak[:-1], "3", "--approve", draft["digest"], code=2)
            assert not hits
            report = json.loads(command(*soak, "--approve", draft["digest"]))
            assert report["complete"] and report["gate"] == "PASS"
            assert len(report["parts"]) == 2 and len(report["between_runs_seconds"]) == 1
            one, two = report["parts"]
            replay = ["performance-series", "--expected", "2", "--part", one]
            assert json.loads(command(*replay, "--part", two))["measured_seconds"] == 10
            command(*replay, "--part", one, code=2)
            command(*replay, "--part", two[:-1] + "z", code=2)
            assert not json.loads(command(*replay, code=2))["complete"]
            stopped = [("different" if a == "ready" else a) for a in soak]
            digest = json.loads(command(*stopped))["digest"]
            block = json.loads(command(*stopped, "--approve", digest, code=1))
            assert not block["complete"] and block["gate"] == "BLOCK"
            assert len(block["parts"]) == 1 and block["requested"] == 2
            hits.clear()
            stress = [*base, "--profile", "stress", "--users", "5"]
            approved = json.loads(command(*stress))
            failure = json.loads(command(*stress, "--approve", approved["digest"], code=1))
            assert failure["validity"] == "VALID" and failure["gate"] == "BLOCK"
            assert failure["response"] == "FAIL" and failure["release"] == "UNDECIDED"
            assert failure["observations"]["metrics"]["workflow_participating_vus.count"] == 5
        finally:
            server.shutdown()
            thread.join()
