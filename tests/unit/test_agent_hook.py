import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from testos_cli.agent_commands import trial
from testos_cli.agent_hook import FILES, configure, disconnect, read, state_dir
from testos_cli.main import app
from typer.testing import CliRunner


def invoke(root: Path, agent: str, active: bool = False) -> dict[str, Any]:
    handler = read(root / FILES[agent])["hooks"]["Stop"][-1]["hooks"][0]
    assert handler["command"].endswith(agent + " " + handler["command"].split()[-1])
    result = subprocess.run(
        handler["command"] if os.name == "nt" else shlex.split(handler["command"]),
        cwd=root,
        capture_output=True,
        text=True,
        input=json.dumps({"hook_event_name": "Stop", "cwd": str(root), "stop_hook_active": active}),
    )
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("agent", ["codex", "workbuddy"])
def test_stop_adapter(tmp_path: Path, agent: str) -> None:
    root = tmp_path / "order shop"
    report = trial(root, agent)
    assert "BLOCK" in report.read_text(encoding="utf8")
    history = state_dir(root) / "history"
    assert invoke(root, agent) == {}
    assert len(list(history.glob("*.json"))) == 1
    memory = root / ".workbuddy" / "memory"
    memory.mkdir(parents=True)
    (memory / "notes.md").write_text("private agent note")
    assert invoke(root, agent) == {}
    assert len(list(history.glob("*.json"))) == 1
    source = root / "checkout.py"
    source.write_text("def eligible(n): return n >= 10000\n")
    failed = invoke(root, agent)
    assert "10000" in failed["reason"]
    if agent == "codex":
        assert failed["decision"] == "block"
    else:
        assert failed["continue"] is False
    assert invoke(root, agent) == {}
    source.write_text("def eligible(n): return n >= 9000\n")
    assert invoke(root, agent, True) == {}
    assert read(state_dir(root) / "latest.json")["gate"] == "BLOCK"
    source.write_text("def eligible(n): return n > 10000\n")
    assert invoke(root, agent, True) == {}
    assert read(state_dir(root) / "latest.json")["gate"] == "PASS"
    assert len(list(history.glob("*.json"))) == 4
    assert "BLOCK" in report.read_text(encoding="utf8")
    source.unlink()
    assert CliRunner().invoke(app, ["agent-check", str(root)]).exit_code == 2


def test_config_preserves_existing(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    file = tmp_path / FILES["codex"]
    file.parent.mkdir()
    existing = {
        "other": 1,
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "existing"}]}]},
    }
    file.write_text(json.dumps(existing))
    configure(tmp_path, ["codex"], None, None, False, False)
    assert read(file) == existing
    for _ in range(2):
        configure(tmp_path, ["codex"], None, None, True, False)
        assert len(read(file)["hooks"]["Stop"]) == 2
    disconnect(tmp_path)
    assert read(file) == existing


def test_reject_replacing_rules(tmp_path: Path) -> None:
    root = tmp_path / "new"
    trial(root, "codex")
    policy = state_dir(root) / "policy.json"
    data = read(policy)
    data["rule"]["comparison"] = ">="
    policy.write_text(json.dumps(data))
    handler = read(root / FILES["codex"])["hooks"]["Stop"][0]["hooks"][0]
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "testos_cli.agent_hook",
            "codex",
            handler["command"].split()[-1],
        ],
        cwd=root,
        input='{"hook_event_name":"Stop"}',
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert CliRunner().invoke(app, ["agent-check", str(root)]).exit_code == 2
    status = CliRunner().invoke(app, ["agent-status", str(root)])
    assert not json.loads(status.stdout)["connected"]
    assert read(state_dir(root) / "latest.json")["gate"] == "BLOCK"
