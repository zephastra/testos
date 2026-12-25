import json
from pathlib import Path

import pytest
from testos_cli import client_link, connection
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.mark.parametrize("client", connection.CLIENTS)
def test_preview_and_switch(tmp_path: Path, client: str) -> None:
    config = tmp_path / connection.CLIENTS[client]
    initial = b'name="unchanged"\n# test\n' if client == "codex" else b'{"name":"unchanged"}'
    config.write_bytes(initial)
    for index in range(2):
        project = tmp_path / str(index)
        project.mkdir()
        link = tmp_path / f"link-{index}"
        cmd = [
            "link-client",
            str(project),
            "--config",
            str(config),
            "--client",
            client,
            "--connection",
            str(link),
        ]
        runner = CliRunner()
        before = config.read_bytes()
        assert runner.invoke(app, cmd).exit_code == 0
        assert config.read_bytes() == before and not link.exists()
        import subprocess
        import sys

        report = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "testos_cli.main", *cmd, "--apply"],
            capture_output=True,
        )
        assert report.returncode == 0, report
        out = json.loads(report.stdout)
        assert out["handshake"] == "OK" and out["status"] == "UPDATED"
        data, servers = client_link.load(config.read_bytes(), client)
        assert data["name"] == "unchanged"
        assert str(link) in servers["testos"]["args"]
        if client == "codex":
            assert "# test" in config.read_text()
        assert not connection.operator(link).active()
    old = config.read_bytes().replace(b"link-1", b"custom")
    config.write_bytes(old)
    assert client_link.merge(config, client, {}, True) == "CONFLICT"
    assert config.read_bytes() == old


def test_project_connection_preview_and_review(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    root = tmp_path / "source"
    root.mkdir()
    (root / "subject.py").write_text("def ready(x): return x >= 4\n")
    link = connection.project_link(root)
    connection.start(link, root)
    runner = CliRunner()
    profile = runner.invoke(app, ["project-profile", "--project", str(root), "--details"])
    assert profile.exit_code == 0, profile.output
    assert json.loads(profile.output)["guide"]["local_targets"][0]["inputs"][:3] == [[3], [4], [5]]
    with pytest.raises(ValueError):
        connection.selected(link, root)
    out = runner.invoke(app, ["review-next", "--project", str(root)])
    assert out.exit_code != 0 and not connection.operator(link).active()
    assert not (link / "active.json").exists()


def test_existing_config_conflict_never_updates(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    config = tmp_path / "servers.json"
    for value in (
        b'{"mcpServers":{"testos":{"command":"another"}}}',
        b'{"a":1,"a":2}',
        b'{"mcpServers":[]}',
        b"{",
    ):
        config.write_bytes(value)
        link = tmp_path / "link"
        result = CliRunner().invoke(
            app,
            [
                "link-client",
                str(project),
                "--client",
                "workbuddy",
                "--config",
                str(config),
                "--connection",
                str(link),
                "--apply",
            ],
        )
        assert result.exit_code == 1
        assert config.read_bytes() == value and not link.exists()
        assert "another" not in result.output
