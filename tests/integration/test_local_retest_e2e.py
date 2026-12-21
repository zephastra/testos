"""Run the synthetic stdio workflow without launching Codex or using model credentials."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from testos_cli.local_retest import read
from testos_cli.local_verification import summary
from testos_cli.main import app
from testos_cli.project_history import home
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1"
    or os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1"
    or not os.getenv("K6_BIN")
    or not os.getenv("PLAYWRIGHT_BROWSERS_PATH"),
    reason="requires local Chromium and k6 integration flags",
)


def test_retest_round_trip(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    script = Path(__file__).resolve().parents[2] / "scripts" / "check-local-agent.py"
    folder = tmp_path / "trial"
    command = [sys.executable, "-I", "-B", str(script), str(folder)]
    subprocess.run(command, timeout=120, check=True)
    status = json.loads(subprocess.check_output([*command, "--recheck"], timeout=20))
    assert status["client_events"] == "OFFLINE" and status["scope"] == "BLOCK_TO_PASS"
    assert not (folder / "started.json").exists()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(folder / "history"))
    root = folder / "project"
    cli = CliRunner()
    config = read(folder / "trial.json")
    pin = config["failure"]
    args = [pin["id"], "--sha", pin["sha"], "--project", str(root)]
    # An approved attempt cannot be replayed by switching from MCP to the CLI.
    retry = cli.invoke(app, ["retest-local", *args, "--grant", config["grant"]])
    assert retry.exit_code == 2 and json.loads(retry.output)["gate"] == "INCONCLUSIVE"
    original = read(folder / "result.json")["original"]
    fixed = read(folder / "result.json")["retest"]
    assert summary(root, fixed["id"], fixed["sha"])["original_sha"] == pin["sha"]
    assert original["steps"] == fixed["steps"] == dict(ui="OBSERVED", api="PASS", load="PASS")
    assert original["gate"] == "BLOCK" and fixed["gate"] == "PASS"
    assert original["plan"] == fixed["plan"]
    assert cli.invoke(app, ["approve-retest", *args, "--approve", "0" * 64]).exit_code == 2
    poll = ["retest-status", *args, "--grant", config["grant"]]
    for _ in range(2):
        recovered = cli.invoke(app, poll)
        assert recovered.exit_code == 0
        assert config["grant"] not in recovered.output and str(root) not in recovered.output
        reply = json.loads(recovered.output)
        assert reply["state"] == "COMPLETED" and reply["id"] == fixed["id"]
    grant_folder = home(root) / "retests" / config["grant"]
    claim = grant_folder / "claimed.json"
    receipt = grant_folder / (read(claim)["invocation"] + ".json")
    for file, section, field in (
        (receipt, "result", "gate"),
        (receipt, "record", "result_digest"),
        (receipt, "audit", "action"),
        (claim, "approval", "approval_id"),
    ):
        payload = file.read_bytes()
        try:
            invalid = read(file)
            invalid[section][field] = "a" * 64
            file.write_text(json.dumps(invalid))
            damaged = cli.invoke(app, poll)
            assert damaged.exit_code == 2 and json.loads(damaged.output)["state"] == "UNVERIFIED"
        finally:
            file.write_bytes(payload)
    # Only damage a disposable copy. The child record alone cannot prove a fix.
    base = home(root) / "verification" / pin["id"]
    parent = base / "report.json"
    screenshot = next((base / read(parent)["ui"]["id"]).glob("*.png"))
    for file in (parent, screenshot):
        payload = file.read_bytes()
        try:
            file.write_bytes(b"invalid")
            with pytest.raises(ValueError):
                summary(root, fixed["id"], fixed["sha"])
            assert cli.invoke(app, ["approve-retest", *args]).exit_code == 2
            assert cli.invoke(app, poll).exit_code == 2
        finally:
            file.write_bytes(payload)
    assert summary(root, fixed["id"], fixed["sha"])["gate"] == "PASS"
