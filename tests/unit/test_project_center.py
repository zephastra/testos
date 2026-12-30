import json
import shutil
import subprocess

import pytest
from testos_cli.project_center import inspect, recent
from testos_cli.project_history import checked_plan, latest
from testos_cli.project_suite import execute
from testos_contracts.verification import VerificationResult


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    root = tmp_path / "shop"
    root.mkdir()
    (root / "stock.py").write_text("def count(): return 3\n")
    (root / "orders.py").write_text("from stock import count\n")
    (root / "test_order.py").write_text(
        "from orders import count\ndef test_order():\n"
        "    open('scratch.txt','w').close()\n    assert count()==3\n"
    )
    (root / "test_other.py").write_text("def test_other(): assert True")
    (root / "README.md").write_text("Stock must be three.")
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=Trial", "-c", "user.email=t@example.invalid", "commit", "-qm", "base"],
    ):
        subprocess.run(["git", "-C", str(root), *args], check=True)
    return root.resolve()


def test_agent_binding_skips_catalog_but_rechecks_sources(repo, monkeypatch):
    from testos_cli import project_center, project_suite

    expected = inspect(repo)["suite"]["id"]
    monkeypatch.setattr(project_center, "capabilities", lambda: pytest.fail("catalog probed"))
    monkeypatch.setattr(project_suite, "node_selection", lambda: pytest.fail("Node probed"))
    monkeypatch.setattr(project_suite, "selected_node", lambda: pytest.fail("Node reported"))
    assert project_center.bind_suite(repo) == expected
    result, _ = execute(repo, expected)
    assert result["gate"] == "PASS" and result["environment"]["node"] is None
    assert all(len(case["runs"]) == 2 for case in result["cases"])
    (repo / "stock.py").write_text("def count(): return 4\n")
    with pytest.raises(ValueError, match="重新审查"):
        execute(repo, expected)
    assert project_center.bind_suite(repo) != expected


def test_mixed_suite_still_rechecks_managed_node(repo, monkeypatch):
    from testos_cli import project_center, project_suite

    (repo / "stock.py").write_text("def count(): return 4\n")
    (repo / "cart.test.js").write_text("require('node:test')('cart',()=>{})")
    monkeypatch.setattr(project_suite, "node_selection", lambda: ("node", "a" * 64))
    key = project_center.bind_suite(repo)
    plan = project_suite.checked_suite(repo, key)
    assert {c["driver"]: c["managed_node"] for c in plan["cases"]} == {
        "pytest": None,
        "node:test": "a" * 64,
    }
    monkeypatch.setattr(project_suite, "node_selection", lambda: ("node", "b" * 64))
    with pytest.raises(ValueError, match="重新审查"):
        execute(repo, key)


@pytest.mark.parametrize("failures", [1, 5])
def test_center_sharing_violation(repo, monkeypatch, failures):
    import os

    inspect(repo)
    replace = os.replace
    attempts = []

    def locked(src, dest):
        if str(dest).endswith("center.json"):
            attempts.append(src)
            if len(attempts) <= failures:
                error = PermissionError()
                error.winerror = 32
                raise error
        return replace(src, dest)

    monkeypatch.setattr(os, "replace", locked)
    if failures == 1:
        assert inspect(repo)["status"] == "REVIEW_ONLY"
        assert len(attempts) == 2
    else:
        with pytest.raises(PermissionError):
            inspect(repo)
        assert len(attempts) == 5
    assert len(set(attempts)) == 1 and recent()[0]["root"] == str(repo)


def test_center_regression(repo):
    source = repo / "stock.py"
    source.write_text("def count(): return 2\n")
    data = inspect(repo)
    assert data["impact"]["chains"] == {"test_order.py": ["stock.py", "orders.py", "test_order.py"]}
    assert data["impact"]["selected"] == ["test_order.py"]
    assert recent()[0]["root"] == str(repo)
    key = data["suite"]["id"]
    assert checked_plan(repo, key).name == key
    assert latest(repo, key)["gate"] == "INCONCLUSIVE"
    result, path = execute(repo, key)
    VerificationResult.model_validate(result["verification"])
    assert result["gate"] == "BLOCK" and len(result["cases"][0]["runs"]) == 2
    assert latest(repo, key)["gate"] == "BLOCK"
    assert not (repo / "scratch.txt").exists()
    source.write_text("def count(): return 1+2\n")
    assert latest(repo, key)["gate"] == "INCONCLUSIVE"
    with pytest.raises(ValueError):
        execute(repo, key)
    updated = inspect(repo)
    assert updated["impact"]["history_first"] == ["test_order.py"]
    assert execute(repo, updated["suite"]["id"])[0]["gate"] == "PASS"
    assert latest(repo, key)["gate"] == "PASS"
    assert json.loads(path.read_text())["gate"] == "BLOCK"
    (repo / "test_order.py").write_text("from orders import count\ndef test_order(): assert True")
    changed = inspect(repo)
    assert changed["impact"]["review_required"] == ["test_order.py"]
    assert execute(repo, changed["suite"]["id"])[0]["gate"] == "INCONCLUSIVE"
    assert latest(repo, key)["gate"] == "INCONCLUSIVE"


def test_conservative_selection(repo):
    (repo / "stock.py").unlink()
    impact = inspect(repo)["impact"]
    assert impact["mode"] == "full" and len(impact["selected"]) == 2
    (repo / "dynamic.py").write_text("x=__import__('stock')")
    assert "dynamic.py" in inspect(repo)["impact"]["unknown"]
    assert inspect(repo, "not-a-real-base")["impact"]["mode"] == "full"


