import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import pytest
from rich.text import Text
from testos_cli.main import app
from testos_contracts import Artifact
from testos_evidence import FileSystemEvidenceStore
from testos_gui.inspection import local_origin
from typer.testing import CliRunner

browser = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires installed Chromium"
)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org",
        "http://localhost:8080",
        "http://127.0.0.1@elsewhere.invalid",
        "http://user@127.0.0.1/",
        "http://127.0.0.1:0/",
        "http://127.0.0.1/?key=x",
        "file:///tmp/",
    ],
)
def test_invalid_target(url: str) -> None:
    with pytest.raises(ValueError):
        local_origin(url)


def test_explicit_local_consent() -> None:
    result = CliRunner().invoke(app, ["ui-inspect", "http://127.0.0.1:9090/"])
    assert result.exit_code == 2
    assert "--allow-local-execution" in Text.from_ansi(result.output).plain


def inspect(root: Path, expected: int, *args: str) -> dict[str, Any]:
    result = CliRunner().invoke(app, ["ui-inspect", *args, "--evidence-dir", str(root)])
    assert result.exit_code == expected, (result.output, result.exception)
    (folder,) = root.glob("ui-*")
    store = FileSystemEvidenceStore(root)
    manifest = json.loads((folder / "manifest.json").read_text())
    assert len(manifest["artifacts"]) == 2
    for artifact in manifest["artifacts"]:
        assert store.verify(Artifact.model_validate(artifact))
    for path in folder.iterdir():
        assert b"PRIVATE_MARKER" not in path.read_bytes()
    data: dict[str, Any] = json.loads((folder / "inspection.json").read_text())
    assert data["assertions_verified"] == data["actions_executed"] == 0
    return data


@browser
def test_sample(tmp_path: Path) -> None:
    data = inspect(tmp_path, 1, "--sample")
    assert data["counts"]["page_error"] == data["counts"]["http_error"] == 1
    assert data["counts"]["console_error"] >= 1
    assert data["metrics"]["broken_images"] == 1
    assert data["metrics"]["overflow_px"] > 0
    assert data["status"] == "REVIEW"


@browser
def test_control(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "testos_gui.inspection.SAMPLE_HTML",
        "<!doctype html><input value=PRIVATE_MARKER><button>Save</button>",
    )
    clean = inspect(tmp_path, 0, "--sample")
    assert clean["counts"] == {} and clean["metrics"]["controls"] == 2


@browser
def test_real_site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:
            seen.append("POST")
            self.send_error(400)

        def do_GET(self) -> None:
            seen.append(self.path)
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/never")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path == "/drop":
                self.close_connection = True
                return
            html = {
                "/": """<img src="/redirect"><img src="http://127.0.0.1:1/never">
                <script>fetch('/never',{method:'POST'}).catch(()=>{})</script>""",
                "/error": """<button style="position:absolute;left:20px;top:20px">Save</button>
                <div style="position:absolute;inset:0;background:white"></div>
                <script>console.error('PRIVATE_MARKER')</script><img src="/drop">
                <img src="http://127.0.0.1:1/never">""",
                "/budget": "<img src='/never'>",
            }.get(self.path, "")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(("<!doctype html>" + html).encode())))
            self.end_headers()
            self.wfile.write(("<!doctype html>" + html).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    flag = "--allow-local-execution"
    try:
        restricted = inspect(tmp_path / "restricted", 2, base, flag)
        assert restricted["counts"]["blocked_method"] >= 1
        assert restricted["counts"]["blocked_origin"] >= 1
        assert restricted["counts"]["blocked_redirect"] == 1
        error = inspect(tmp_path / "bad", 2, base + "/error", flag)
        assert "blocked_origin" in error["gaps"]
        assert error["counts"]["transport_error"] == 1
        assert error["metrics"]["covered_centers"] == 1
        monkeypatch.setattr("testos_gui.inspection.REQUEST_LIMIT", 1)
        limited = inspect(tmp_path / "budget", 2, base + "/budget", flag)
        assert "over_budget" in limited["gaps"]
        assert "POST" not in seen and "/never" not in seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
