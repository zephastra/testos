import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from testos_cli import local_check
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.fixture
def project(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "test_sample.py").write_text("raise RuntimeError('do not import')")
    (tmp_path / "package.json").write_text("{}")
    return tmp_path


def test_check_uncommitted_without_execution(project: Path) -> None:
    runner = CliRunner()
    initial = runner.invoke(app, ["init", str(project)])
    assert json.loads(initial.output)["detected"] == ["pytest"]
    result = runner.invoke(app, ["check", str(project)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["business_acceptance"] == "NOT_ASSESSED"
    (project / "test_sample.py").write_text("return 1")
    subprocess.run(["git", "-C", str(project), "add", "test_sample.py"], check=True)
    assert runner.invoke(app, ["check", str(project)]).exit_code == 1
    (project / "test_sample.py").write_text("x=1")
    (project / "unknown.ts").write_text("true")
    (project / ".env").write_text("private")
    partial = runner.invoke(app, ["check", str(project)])
    assert partial.exit_code == 2 and "private" not in partial.output
    assert "UNSUPPORTED" in partial.output
    assert runner.invoke(app, ["verify", str(project)]).exit_code == 2


def test_verify_changes(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def run(root: Path, suite: str) -> int:
        assert suite == "pytest"
        (root / "package.json").write_text('{"changed":true}')
        return 0

    monkeypatch.setattr(local_check, "run_tests", run)
    result = CliRunner().invoke(app, ["verify", str(project), "--allow-project-tests"])
    assert result.exit_code == 2
    assert json.loads(result.output)["changed_during_run"]


def test_watch_deduplicates(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = []

    def delay(_: int) -> None:
        ticks.append(1)
        if len(ticks) == 4:
            raise KeyboardInterrupt

    # Keep subprocess polling on the real clock, especially on POSIX.
    clock = Mock(wraps=local_check.time)
    clock.sleep.side_effect = delay
    monkeypatch.setattr(local_check, "time", clock)
    result = CliRunner().invoke(app, ["watch", str(project)])
    assert result.output.count('"snapshot"') == 1
