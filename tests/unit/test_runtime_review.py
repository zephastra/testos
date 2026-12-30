import shutil
import subprocess
from pathlib import Path

import pytest
from testos_cli import runtime_commands
from testos_cli.agent_hook import configure, digest, disconnect, execute, read, state_dir
from testos_cli.project_history import latest
from testos_cli.runtime_review import points, revise, run_runtime, save


@pytest.fixture
def root(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    p = tmp_path / "app"
    p.mkdir()
    (p / "check.py").write_text(
        "def valid(x, enabled):\n    if enabled:\n        return x > 10\n    return False\n"
    )
    (p / "test_check.py").write_text(
        "from check import valid\ndef test_one():\n    assert valid(11,True)\n"
    )
    return p.resolve()


def test_trial_does_not_inherit_pytest_options_or_random_parent_paths(tmp_path, monkeypatch):
    import tempfile

    from testos_cli.runtime_review import trial

    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = -k only_this_test\n")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    name = "test_cart.py"
    files = {name: b"def test_only_this_test(): pass\ndef test_total(): assert False\n"}
    plan = dict(source=name, test=name, driver="pytest", supplement=None, observe=True)
    first = trial(plan, files, None)
    assert first["status"] == "ASSERTION" and first["tests"] == 2
    assert first == trial(plan, files, None)


def test_observation_backends_agree_on_calls_resumes_and_sqlite(monkeypatch):
    import sys

    from testos_cli import observations
    from testos_cli.runtime_review import trial

    files = {
        "counter.py": b"""import sqlite3
def values():
    db = sqlite3.connect(':memory:')
    try:
        yield db.execute('select 1').fetchone()[0]
        yield 2
    except ValueError:
        yield 3
    finally:
        db.close()
""",
        "test_counter.py": b"""from counter import values
def test_steps():
    g = values()
    assert next(g) == 1
    assert next(g) == 2
    assert g.throw(ValueError) == 3
    g.close()
""",
    }
    plan = dict(
        source="counter.py", test="test_counter.py", driver="pytest", supplement=None, observe=True
    )
    result = trial(plan, files, None)
    assert result["status"] == "PASS" and result["tests"] == 1
    edges = result["observed"]["edges"]
    assert ["counter.py", "SQLite/open", 1] in edges
    assert any(edge[:2] == ["test_counter.py", "counter.py"] for edge in edges)
    if hasattr(sys, "monitoring"):
        busy = "import sys\nsys.monitoring.use_tool_id(sys.monitoring.PROFILER_ID,'other')\n"
        monkeypatch.setattr(observations, "BOOTSTRAP", busy + observations.BOOTSTRAP)
        assert trial(plan, files, None) == result


def test_supplement(root, monkeypatch):
    key = save(root, "check.py", "test_check.py", [], 3).parent.name
    data, _ = run_runtime(root, key)
    assert data["counts"]["SURVIVED"] == 1

    def model(text, operators):
        assert operators == [">"]
        return {"result": {"cases": [{"basis": text, "check": "[10, true]", "expected": "false"}]}}

    monkeypatch.setattr(runtime_commands, "ask_model", model)
    plan = runtime_commands.draft(root, key, "Only above 10", "valid")
    assert run_runtime(root, plan.parent.name)[0]["gate"] == "PASS"
    assert not (root / "test_testos_extra.py").exists()
    assert not (root / "__pycache__").exists()
    (root / "test_check.py").write_text("def test_empty(): pass")
    with pytest.raises(ValueError):
        revise(root, key)
    with pytest.raises(ValueError):
        run_runtime(root, key)


@pytest.mark.parametrize("lang", ["js", "ts"])
def test_node_runtime(root, lang):
    if (
        not shutil.which("node")
        or int(subprocess.check_output(["node", "-p", "process.versions.node.split('.')[0]"])) < 24
    ):
        pytest.skip("Requires Node 24")
    source = "math." + lang
    annotation = ": number" if lang == "ts" else ""
    (root / source).write_text(
        "export function good(x"
        + annotation
        + ") {\n  if (x >= 3) return true;\n  return false;\n}\n"
    )
    (root / "check.mjs").write_text(
        "import test from 'node:test';\n"
        "import assert from 'node:assert/strict';\nimport {good} from './"
        + source
        + "';\ntest('edge',()=>assert.equal(good(3),true));\n"
    )
    plan = save(root, source, "check.mjs", [], 1)
    result, _ = run_runtime(root, plan.parent.name)
    assert result["counts"]["DETECTED"] == 1, result


@pytest.mark.parametrize(
    ("body", "status", "count"),
    [
        ("module.exports = 42", "UNVERIFIED", 0),
        ("test.todo('later')", "UNVERIFIED", 0),
        ("test('ok',()=>{}); test.todo('later')", "UNVERIFIED", 1),
        ("test.skip('later',()=>{})", "UNVERIFIED", 0),
        ("describe('suite',()=>{})", "UNVERIFIED", 0),
        ("describe('suite',()=>it('one',()=>assert.ok(true)))", "PASS", 1),
        ("describe('suite',()=>it('one',()=>assert.ok(false)))", "ASSERTION", 1),
        ("test('bad',()=>{throw Error('no data')})", "UNVERIFIED", 1),
    ],
)
def test_node_requires_completed_cases(body, status, count):
    from testos_cli.engine_store import node_selection
    from testos_cli.runtime_review import trial

    node, pin = node_selection()
    if (
        not node
        or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 24
    ):
        pytest.skip("Requires Node 24")
    name = "test/helper.cjs"
    code = "const {test,describe,it}=require('node:test'),assert=require('node:assert');\n"
    plan = dict(source=name, test=name, driver="node:test", supplement=None, managed_node=pin)
    result = trial(plan, {name: (code + body).encode()}, None)
    assert result["status"] == status and result["tests"] == count, result


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("with pytest.raises(StopIteration):\n        next(iter([]), None)", "ASSERTION"),
        ("with pytest.raises(StopIteration):\n        next(iter([]))", "PASS"),
        ("pytest.skip('not available')", "UNVERIFIED"),
        ("raise RuntimeError('environment')", "UNVERIFIED"),
        ("pytest.fail('no data')", "UNVERIFIED"),
        (
            "import doctest; doctest.DebugRunner().run("
            "doctest.DocTestParser().get_doctest('>>> 1/0\\n2\\n',{},'probe','x',0))",
            "UNVERIFIED",
        ),
        (
            "import doctest; doctest.DebugRunner().run("
            "doctest.DocTestParser().get_doctest('>>> 1\\n2\\n',{},'probe','x',0))",
            "ASSERTION",
        ),
        ("import sys; sys.argv = []", "PASS"),
        ("import sys; sys.argv = ['cli', '42']; assert False", "ASSERTION"),
    ],
)
def test_expected_exception_evidence(body, status):
    from testos_cli.runtime_review import trial

    name = "test_control.py"
    code = "import pytest\ndef test_case():\n    " + body
    plan = dict(source=name, test=name, driver="pytest", supplement=None)
    assert trial(plan, {name: code.encode()}, None)["status"] == status


