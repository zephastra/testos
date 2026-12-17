import subprocess
from pathlib import Path

import pytest
from testos_cli import review
from testos_cli.agent_hook import configure, digest, execute, read, state_dir
from testos_cli.project_history import history, latest
from testos_cli.project_scan import scan, summary
from testos_contracts.verification import VerificationResult


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "evidence"))
    root = tmp_path / "case"
    root.mkdir()
    (root / "README.md").write_text(
        "Items must exceed threshold 10.\nResponse must be within 200ms."
    )
    (root / "core.py").write_text("def accept(x): return x > 10\n")
    (root / "test_core.py").write_text(
        "from core import accept as f\ndef test_range():\n    assert f(11)\n    assert not f(9)\n"
    )
    return root.resolve()


def test_probe_and_provenance(target, monkeypatch):
    monkeypatch.setattr(
        review,
        "ask_model",
        lambda text: {"result": {"cases": [{"basis": "threshold 10", "expected": "draft"}]}},
    )
    data, path = review.generate(target, 1, mutation=True)
    assert data["ai_oracles"][0]["source"] == "README.md"
    assert data["ai_oracles"][0]["status"] == "UNCONFIRMED"
    assert data["rules"][1]["methods"][0]["method"] == "latency"
    assert "4/5" in summary(data)
    report, _ = review.run(target, path.parent.name)
    VerificationResult.model_validate(report["verification"])
    assert report["gate"] == "PASS" and report["evidence"]["suggested_inputs"] == [10]
    assert report["cases"][0]["test_line"] == 3
    monkeypatch.setattr(
        review, "ask_model", lambda text: {"result": {"cases": [{"basis": "fiction"}]}}
    )
    with pytest.raises(ValueError):
        review.generate(target, 1)


@pytest.mark.parametrize("agent", ["codex", "workbuddy"])
def test_auto_recheck(target, agent):
    test = target / "test_core.py"
    test.write_text(test.read_text() + "    assert not f(10)\n")
    subprocess.run(["git", "init", "-q", str(target)], check=True)
    subprocess.run(["git", "-C", str(target), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(target),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    data, path = review.generate(target, mutation=True)
    assert "5/5" in summary(data)
    key = path.parent.name
    configure(target, [agent], None, None, True, True, key)
    token = digest(read(state_dir(target) / "policy.json"))
    source = target / "core.py"
    source.write_text("def accept(x): return x >= 10\n")
    result, feedback = execute(target, agent, token)
    assert result["gate"] == "BLOCK" and "Input 10" in feedback["reason"]
    assert execute(target, agent, token)[1] == {}
    assert review.run(target, key)[0]["gate"] == "BLOCK"
    source.write_text("def accept(x): return x > 10\n")
    assert execute(target, agent, token)[0]["gate"] == "PASS"
    assert review.run(target, key)[0]["gate"] == "PASS"
    assert history(target, key)[-1]["resolved"] == [3]
    test.write_text(test.read_text().replace("not f(10)", "f(10)"))
    assert latest(target, key)["gate"] == "INCONCLUSIVE"
    with pytest.raises(ValueError):
        review.run(target, key)


def test_no_import_and_no_score_on_bad_baseline(target):
    (target / "core.py").write_text("raise RuntimeError()\ndef accept(x): return x + 0")
    (target / "test_core.py").write_text(
        "from core import accept\ndef test_num():\n    assert accept(4) == 4"
    )
    data = scan(target)
    assert "probe" not in data["mutation"][0]["mutants"][0]
    (target / "core.py").write_text("def accept(x): return x * 2")
    assert scan(target)["mutation"][0]["mutants"] == []
    (target / "core.py").write_text("def accept(x): return helper(x)")
    assert not scan(target)["mutation"]
