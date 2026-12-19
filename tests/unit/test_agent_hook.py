import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from testos_cli.agent_commands import trial
from testos_cli.agent_hook import FILES, configure, disconnect, execute, read, state_dir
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


@pytest.mark.parametrize("agent", ["codex", "workbuddy"])
def test_pinned_model_feedback(tmp_path: Path, agent: str) -> None:
    from testos_cli.model_lab import fixture

    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    rule, versions, _ = fixture("refund")
    path = root / "candidate.json"
    path.write_text(json.dumps(versions["late_dispatch"]))
    pinned = state_dir(root)
    pinned.mkdir()
    contract = pinned / "expected.json"
    contract.write_text(json.dumps(rule))
    configure(root, [agent], path.name, contract, True, True)
    assert "4 actions" in invoke(root, agent)["reason"]
    first = read(pinned / "latest.json")
    assert first["evidence"]["path"] == ["pay", "cancel", "refund", "deliver"]
    assert invoke(root, agent) == {}
    path.write_text(json.dumps(rule))
    assert invoke(root, agent, True) == {}
    fixed = read(pinned / "latest.json")
    assert first["policy"] == fixed["policy"] and fixed["gate"] == "PASS"
    assert "BLOCK" in (pinned / "report.html").read_text(encoding="utf8")
    result = CliRunner().invoke(
        app, ["accept", str(root), "--requirement", "状态模型一致性"], input="y\n"
    )
    assert result.exit_code == 0, result.output
    disconnect(root)
    assert not (pinned / "policy.json").exists()


def status_for(root: Path) -> dict[str, Any]:
    status = CliRunner().invoke(app, ["agent-status", str(root)])
    assert status.exit_code == 0, status.output
    return json.loads(status.stdout)


@pytest.mark.parametrize("agent", ["codex", "workbuddy"])
def test_failure_chain_and_freshness(tmp_path: Path, agent: str) -> None:
    root = tmp_path / "fresh"
    trial(root, agent)
    state = state_dir(root)
    initial = status_for(root)
    assert initial["status"] == "CURRENT" and not initial["events"]
    assert initial["last"]["agent"] == "manual"
    assert not invoke(root, agent)
    assert status_for(root)["events"] == {agent: "DUPLICATE"}
    src = root / "checkout.py"
    src.write_text("def eligible(n): return n >= 10000\n")
    stale = status_for(root)
    assert stale["status"] == "STALE" and stale["current_gate"] is None
    reply = invoke(root, agent)
    failed = status_for(root)
    assert failed["current_gate"] == "BLOCK" and failed["feedback_requested"]
    first = failed["check_id"]
    assert first == failed["failure_id"] and first in reply["reason"]
    original = next((state / "history").glob(f"*-{first}.json"))
    before = original.read_bytes()
    src.write_text("def eligible(n): return n >= 9999\n")
    # Some clients omit stop_hook_active on a retry.
    assert invoke(root, agent) == {}
    assert status_for(root)["failure_id"] == first
    src.write_text("def eligible(n): return n > 10000\n")
    assert not invoke(root, agent, True)
    passed = status_for(root)
    assert passed["current_gate"] == "PASS" and passed["failure_id"] == first
    assert passed["policy"] == failed["policy"]
    assert passed["snapshot"] != failed["snapshot"]
    assert passed["check_id"] != first and original.read_bytes() == before
    assert not invoke(root, agent)
    assert len(list((state / "history").glob("*.json"))) == 4
    # A missing original must invalidate the chain without deleting the recheck.
    original.rename(original.with_suffix(".hidden"))
    assert status_for(root)["current_gate"] is None
    original.with_suffix(".hidden").rename(original)
    src.write_text("def eligible(n): return n >= 10000\n")
    assert status_for(root)["current_gate"] is None
    assert invoke(root, agent)["reason"]
    assert status_for(root)["failure_id"] != first
    disconnect(root)
    assert status_for(root)["status"] == "DISCONNECTED"
    configure(root, [agent], "checkout.py", state / "acceptance.json", True, True)
    assert status_for(root)["status"] == "STALE"
    assert status_for(root)["policy"] != passed["policy"]
    with pytest.raises(ValueError, match="connection changed"):
        execute(root, agent, passed["policy"])
    config = root / FILES[agent]
    data = read(config)
    data["hooks"]["Stop"][0]["hooks"][0]["type"] = "disabled"
    config.write_text(json.dumps(data))
    assert status_for(root)["status"] == "CONFIG_CHANGED"
    assert original.read_bytes() == before


def test_missing_history_and_running_check(tmp_path: Path) -> None:
    root = tmp_path / "trial"
    trial(root, "codex")
    state = state_dir(root)
    lock = state / "running"
    lock.mkdir()
    assert status_for(root)["status"] == "RUNNING"
    lock.rmdir()
    next((state / "history").glob("*.json")).unlink()
    assert status_for(root)["status"] == "UNAVAILABLE"
    assert invoke(root, "codex").get("decision") == "block"
    assert status_for(root)["current_gate"] == "BLOCK"


