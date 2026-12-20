import json
import os
import sys

import pytest
from testos_cli import native_project, project_suite
from testos_cli.main import app
from testos_cli.project_center import inspect
from typer.testing import CliRunner


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    root = tmp_path / "subject"
    root.mkdir()
    return root


def test_native_inventory_and_env(sample):
    tests = sample / "tests"
    tests.mkdir()
    (tests / "settings.py").write_text("CONFIG = True")
    (tests / "factory.py").write_text("class Factory: pass")
    (tests / "test_event.py").write_text(
        "from django.test import TestCase\nclass Event(TestCase):\n def test_day(self): pass"
    )
    (tests / "fixtures").mkdir()
    (tests / "fixtures" / "days.json").write_text("[]")
    v = sample / ".venv"
    exe = v / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    exe.parent.mkdir(parents=True)
    (v / "pyvenv.cfg").write_text("")
    exe.write_bytes(b"never run")
    row = inspect(sample)
    assert row["tests"] == ["tests/test_event.py"]
    plan = project_suite.checked_suite(sample, row["suite"]["id"])
    assert plan["runtime"]["python"] == str(exe)
    assert plan["cases"][0]["settings"] == "tests.settings"
    assert "tests/fixtures/days.json" in plan["cases"][0]["files"]
    exe.write_bytes(b"replaced")
    with pytest.raises(ValueError):
        project_suite.execute(sample, row["suite"]["id"])


def test_pytest_diagnostic(sample):
    (sample / "test_math.py").write_text("def test_total():\n assert None + 2 == 2")
    row = inspect(sample, python=sys.executable)
    r, path = project_suite.execute(sample, row["suite"]["id"])
    assert r["gate"] == "INCONCLUSIVE"
    assert "TypeError" in path.read_text(encoding="utf8")
    assert "FileNotFoundError" in native_project.diagnostic(b"FileNotFoundError: PRIVATE")
    assert "PRIVATE" not in native_project.diagnostic(b"ValueError: PRIVATE")
    assert "django" in native_project.diagnostic(b"No module named 'django'")


@pytest.mark.parametrize(
    ("log", "hint"),
    [
        (b"importlib.metadata.PackageNotFoundError: No package metadata was found for PRIVATE",
         "缺少包的安装信息"),
        (b"python.exe: can't open file 'C:/PRIVATE.py': [Errno 2] No such file", "缺少辅助脚本"),
        (b"subprocess.CalledProcessError: Command 'PRIVATE' failed", "子进程运行失败"),
        (b"python: can't open file 'PRIVATE': [Errno 13] Permission denied", "未取得完整执行证据"),
    ],
)
def test_safe_dependency_diagnostics(log, hint):
    result = native_project.diagnostic(log)
    assert hint in result
    assert "PRIVATE" not in result


def test_draft_fallback(sample, monkeypatch):
    from testos_cli.autonomous import relevance

    assert relevance("A user must register", [])[0]
    rule = "A booking must never overlap an existing booking."
    (sample / "README.md").write_text(rule)
    monkeypatch.setattr(
        "testos_cli.project_commands.ask_model",
        lambda text: {
            "result": {"cases": [{"basis": text, "check": "overlap", "expected": "reject"}]}
        },
    )
    result = CliRunner().invoke(app, ["discover-tests", str(sample), "--choice", "1"], input="y\n")
    assert result.exit_code == 2 and "UNCONFIRMED" in result.output, result.output
    draft = next((sample.parent / "records").glob("*/drafts/*.json"))
    assert json.loads(draft.read_text(encoding="utf8"))["examples"][0]["quote"] == rule
    assert not list(sample.glob("*.py"))


def test_skips_not_success(sample):
    (sample / "test_skip.py").write_text(
        "import pytest\ndef test_first(): pass\ndef test_other(): pytest.skip()"
    )
    row = inspect(sample)
    r, _ = project_suite.execute(sample, row["suite"]["id"])
    assert r["gate"] == "INCONCLUSIVE"


def test_collection_failure_is_not_a_business_failure(sample):
    (sample / "test_math.py").write_text(
        "raise Exception('PRIVATE')\ndef test_total(): assert True\n"
    )
    row = inspect(sample, python=sys.executable)
    result, path = project_suite.execute(sample, row["suite"]["id"])
    assert result["gate"] == "INCONCLUSIVE"
    runs = result["cases"][0]["runs"]
    assert len(runs) == 2
    assert all("收集测试失败" in run["reason"] for run in runs)
    assert "PRIVATE" not in path.read_text(encoding="utf8")
