"""Exercise real pytest execution on independent modules and retained local evidence."""

import json

import pytest
from testos_cli import agent_memory, agent_proposal, connection, project_scope
from testos_cli.local_retest import write


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "memory"))
    root = tmp_path / "app"
    root.mkdir()
    for module in ("credit", "invoice"):
        (root / (module + ".py")).write_text("def total():\n    return 5\n")
        (root / ("test_" + module + ".py")).write_text(
            f"from {module} import total\n\ndef test_total():\n    assert total()==5\n"
        )
    (root / "README.md").write_text("Credit must return the correct total.\n")
    (root / "package.json").write_text(
        json.dumps({"dependencies": {"react": "1", "kafkajs": "1", "pg": "1"}})
    )
    connection.start(tmp_path / "link", root)
    return connection.operator(tmp_path / "link")


def attempt(link, path, retry=False):
    pin = connection.publish(link, path, retry, None, False)["approval_digest"]
    connection.publish(link, path, retry, pin, False)
    assert link.inspect()["state"] == "AVAILABLE"
    link.run()
    return link.result()


def test_scoped_round_trip(project):
    link = project
    source = link.project / "credit.py"
    source.write_text("def total():\n    return 4\n")
    hints = link.inspect_project()
    assert {"sequence", "discover", "changes", "requirement"} <= {
        v["objective"] for v in hints["recommended_checks"]
    }
    reply, plan = agent_proposal.selection(link, "requirement", rule=1)
    assert reply["selected"] == 1 and reply["omitted"] == 1, reply
    assert "credit" not in json.dumps(reply).lower()
    path = link.project / "testos.json"
    write(path, plan)
    failed = attempt(link, path)
    assert failed["gate"] == "BLOCK", failed
    assert "credit" not in json.dumps(failed).lower()
    from testos_cli.repair_context import evidence

    item = evidence(link)["failures"][0]
    assert item["test_definition_lines"] == [3] and "credit.py" in item["observed_in_both"], item
    source.write_text("def total():\n    return 5\n")
    passed = attempt(link, None, True)
    assert passed["gate"] == "PASS"
    memory, _ = agent_memory.review(connection.operator(link.root))
    assert memory["project_defects"][0]["state"] == "verified_retest"
    assert memory["regressions"][0]["failure"] == failed["receipt"]


def test_no_guess_or_autorun(project):
    reply, plan = project_scope.draft(project, "requirement", goal="unrelated")
    assert not plan and reply["status"] == "NEEDS_INPUT"
    with pytest.raises(ValueError):
        project.propose_test_plan("changes", rule=1)
    assert not project.active()


def test_incremental_from_verified_baseline(project):
    link = project
    root = link.project
    reply, plan = project_scope.draft(link, "changes")
    assert reply["selected"] == 2 and reply["mode"] == "full"
    path = root / "testos-first.json"
    write(path, plan)
    assert attempt(link, path)["gate"] == "PASS"
    (root / "credit.py").write_text("def total():\n    return 3\n")
    reply, plan = project_scope.draft(link, "changes")
    assert reply["baseline"] == "verified_full_pass" and reply["selected"] == 1, reply
    assert plan["focus"]["tests"] == ["test_credit.py"]
    assert link.analyze_changes()["selected"] == 1
    path = root / "testos-next.json"
    write(path, plan)
    assert attempt(link, path)["gate"] == "BLOCK"
    (root / "README.md").write_text("new semantics")
    assert link.propose_test_plan("changes")["mode"] == "full"


def test_reuse_across_scopes_and_reject_changed_tests(project):
    link = project
    source = link.project / "credit.py"
    source.write_text("def total():\n    return 1\n")
    _, plan = project_scope.draft(link, "requirement", goal="credit")
    path = link.project / "testos-first.json"
    write(path, plan)
    original = attempt(link, path)
    source.write_text("def total():\n    return 5\n")
    assert attempt(link, None, True)["gate"] == "PASS"
    source.write_text("def total():\n    return 2\n")
    _, plan = project_scope.draft(link, "changes")
    path = link.project / "testos-next.json"
    write(path, plan)
    assert attempt(link, path)["gate"] == "BLOCK"
    memory = link.inspect_project()["history"]["project_defects"]
    assert memory[0]["first"] == original["receipt"] and memory[0]["reopened"] == 1
    assert memory[0]["state"] == "needs_review"
    from testos_cli.project_center import analyze

    row = analyze(link.project, link)["defect_review"][0]
    assert row["verified_fixes"] == 1 and row["reopened"] == 1 and "asset" not in row
    assert row["selected"] and row["test"] in (1, 2)
    (link.project / "test_credit.py").write_text("def test_total():\n    assert True\n")
    assert analyze(link.project, link)["defect_review"] == []
    assert link.propose_test_plan("changes")["status"] == "NEEDS_INPUT"
    import typer

    with pytest.raises(typer.BadParameter):
        connection.publish(link, None, True, None, False)