def test_unstable(repo, monkeypatch):
    (repo / "stock.py").write_text("def count(): return 7")
    steps = iter([{"status": "PASS"}, {"status": "ASSERTION"}])
    monkeypatch.setattr("testos_cli.runtime_review.trial", lambda *args: next(steps))
    result, _ = execute(repo, inspect(repo)["suite"]["id"])
    assert result["gate"] == "INCONCLUSIVE" and result["cases"][0]["unstable"]


def test_jest_candidates_are_not_node_suites(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    root = tmp_path / "web"
    tests = root / "test"
    tests.mkdir(parents=True)
    (root / "package.json").write_text('{"scripts":{"test":"jest"}}')
    (tests / "helper.js").write_text("module.exports = 42")
    (tests / "cart.spec.js").write_text("it('cart',()=>expect(1).toBe(1))")
    data = inspect(root)
    assert "jest" in data["tools"]
    assert len(data["tests"]) == data["suite"]["unmatched_node"] == 2
    assert data["suite"]["cases"] == 0
    assert len(data["suite"]["gaps"]) == 2
    (tests / "check.cjs").write_text("require('node:test')('case',()=>{})")
    mixed = inspect(root)["suite"]
    assert mixed["cases"] == 1 and mixed["unmatched_node"] == 2
    assert mixed["gaps"] == data["suite"]["gaps"]


def test_typescript(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    root = tmp_path / "web"
    root.mkdir()
    (root / "calc.ts").write_text("export const price = (n:number) => n+1")
    (root / "calc.test.mjs").write_text(
        "import {price} from './calc.ts';\n"
        "import test from 'node:test';\nimport assert from 'node:assert/strict';\n"
        "test('works' ,()=>assert.equal(price(2),3))"
    )
    data = inspect(root)
    assert data["impact"]["dependencies"]["calc.test.mjs"] == ["calc.ts"]
    if (
        shutil.which("node")
        and int(subprocess.check_output(["node", "-p", "process.versions.node.split('.')[0]"]))
        >= 24
    ):
        assert execute(root, data["suite"]["id"])[0]["gate"] == "PASS"


def test_ai_draft_is_not_an_oracle(repo, monkeypatch):
    from testos_cli.project_commands import plan_rule

    data = inspect(repo)
    monkeypatch.setattr(
        "testos_cli.project_commands.ask_model",
        lambda text: {"result": {"cases": [{"basis": text}]}},
    )
    draft = json.loads(plan_rule(data, 1).read_text(encoding="utf8"))
    assert draft["status"] == "UNCONFIRMED"
    assert draft["examples"][0]["source"] == "README.md"
    assert inspect(repo)["suite"] == data["suite"]
    monkeypatch.setattr(
        "testos_cli.project_commands.ask_model",
        lambda text: {"result": {"cases": [{"basis": "invented"}]}},
    )
    with pytest.raises(ValueError):
        plan_rule(data, 1)


def test_approved_agent_loop(repo, monkeypatch):
    from pathlib import Path
    from threading import Timer

    from testos_cli import agent_hook, autonomous
    from testos_cli.main import app
    from testos_cli.watch_repair import follow
    from typer.testing import CliRunner

    source = repo / "stock.py"
    source.write_text("def count(): return 2\n")

    def repair(root, key, seconds):
        policy = agent_hook.read(agent_hook.state_dir(root) / "policy.json")
        for client in ("codex", "workbuddy"):
            result, reply = agent_hook.execute(root, client, agent_hook.digest(policy))
            assert result["gate"] == "BLOCK"
            assert result["check_id"] in reply["reason"]
            assert result["evidence"]["suite_plan"] and result["evidence"]["report"]
            assert result["evidence"]["failed_indices"] and "Failed report rows:" in reply["reason"]
        assert not agent_hook.execute(root, "codex", agent_hook.digest(policy))[1]
        timer = Timer(1, lambda: source.write_text("def count(): return 1 + 2\n"))
        timer.start()
        report, path = follow(root, key, seconds)
        timer.join()
        assert report["gate"] == "PASS"
        return report, path

    monkeypatch.setattr(autonomous, "follow", repair)
    res = CliRunner().invoke(app, ["agent-loop", str(repo), "--seconds", "20"], input="y\ny\n")
    assert res.exit_code == 0, (res.output, res.exception)
    result = json.loads(res.output.strip().splitlines()[-1])
    assert json.loads(Path(result["original"]).read_text())["gate"] == "BLOCK"
    assert result["gate"] == "PASS"


def test_rank_unfamiliar_project(repo):
    from testos_cli.autonomous import matches
    from testos_cli.project_scan import scan

    (repo / "sensor.py").write_text("def trigger(value):\n    return value >= 37\n")
    (repo / "test_sensor.py").write_text(
        "from sensor import trigger\n"
        "def test_trigger():\n    assert trigger(38)\n    assert not trigger(36)\n"
    )
    (repo / "README.md").write_text("A pressure reading must strictly exceed 37 to trigger.")
    pair = matches(scan(repo))[0]
    assert pair["inputs"] == [37] and pair["target"]["function"] == "trigger"
    assert pair["rule"]["source"] == "README.md"


def test_import_agent_cases(repo):
    from testos_cli.main import app
    from typer.testing import CliRunner

    test_rank_unfamiliar_project(repo)
    quote = (repo / "README.md").read_text()
    path = repo.parent / "cases.json"
    args = ["discover-tests", str(repo), "--choice", "1", "--cases", str(path)]
    for basis, value, exit_code in [(quote, "false", 2), ("invented", False, 2), (quote, False, 1)]:
        path.write_text(json.dumps({"cases": [dict(args=[37], expected=value, basis=basis)]}))
        result = CliRunner().invoke(app, args, input="y\ny\n")
        assert result.exit_code == exit_code, result.output
        assert ("BLOCK" if exit_code == 1 else "INCONCLUSIVE") in result.output
