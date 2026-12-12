"""Independent acceptance must not depend on a coding client's Stop event."""

from pathlib import Path

import pytest
from testos_cli import start
from testos_cli.agent_commands import trial
from testos_cli.agent_hook import read, state_dir, write
from testos_cli.main import app
from typer.testing import CliRunner


def test_suite_passes_but_checkout_breaks_business_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "checkout"
    trial(root, "both")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    (root / "test_checkout.py").write_text(
        "from checkout import eligible\n"
        "def test_only_obvious_amounts():\n"
        "    assert not eligible(5000) and eligible(15000)\n"
    )
    args = ["start", str(root), "--run"]
    runner = CliRunner()
    failed = runner.invoke(app, args)
    assert failed.exit_code == 1, failed.output
    assert "综合验收 失败" in failed.output
    assert "1 passed" in failed.output and "10000" in failed.output
    state = state_dir(root)
    before = read(next((state / "local-runs").glob("*.json")))
    assert before["acceptance"]["gate"] == "BLOCK"
    assert before["acceptance"]["evidence"]["counterexamples"][0]["input"] == 10000
    (root / "checkout.py").write_text("def eligible(n): return n > 10000\n")
    repaired = runner.invoke(app, args)
    assert repaired.exit_code == 0, repaired.output
    after = read(sorted((state / "local-runs").glob("*.json"))[-1])
    assert after["acceptance"]["gate"] == "PASS"
    assert before["acceptance"]["digest"] == after["acceptance"]["digest"]
    assert before["snapshot"] != after["snapshot"]
    report = (state / "local.html").read_text(encoding="utf8")
    assert "10000" in report and "BLOCK" in report and "PASS" in report
    assert read(state / "latest.json")["agent"] == "manual"


def test_no_suite_can_check_explicit_rule(tmp_path: Path) -> None:
    root = tmp_path / "store"
    trial(root, "codex")
    args = ["start", str(root), "--run"]
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 1
    (root / "checkout.py").write_text("def eligible(n): return n > 10000\n")
    assert runner.invoke(app, args).exit_code == 0
    policy = state_dir(root) / "policy.json"
    write(policy, policy.read_text().replace('">"', '">="'))
    assert runner.invoke(app, args).exit_code == 2


def test_rule_change_during_suite_invalidates_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "shop"
    trial(root, "codex")
    (root / "checkout.py").write_text("def eligible(n): return n > 10000\n")
    (root / "test_ok.py").write_text("def test_pass(): pass")

    def mutate(_root: Path, _suite: str) -> tuple[int, str]:
        path = state_dir(root) / "policy.json"
        write(path, path.read_text().replace('">"', '">="'))
        return 0, "1 passed"

    monkeypatch.setattr(start, "run_suite", mutate)
    result = CliRunner().invoke(app, ["start", str(root), "--run"])
    assert result.exit_code == 2
    assert "INCONCLUSIVE" in result.output
