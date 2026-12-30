import json
from pathlib import Path

import pytest
from testos_cli import connection, link_check
from testos_cli.main import app
from typer.testing import CliRunner


def test_preflight_lists_tools_without_claiming_approval(tmp_path):
    pytest.importorskip("mcp")
    root = tmp_path / "private folder"
    connection.start(root, None)
    link = connection.operator(root)
    approval = connection.publish(link, None, False, None, False)
    connection.publish(link, None, False, approval["approval_digest"], False)
    files = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    result = CliRunner().invoke(app, ["check-connection", "--connection", str(root)])
    assert result.exit_code == 0, (result.output, result.exception)
    info = json.loads(result.stdout)
    assert info["status"] == "READY" and info["tool_count"] >= 4
    assert info["execution"] == info["client_session"] == "NOT_RUN"
    assert info["profiles"] == dict.fromkeys(connection.CLIENTS, True)
    assert files == {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    assert link.result()["state"] == "AVAILABLE"
    assert str(root) not in result.stdout


@pytest.mark.parametrize("client", list(connection.CLIENTS))
def test_modified_profile_never_starts(tmp_path, monkeypatch, client):
    root = tmp_path / "link"
    connection.start(root, None)
    (root / connection.CLIENTS[client]).write_text('{"command":"untrusted"}')
    monkeypatch.setattr(link_check, "probe", lambda **kwargs: pytest.fail("must not run"))
    result = link_check.diagnose(connection.operator(root), root)
    assert result["status"] == "PROFILE_MISMATCH"
    assert not result["profiles"][client]
    assert result["handshake"] == "NOT_RUN"


def test_handoff_checks_exact_tools_and_rejects_stale_role(tmp_path, monkeypatch):
    from testos_cli import agent_relay

    root = tmp_path / "private"
    home = tmp_path / "custom evidence"
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(home))
    monkeypatch.setenv("TESTOS_PRIVATE_SENTINEL", "not-for-clients")
    connection.start(root, None)
    link = connection.operator(root)
    info = agent_relay.advance(link)
    profile = json.loads((Path(info["profiles"]) / "workbuddy.json").read_text("utf8"))
    assert profile["mcpServers"]["testos"]["env"] == {"TESTOS_PROJECT_HOME": str(home.resolve())}
    assert (
        "env" not in json.loads((root / "workbuddy.json").read_text("utf8"))["mcpServers"]["testos"]
    )
    args = [
        "check-connection",
        "--connection",
        str(root),
        "--role",
        "planner",
        "--profiles",
        info["profiles"],
    ]
    check = CliRunner().invoke(app, args)
    assert check.exit_code == 0, check.output
    assert json.loads(check.output)["tool_count"] == 4
    monkeypatch.delenv("TESTOS_PROJECT_HOME")
    stale = CliRunner().invoke(app, args)
    assert json.loads(stale.output)["status"] == "PROFILE_MISMATCH"
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(home))

    async def excessive(**kwargs):
        return link_check.REQUIRED

    monkeypatch.setattr(link_check, "probe", excessive)
    check = CliRunner().invoke(app, args)
    assert check.exit_code == 1 and json.loads(check.output)["status"] == "EXTRA_TOOLS"
    preview = connection.publish(link, None, False, None, False)
    connection.publish(link, None, False, preview["approval_digest"], False)
    monkeypatch.setattr(link_check, "probe", lambda **kwargs: pytest.fail("stale profile"))
    check = CliRunner().invoke(app, args)
    assert check.exit_code == 1 and json.loads(check.output)["status"] == "PROFILE_MISMATCH"
    assert link.result()["state"] == "AVAILABLE"


def test_incomplete_handshake_and_bad_client(tmp_path, monkeypatch):
    root = tmp_path / "link"
    connection.start(root, None)
    link = connection.operator(root)

    async def incomplete(**kwargs):
        return {"inspect_project"}

    async def unavailable(**kwargs):
        raise TimeoutError()

    monkeypatch.setattr(link_check, "probe", incomplete)
    assert link_check.diagnose(link, root, "codex")["status"] == "TOOLS_MISSING"
    monkeypatch.setattr(link_check, "probe", unavailable)
    assert link_check.diagnose(link, root, "openclaw")["status"] == "START_FAILED"
    assert CliRunner().invoke(app, ["check-connection", "--client", "unknown"]).exit_code == 2


def test_wizard_guides_new_project_without_authorizing(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    root = tmp_path / "private"
    args = ["setup", "--wizard", "--project", str(project), "--connection", str(root), "--client"]
    assert CliRunner().invoke(app, [*args, "unknown"]).exit_code == 2
    assert not root.exists()

    async def healthy(**kwargs):
        return link_check.REQUIRED

    monkeypatch.setattr(link_check, "probe", healthy)
    for name in connection.CLIENTS:
        outcome = CliRunner().invoke(app, [*args, name])
        assert outcome.exit_code == 0, (outcome.output, outcome.exception)
        assert connection.CLIENTS[name] in outcome.stdout
        assert "propose_test_plan" in outcome.stdout
    assert not (root / "active.json").exists()
    assert not list(project.iterdir())
