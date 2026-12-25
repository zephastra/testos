import json
import subprocess
import sys
from pathlib import Path

import pytest
from testos_cli import project_suite, runtime_review
from testos_cli.project_center import inspect
from testos_cli.project_scan import scan


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    project = tmp_path / "sample"
    project.mkdir()
    return project


def configure(root, **settings):
    (root / "testos.suite.json").write_text(json.dumps({"tests": {"test_data.py": settings}}))


def plan(root):
    row = inspect(root, python=sys.executable)
    return row["suite"]["id"], json.loads(Path(row["suite"]["path"]).read_text(encoding="utf8"))


def test_large_plan(root):
    for i in range(81):
        (root / f"test_{i}.py").write_text("def test_value(): assert True")
    _, draft = plan(root)
    assert len(draft["cases"]) == 81
    assert all(c["timeout_seconds"] == 15 for c in draft["cases"])


def test_data_and_fingerprint(root):
    (root / "test_data.py").write_text(
        "from pathlib import Path\ndef test_value(): assert Path('data.json').read_text()=='42'"
    )
    configure(root, files=["data.json"], timeout_seconds=36)
    _, missing = plan(root)
    assert not missing["cases"] and missing["gaps"]
    data = root / "data.json"
    data.write_text("42")
    key, draft = plan(root)
    assert draft["cases"][0]["resources"] == ["data.json"]
    assert project_suite.execute(root, key)[0]["gate"] == "PASS"
    data.write_text("41")
    with pytest.raises(ValueError):
        project_suite.execute(root, key)
    data.write_text("42")
    configure(root, files=["data.json"], timeout_seconds=37)
    with pytest.raises(ValueError):
        project_suite.execute(root, key)


@pytest.mark.parametrize(
    "settings",
    [
        {"files": ["../x.json"]},
        {"files": ["secret.json"]},
        {"files": ["C:/x.txt"]},
        {"timeout_seconds": True},
        {"timeout_seconds": 121},
        {"timeout_seconds": 0},
    ],
)
def test_config_refuses_invalid(root, settings):
    configure(root, **settings)
    with pytest.raises(ValueError):
        scan(root)


def test_timeout_is_unknown(root, monkeypatch):
    (root / "test_data.py").write_text("def test_value(): assert True")
    configure(root, timeout_seconds=32)
    key, _ = plan(root)
    original = subprocess.run

    def fake(*args, **kwargs):
        if kwargs.get("timeout") == 32:
            raise subprocess.TimeoutExpired("isolated", 32)
        return original(*args, **kwargs)

    monkeypatch.setattr(runtime_review.subprocess, "run", fake)
    result, _ = project_suite.execute(root, key)
    assert result["gate"] == "INCONCLUSIVE"
    assert all(r["status"] == "TIMEOUT" and "32" in r["reason"] for r in result["cases"][0]["runs"])
