"""Opt-in real browser coverage; uses a data URL and no external service."""

import json
import os
from pathlib import Path
from urllib.parse import quote

import pytest
from testos_cli.main import app
from testos_contracts import GuiReport, Outcome
from testos_evidence import FileSystemEvidenceStore
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1",
    reason="set TESTOS_RUN_GUI_INTEGRATION=1 and install Playwright Chromium",
)


@pytest.mark.parametrize("expected,exit_code", [("Hello TestOS", 0), ("wrong result", 1)])
def test_real_browser_cli(tmp_path: Path, expected: str, exit_code: int) -> None:
    html = """<input id="name"><button onclick="document.querySelector('#result').textContent=
      'Hello '+document.querySelector('#name').value">Submit</button><p id="result"></p>"""
    scenario = {
        "id": "browser-integration",
        "target": {"type": "web", "headless": True},
        "steps": [
            {"type": "open", "url": "data:text/html," + quote(html)},
            {"type": "type", "locator": {"strategy": "css", "value": "#name"}, "text": "TestOS"},
            {"type": "click", "locator": {"strategy": "role", "role": "button", "name": "Submit"}},
            {"type": "screenshot", "name": "submitted"},
            {
                "type": "assert",
                "assertion": {
                    "kind": "text_contains",
                    "text": expected,
                    "locator": {"strategy": "css", "value": "#result"},
                },
            },
        ],
    }
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(scenario))
    result = CliRunner().invoke(
        app,
        [
            "gui-run",
            str(path),
            "--allow-local-execution",
            "--evidence-dir",
            str(tmp_path / "evidence"),
        ],
    )
    assert result.exit_code == exit_code, result.output
    report = GuiReport.model_validate_json(result.output)
    assert report.outcome == (Outcome.PASS if exit_code == 0 else Outcome.FAIL)
    assert len(report.steps) == 5
    assert any(a.kind == "screenshot" for a in report.artifacts)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    assert all(store.verify(a) for a in report.artifacts)
