import json
from pathlib import Path

import pytest
from testos_cli.project_engine import run, save_scan
from testos_cli.project_history import latest
from testos_cli.project_scan import scan
from testos_contracts.verification import VerificationResult

TEST = """from library import window as sample
def test_data():
    assert list(sample(2, 'abcd')) == list('cd')
    assert list(sample(2, iter('abcd'))) == list('cd')
"""
SOURCE = """def window(count, data):
    if isinstance(data,str):
        return data[-count:]
    return list(data)[-count:] if count else []
"""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "library.py").write_text(SOURCE)
    (project / "test_api.py").write_text(TEST)
    return project


def test_relation_and_pinned_replay(root):
    inventory = scan(root)
    cases = inventory["cases"]
    assert [c["args"][0] for c in cases] == ["0", "1", "3", "4", "5"]
    assert cases[0]["test_lines"] == [3, 4]
    plan = save_scan(root, inventory)
    key = plan.parent.name
    result, report = run(root, key)
    VerificationResult.model_validate(result["verification"])
    assert result["counts"] == {"PASS": 4, "BLOCK": 0, "INCONCLUSIVE": 1}
    assert result["cases"][0]["sequence"] == "['a', 'b', 'c', 'd']"
    assert result["cases"][0]["iterator"] == "[]"
    assert latest(root, key)["evidence"]["review"] == [1]
    feedback = json.loads(next(report.parent.glob("feedback-*.json")).read_text())
    assert feedback["failures"] == [1] and feedback["retest"][-1] == key
    (root / "library.py").write_text(
        SOURCE.replace("data[-count:]", "data[-count:] if count else ''")
    )
    assert run(root, key)[0]["gate"] == "PASS"
    assert latest(root, key)["evidence"]["differences_cleared"] == [1]
    (root / "library.py").write_text(SOURCE)
    run(root, key)
    info = latest(root, key)["evidence"]
    assert info["differences_returned"] == [1] and not info["blocked"]
    assert json.loads(report.read_text(encoding="utf8"))["gate"] == "INCONCLUSIVE"
    (root / "library.py").write_text("def window(n,data): return []")
    assert run(root, key)[0]["counts"]["INCONCLUSIVE"] == 5
    (root / "test_api.py").write_text(TEST.replace("abcd", "xbcd"))
    with pytest.raises(ValueError):
        run(root, key)


@pytest.mark.parametrize(
    "test",
    [
        TEST.replace("iter('abcd')", "iter('xbcd')"),
        TEST.replace("list('cd')", "list('xx')", 1),
        TEST.replace("iter('abcd')", "iter(data)"),
        TEST.replace("abcd", "secret"),
        TEST.replace("test_data()", "test_data(sample)"),
        TEST + "from another import window as sample\n",
        TEST.replace("from library", "from missing"),
    ],
)
def test_uncertain_pair_ignored(root, test):
    (root / "test_api.py").write_text(test)
    assert scan(root)["cases"] == []


def test_legacy_plan_does_not_inherit_extra_calls(root):
    (root / "test_api.py").write_text("")
    (root / "extra.py").write_text(
        'def double(x):\n    """Double.\n    >>> double(1)\n    2\n    """\n    return x*2\n'
    )
    plan = save_scan(root, scan(root))
    (root / "test_api.py").write_text(TEST)
    assert len(scan(root)["cases"]) == 6
    assert run(root, plan.parent.name)[0]["counts"]["PASS"] == 1
