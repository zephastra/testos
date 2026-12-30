"""Exercise real pytest execution on independent modules and retained local evidence."""

import asyncio
import json

import pytest
from testos_cli import agent_handoff, agent_memory, agent_proposal, connection, project_scope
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


def test_reviewer_finds_project_receipt_from_profile_alone(project, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from testos_cli import agent_relay

    path = project.project / "testos.json"
    write(path, agent_proposal.selection(project, "project")[1])
    result = attempt(project, path)
    folder = agent_relay.profile(project, "reviewer", {"receipt": result["receipt"]})
    spec = json.loads((folder / "workbuddy.json").read_text("utf8"))["mcpServers"]["testos"]
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "different home"))

    async def check():
        params = StdioServerParameters(**spec)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            response = await client.call_tool("test_result", {})
            assert not response.isError
            report = json.loads(response.content[0].text)
            assert report["receipt"] == result["receipt"] and report["gate"] == "PASS"

    asyncio.run(check())


def test_default_suite_remembers_only_verified_failures(project):
    source = project.project / "invoice.py"
    source.write_text("def total(): return 6\n")
    path = project.project / "testos.json"
    write(path, agent_proposal.selection(project, "project")[1])
    failure = attempt(project, path)
    assert failure["gate"] == "BLOCK"
    source.write_text("def total(): return 5\n")
    repaired = attempt(project, None, True)
    summary = agent_handoff.review_digest(project)
    assert [r["project"] for r in summary["runs"]] == [
        dict(tests=2, failed=1, unverified_groups=0),
        dict(tests=2, failed=0, unverified_groups=0),
    ]
    assert all(name not in json.dumps(summary) for name in ("invoice", "credit", ".py"))
    assert repaired["gate"] == "PASS" and repaired["parent"] == failure["receipt"]
    history = agent_memory.review(project)[0]
    (defect,) = history["project_defects"]
    assert defect["verified_fixes"] == 1
    assert defect["first"] == failure["receipt"]
    assert "invoice" not in json.dumps(history)
    source.write_text("def total(): return 0\n")
    again = attempt(project, path)
    assert again["gate"] == "BLOCK"
    assert agent_memory.review(project)[0]["project_defects"][0]["reopened"] == 1
    (project.active().folder / "receipt.json").write_text("{}")
    history = agent_memory.review(project)[0]
    assert history["unverified"] == 1 and not history["project_defects"][0]["reopened"]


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


def test_discovery_is_one_walk_per_request(project):
    import os
    from pathlib import Path
    from unittest.mock import patch

    from testos_cli import check_pack, pack_author

    rule, _ = pack_author.example("delivery_trace")
    rule["sources"] = ["credit.py"]
    write(project.project / check_pack.NAME, dict(format="testos-checks/1", checks=[rule]))
    with patch.object(os, "walk", wraps=os.walk) as walk:
        first = project.inspect_project()
        (project.project / "test_other.py").write_text("def test_other(): pass\n")
        second = project.inspect_project()
    assert sum(Path(call.args[0]).resolve() == project.project for call in walk.call_args_list) == 2
    assert first["tests"] == 2 and second["tests"] == 3
    assert first["guide"]["pack"]["checks"][0]["dependency_count"] == 1


def test_changed_dependencies_prioritize_the_matching_repaired_test(project):
    from unittest.mock import patch

    root = project.project
    for name in ("credit", "invoice"):
        source = root / f"{name}.py"
        source.write_text("def total():\n    return 9\n")
        # Reuse the same full suite. A later independent failure cannot reopen the first.
        _, plan = project_scope.draft(project, "requirement", goal="credit invoice")
        path = root / f"testos-{name}.json"
        write(path, plan)
        assert attempt(project, path)["gate"] == "BLOCK"
        if name == "invoice":
            assert not agent_memory.review(project)[0]["regressions"][0]["reopened"]
        source.write_text("def total():\n    return 5\n")
        assert attempt(project, None, True)["gate"] == "PASS"
    (root / "credit.py").write_text("def total():\n    return 0\n")
    with patch.object(agent_memory, "load_entry", wraps=agent_memory.load_entry) as loader:
        info = project.analyze_changes()
    assert loader.call_count == 4
    candidates = info["regression_review"]["candidates"]
    assert len(candidates) == 2
    assert candidates[0]["reason"] == "changed_failed_test" and candidates[0]["matched_tests"] == [
        1
    ]
    assert candidates[1]["reason"] == "no_proven_dependency"
    assert info["defect_review"][0]["affected"] and not info["defect_review"][1]["affected"]
    assert "credit" not in json.dumps(info)
    (root / "test_credit.py").write_text("def test_edited(): pass\n")
    revised = project.analyze_changes()
    assert "scope_changed" in {c["reason"] for c in revised["regression_review"]["candidates"]}
    assert not any(c.get("matched_tests") for c in revised["regression_review"]["candidates"])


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
