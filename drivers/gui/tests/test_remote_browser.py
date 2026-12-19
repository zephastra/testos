import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import pytest
from pydantic import HttpUrl
from testos_contracts import BrowserScenario, ExecutionRequest
from testos_driver_sdk import DriverContext
from testos_gui.plugin import BrowserAdapter
from testos_worker.evaluation import browser_evaluator

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires real Chromium"
)


@contextmanager
def target() -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Security-Policy", "script-src 'none'")
            html = (
                b"<h1>Hello TestOS</h1>"
                if self.path != "/blocked"
                else b'<img src="http://127.0.0.1:1/unauthorized">'
            )
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize("expected,outcome", [("Hello TestOS", "PASS"), ("wrong", "FAIL")])
def test_remote_browser_observations_are_evaluated_in_kernel(
    tmp_path: Path, expected: str, outcome: str
) -> None:
    with target() as url:
        scenario = BrowserScenario(
            id="browser",
            target="local",
            environment="local",
            authorization="test",
            target_url=HttpUrl(url),
            steps=[
                {
                    "type": "assert",
                    "assertion": {
                        "kind": "text_contains",
                        "locator": {"strategy": "css", "value": "h1"},
                        "text": expected,
                    },
                }
            ],
        )

        def authorize(actual: str) -> None:
            if not actual.startswith(url):
                raise PermissionError("scope")

        context = DriverContext(
            run_id="test",
            workdir=tmp_path,
            deadline=datetime.now(UTC) + timedelta(seconds=20),
            cancel_event=Event(),
            authorize_url=authorize,
        )
        driver = BrowserAdapter()
        driver.prepare(context)
        result = driver.execute(
            context, ExecutionRequest(kind="browser", spec=scenario.model_dump(mode="json"))
        )
        assert result.error is None
        assert browser_evaluator(scenario, result, None).verdict.outcome.value == outcome
        assert result.artifacts
        if outcome == "FAIL":
            failed = next(c for c in result.checks if not c.passed)
            assert failed.details["region"]["width"] > 0
            assert Path(failed.details["screenshot_path"]).is_file()


def test_browser_blocks_out_of_scope_subrequests(tmp_path: Path) -> None:
    with target() as url:
        scenario = BrowserScenario(
            id="blocked",
            target="local",
            environment="local",
            authorization="test",
            target_url=HttpUrl(url + "/blocked"),
            steps=[{"type": "assert", "assertion": {"kind": "url_contains", "text": "blocked"}}],
        )
        denied = []

        def authorize(actual: str) -> None:
            if not actual.startswith(url):
                denied.append(actual)
                raise PermissionError("scope")

        context = DriverContext(
            run_id="test",
            workdir=tmp_path,
            deadline=datetime.now(UTC) + timedelta(seconds=20),
            cancel_event=Event(),
            authorize_url=authorize,
        )
        driver = BrowserAdapter()
        driver.prepare(context)
        result = driver.execute(
            context, ExecutionRequest(kind="browser", spec=scenario.model_dump(mode="json"))
        )
        assert denied == ["http://127.0.0.1:1/unauthorized"]
        assert result.error == "out-of-scope browser request blocked"