def test_boundaries(root):
    assert points("def f(值): return 1 < 值 <= 5", True)[1]["original"] == "<="
    assert not points("/*\nif (x > 1)\n*/", False)
    with pytest.raises(ValueError):
        save(root, "../outside.py", "test_check.py", [], 1)
    (root / "test_check.py").write_text("def test_irrelevant(): assert True")
    plan = save(root, "check.py", "test_check.py", [], 1)
    assert run_runtime(root, plan.parent.name)[0]["gate"] == "INCONCLUSIVE"


@pytest.mark.parametrize("agent", ["codex", "workbuddy"])
def test_repair(root, agent):
    test = root / "test_check.py"
    test.write_text(test.read_text() + "    assert not valid(10,True)\n")
    src = root / "check.py"
    good = src.read_text()
    src.write_text(good.replace("> ", ">= "))
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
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
    key = save(root, "check.py", "test_check.py", [], 1).parent.name
    result, original = run_runtime(root, key)
    assert result["gate"] == "BLOCK"
    configure(root, [agent], None, None, True, True, key)
    tok = digest(read(state_dir(root) / "policy.json"))
    first, reply = execute(root, agent, tok)
    assert "mutation" in reply["reason"] and first["check_id"] in reply["reason"]
    assert execute(root, agent, tok)[1] == {}
    src.write_text(good)
    assert latest(root, key)["gate"] == "INCONCLUSIVE"
    new = revise(root, key)
    assert run_runtime(root, new.parent.name)[0]["gate"] == "PASS"
    fixed, _ = execute(root, agent, tok)
    assert fixed["gate"] == "PASS" and fixed["failure_id"] == first["check_id"]
    assert original.exists()
    disconnect(root)
