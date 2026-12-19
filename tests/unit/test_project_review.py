import json
import subprocess
from pathlib import Path

import pytest
from testos_cli import review
from testos_cli.agent_hook import configure, digest, disconnect, execute, read, state_dir
from testos_cli.project_history import history
from testos_cli.project_scan import scan


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "sample"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    (root / "README.md").write_text("Orders must be final.\nThe password must be private.")
    (root / "LICENSE.txt").write_text("You must retain the copyright.")
    (root / "example.py").write_text(
        'def twice(x):\n    """Return twice the input.\n'
        '    >>> twice(3)\n    6\n    """\n    return x + 1\n'
    )
    return root.resolve()


def test_inventory_and_pinned_execution(project, monkeypatch):
    def fake(text):
        assert text == "Orders must be final."
        return {"result": {"cases": [{"basis": text}]}}

    monkeypatch.setattr(review, "ask_model", fake)
    (project / "test_local.py").write_text("def test_case():\n    assert twice(4) == 8")
    data, plan = review.generate(project, 1)
    assert len(data["rules"]) == 2 and data["ai_draft"]["result"]["cases"]
    case = data["cases"][0]
    assert not case["same_input_signal"] and case["assertion_files"] == ["test_local.py"]
    key = plan.parent.name
    assert review.run(project, key)[0]["gate"] == "BLOCK"
    path = project / "example.py"
    original = path.read_text()
    path.write_text(original.replace("x + 1", "x * 2"))
    assert review.run(project, key)[0]["gate"] == "PASS"
    path.write_text(original)
    assert review.run(project, key)[0]["gate"] == "BLOCK"
    log = history(project, key)
    assert log[1]["resolved"] == [1] and log[-1]["reintroduced"] == [1]
    path.write_text(original.replace("    6", "    4"))
    with pytest.raises(ValueError):
        review.run(project, key)


def test_scan_without_execution(project):
    path = project / "unsafe.py"
    path.write_text("raise RuntimeError()\n")
    (project / "node_modules").mkdir()
    (project / "node_modules" / "package.json").write_text("{}")
    (project / "package.json").write_text(json.dumps({"dependencies": {"vue": "3"}}))
    data = scan(project)
    assert data["modules"] == {"package.json": "Node.js"} and "vue" in data["tools"]
    assert not (project / "__pycache__").exists()
    assert data["status"] == "REVIEW_ONLY"


def test_inferred_gap_cannot_block(project):
    (project / "example.py").write_text(
        'def tail(n,seq):\n    """The last n elements of a sequence\n'
        '    >>> tail(1,[1,2])\n    [2]\n    """\n    return seq[-n:]'
    )
    data, plan = review.generate(project)
    assert any(c["basis"] == "inferred-boundary" for c in data["cases"])
    result, _ = review.run(project, plan.parent.name)
    assert result["gate"] == "INCONCLUSIVE"
    assert result["counts"]["BLOCK"] == 0


@pytest.mark.parametrize("agent", ["codex", "workbuddy"])
def test_readonly_review_hook(project, agent):
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    subprocess.run(["git", "-C", str(project), "add", "README.md", "LICENSE.txt"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(project),
            "-c",
            "user.name=TestOS",
            "-c",
            "user.email=trial@example.invalid",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "Fixture",
        ],
        check=True,
    )
    _, plan = review.generate(project)
    key = plan.parent.name
    configure(project, [agent], None, None, True, True, key)
    policy = digest(read(state_dir(project) / "policy.json"))
    assert execute(project, agent, policy)[0]["gate"] == "INCONCLUSIVE"
    review.run(project, key)
    result, reply = execute(project, agent, policy)
    assert result["gate"] == "BLOCK" and "pinned examples" in reply["reason"]
    assert execute(project, agent, policy)[1] == {}
    f = project / "example.py"
    f.write_text(f.read_text().replace("x + 1", "2 * x"))
    assert execute(project, agent, policy)[0]["gate"] == "INCONCLUSIVE"
    review.run(project, key)
    fixed, _ = execute(project, agent, policy)
    assert fixed["gate"] == "PASS" and fixed["failure_id"] == result["check_id"]
    disconnect(project)
