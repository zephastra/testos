import json
import xml.etree.ElementTree as ET

import pytest
from testos_cli.integrations import IntegrationClient
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.mark.parametrize("gate,expected", [("PASS", 0), ("BLOCK", 1), ("INCONCLUSIVE", 2)])
def test_ci_gate_controls_exit_and_exports_evidence(monkeypatch, tmp_path, gate, expected):
    class Client:
        def submit(self, *args):
            return {"run": {"id": "run-a"}}

        def result(self, *args):
            return {
                "report": {"run": {"execution_status": "COMPLETED"}},
                "comparison": {"gate": gate, "warnings": []},
            }

    monkeypatch.setattr("testos_cli.integrations.IntegrationClient", Client)
    output = tmp_path / "results"
    result = CliRunner().invoke(
        app,
        [
            "ci",
            "reg-a",
            "--request-id",
            "stable-request-0123456789",
            "--build-ref",
            "version-a",
            "--confirm-data-effects",
            "--output-dir",
            str(output),
        ],
    )
    assert result.exit_code == expected, result.output
    assert json.loads((output / "result.json").read_text())["comparison"]["gate"] == gate
    assert json.loads((output / "submission.json").read_text())["run"]["id"] == "run-a"
    suite = ET.parse(output / "junit.xml").getroot()
    assert suite.get("failures") == ("1" if gate == "BLOCK" else "0")
    assert suite.get("errors") == ("1" if gate == "INCONCLUSIVE" else "0")


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.example",
        "https://user:pass@example.test",
        "https://example.test?token=secret",
        "file:///tmp/api",
    ],
)
def test_machine_client_rejects_unsafe_endpoints(url):
    with pytest.raises(ValueError):
        IntegrationClient(url, "scoped-token")
