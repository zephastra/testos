import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from testos_cli import start
from testos_cli.agent_hook import configure, state_dir
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.fixture
def project(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "test_example.py").write_text("def test_ok(): assert True")
    (tmp_path / "package.json").write_text('{"dependencies":{"next":"15"}}')
    return tmp_path


def test_open_no_execution(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(project, ["codex"], None, None, True, True)
    monkeypatch.setattr(start, "run_suite", lambda *_: pytest.fail("must not execute"))
    result = CliRunner().invoke(app, ["start", str(project)], input="1\nn\n2\nn\n0\n")
    assert result.exit_code == 0, result.output
    assert "Next.js" in result.output and "尚未确认自动触发" in result.output
    assert not (state_dir(project) / "local.html").exists()


def test_real_execution(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    runner = CliRunner()
    result = runner.invoke(app, ["start", str(project)], input="1\ny\n0\n")
    assert result.exit_code == 0 and "1 passed" in result.output, result.output
    (project / "test_example.py").write_text("def test_bad(): assert False")
    result = runner.invoke(app, ["start", str(project), "--run"])
    assert result.exit_code == 1 and "1 failed" in result.output
    report = state_dir(project) / "local.html"
    data = report.read_text(encoding="utf8")
    assert "1 passed" in data and "1 failed" in data
    opened = []
    monkeypatch.setattr(start.webbrowser, "open", opened.append)
    runner.invoke(app, ["start", str(project)], input="4\n0\n")
    assert opened == [report.as_uri()]


def test_stale_run(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(root: Path, suite: str) -> tuple[int, str]:
        (root / "other.py").write_text("pass")
        return 0, "1 passed"

    monkeypatch.setattr(start, "run_suite", edit)
    result = CliRunner().invoke(app, ["start", str(project), "--run"])
    assert result.exit_code == 2 and "代码已改变" in result.output


def test_auto_once_per_snapshot(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    ticks = []

    def delay(_: int) -> None:
        ticks.append(1)
        if len(ticks) == 3:
            (project / "file.py").write_text("pass")
        if len(ticks) == 6:
            raise KeyboardInterrupt

    def record(root: Path, suite: str) -> tuple[int, str]:
        calls.append(suite)
        return 0, "1 passed"

    # Keep subprocess polling on the real clock, especially on POSIX.
    clock = Mock(wraps=start.time)
    clock.sleep.side_effect = delay
    monkeypatch.setattr(start, "time", clock)
    monkeypatch.setattr(start, "run_suite", record)
    result = CliRunner().invoke(app, ["start", str(project)], input="2\ny\n0\n")
    assert result.exit_code == 0, result.output
    assert calls == ["pytest", "pytest"]