def test_git_ignored_pinned_source(tmp_path: Path) -> None:
    root = tmp_path / "ignored"
    trial(root, "codex")
    subprocess.run(["git", "-C", str(root), "rm", "--cached", "checkout.py"], check=True)
    with (root / ".git/info/exclude").open("a") as f:
        f.write("/checkout.py\n")
    src = root / "checkout.py"
    src.write_text("def eligible(n): return n > 10000\n")
    assert not invoke(root, "codex")
    assert status_for(root)["current_gate"] == "PASS"
    src.write_text("def eligible(n): return n > 10000  # changed\n")
    assert status_for(root)["status"] == "STALE"
    src.write_text("def eligible(n): return n >= 10000\n")
    assert invoke(root, "codex")["decision"] == "block"


def test_workbuddy_desktop_probe(tmp_path: Path) -> None:
    root = tmp_path / "desktop probe"
    trial(root, "workbuddy", workbuddy_desktop=True)
    config = root / ".workbuddy/settings.local.json"
    assert not (root / FILES["workbuddy"]).exists()
    assert status_for(root)["current_gate"] == "BLOCK"
    assert not status_for(root)["events"]
    (root / "checkout.py").write_text("def eligible(total_fen): return total_fen >= 10000\n")
    assert status_for(root)["status"] == "STALE"
    handler = read(config)["hooks"]["Stop"][0]["hooks"][0]
    result = subprocess.run(
        handler["command"] if os.name == "nt" else shlex.split(handler["command"]),
        cwd=root,
        input=json.dumps({"hook_event_name": "Stop", "cwd": str(root)}),
        text=True,
        capture_output=True,
        check=True,
    )
    assert "10000" in json.loads(result.stdout)["reason"]
    assert status_for(root)["events"] == {"workbuddy": "CHECKED"}
    disconnect(root)
    assert read(config) == {}
    assert status_for(root)["status"] == "DISCONNECTED"


def test_desktop_edit_feedback_and_recheck(tmp_path: Path) -> None:
    root = tmp_path / "edit"
    trial(root, "workbuddy", workbuddy_desktop=True)
    cfg = root / ".workbuddy/settings.local.json"
    data = read(cfg)
    handler = data["hooks"]["PostToolUse"][0]["hooks"][0]
    other = {"matcher": "Read", "hooks": []}
    data["hooks"]["PostToolUse"].append(other)
    cfg.write_text(json.dumps(data))
    src = root / "checkout.py"

    def send(tool="Edit", event="PostToolUse", ok=True):
        proc = subprocess.run(
            handler["command"] if os.name == "nt" else shlex.split(handler["command"]),
            cwd=root,
            input=json.dumps(
                {
                    "hook_event_name": event,
                    "cwd": str(root),
                    "tool_name": tool,
                    "tool_input": {"content": "PRIVATE_CONTENT"},
                    "tool_response": "PRIVATE_RESULT",
                }
            ),
            text=True,
            capture_output=True,
        )
        assert proc.returncode == (0 if ok else 1), proc.stderr
        assert "PRIVATE" not in proc.stdout + proc.stderr
        return json.loads(proc.stdout) if ok else {}

    src.write_text("def eligible(total_fen): return total_fen >= 10000\n")
    send("Read", ok=False)
    assert status_for(root)["status"] == "STALE"
    first = send()
    assert list(first) == ["hookSpecificOutput"]
    out = first["hookSpecificOutput"]
    assert out["hookEventName"] == "PostToolUse" and "10000" in out["additionalContext"]
    failed = status_for(root)
    assert failed["checked_at_event"] == "PostToolUse" and failed["feedback_requested"]
    assert not failed["last"]["continuation_requested"]
    original = failed["check_id"]
    assert original in out["additionalContext"]
    assert not send(event="Stop")
    assert not send()
    src.write_text("def eligible(total_fen): return total_fen >= 9999\n")
    assert not send("MultiEdit")
    src.write_text("def eligible(total_fen): return total_fen > 10000\n")
    context = send("Write")["hookSpecificOutput"]["additionalContext"]
    assert original in context and "PASS" in context
    assert not send(event="Stop")
    fixed = status_for(root)
    assert fixed["current_gate"] == "PASS" and fixed["failure_id"] == original
    assert fixed["policy"] == failed["policy"] and fixed["check_id"] in context
    assert "PRIVATE" not in json.dumps(fixed)
    assert len(list((state_dir(root) / "history").glob("*.json"))) == 4
    disconnect(root)
    assert read(cfg) == {"hooks": {"PostToolUse": [other]}}
    send(ok=False)


def test_desktop_preview_and_legacy_stop(tmp_path: Path) -> None:
    root = tmp_path / "preview"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    preview = CliRunner().invoke(
        app, ["connect", str(root), "--agent", "workbuddy", "--workbuddy-desktop", "--feedback"]
    )
    assert preview.exit_code == 0, preview.output
    assert json.loads(preview.stdout)["events"]["workbuddy"] == ["Stop", "PostToolUse"]
    assert not (root / ".workbuddy").exists()
    configure(root, ["workbuddy"], None, None, True, False, workbuddy_desktop=True)
    cfg = root / ".workbuddy/settings.local.json"
    assert list(read(cfg)["hooks"]) == ["Stop"]
    with pytest.raises(ValueError, match="connection changed"):
        execute(root, "workbuddy", status_for(root)["policy"], post_edit=True)
    disconnect(root)
