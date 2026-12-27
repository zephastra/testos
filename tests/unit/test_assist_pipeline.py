"""CLI and MCP share one local approval, verification and recovery path."""

import json
import subprocess

from test_agent_handoff import request
from test_agent_review import review
from test_agent_review import service as service
from test_check_pack import GOOD, invoke
from test_check_pack import link as link
from testos_cli import agent_kit, check_pack, connection
from testos_cli.main import app
from typer.testing import CliRunner


def test_local_journey(service, monkeypatch):
    link, fx, state = service
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)
    args = ["assist", "--project", str(link.project)]
    data = request(link)
    info = invoke(*args, "--describe")
    assert info["guide"]["journey"]["inline"]["asset"] == data["asset"]
    assert not (link.root / "suggestion.json").exists()
    assert "/things" not in json.dumps(info)
    assert invoke(*args, "--objective", "journey")["next"] == "supply_recipe"
    data["recipe"] = json.loads(data["recipe"])

    def draft(payload):
        return CliRunner().invoke(app, [*args, "--request"], input=payload)

    for bad in [
        '{"objective":"pack","objective":"journey"}',
        " " * 16385,
        json.dumps(dict(data, approve=True)),
        "[]",
    ]:
        assert draft(bad).exit_code == 2
    result = draft(json.dumps(data))
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["next"] == "review-next"
    assert not state["log"] and fx.matches()
    review(link, ["-", "y", "y", "y"])
    assert draft(json.dumps(data)).exit_code == 2
    pin = invoke(*args)["approval"]["plan"]
    failure = invoke(*args, "--plan-pin", pin, expected=1)["result"]
    assert failure["diagnostic"]["step"] == 2 and failure["gate"] == "BLOCK"
    assert fx.matches()
    state["bad"] = False
    assert invoke(*args, "--objective", "retest")["draft"]["original"] == failure["receipt"]
    review(link, ["y"])
    retest = invoke(*args, "--plan-pin", invoke(*args)["approval"]["plan"])["result"]
    assert retest["gate"] == "PASS" and retest["parent"] == failure["receipt"]
    assert len(state["log"]) == 6 and fx.matches()


def test_git_guard_and_coverage(link, monkeypatch):
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)

    def git(*cmd):
        return subprocess.check_output(["git", "-C", link.project, *cmd], text=True).strip()

    git("init", "-q")
    module = link.project / "module.py"
    module.write_text("v = 1")
    git("add", ".")
    git("-c", "user.name=Local", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
    head = git("rev-parse", "HEAD")
    args = ["assist", "--project", link.project]
    check_pack.file(link.project, 1).write_text(json.dumps(GOOD))
    assert invoke(*args)["focus"]["coverage"]["buckets"]["never_run"] == [1, 2]
    review(link, ["y", "y"])
    ci = ["ci-check", "--project", link.project, "--plan-pin", link.inspect()["plan"], "--revision"]
    for wrong in ("0" * 40, "HEAD", "short"):
        assert invoke(*ci, wrong, expected=2)["execution"] == "NOT_RUN"
    module.write_text("v = 2")
    assert invoke(*ci, head, expected=2)["execution"] == "NOT_RUN"
    assert link.inspect()["state"] == "AVAILABLE"
    module.write_text("v = 1")
    run = agent_kit.Session.run

    def dirty(*a, **kw):
        report = run(*a, **kw)
        module.write_text("v = 3")
        return report

    monkeypatch.setattr(agent_kit.Session, "run", dirty)
    changed = invoke(*ci, head, expected=2)
    assert not changed["revision_matched"] and changed["gate"] == "INCONCLUSIVE"
    assert changed["result"]["gate"] == "INCONCLUSIVE"
    assert changed["result"]["original_gate"] == "PASS"
    assert changed["result"]["receipt"] == link.result()["receipt"]
    assert invoke(*args)["focus"]["coverage"]["buckets"]["prior_pass"] == [1, 2]
    check_pack.file(link.project, 1).write_text("{}")
    check_pack.file(link.project, 2).write_text(
        check_pack.file(link.project, 2).read_text().replace("108", "109")
    )
    coverage = invoke(*args)["focus"]["coverage"]
    assert coverage["buckets"]["missing"] == [1] and coverage["buckets"]["stale"] == [2]
    assert coverage["declared"] == 2 and coverage["execution"] == "NOT_RUN"


def test_matching_revision_runs_once(link):
    def git(*cmd):
        return subprocess.check_output(["git", "-C", link.project, *cmd], text=True).strip()

    (link.project / "code.py").write_text("x=12")
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Local", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
    from testos_cli.assist import propose

    propose(link)
    review(link, ["y", "y"])
    args = [
        "ci-check",
        "--connection",
        link.root,
        "--plan-pin",
        link.inspect()["plan"],
        "--revision",
        git("rev-parse", "HEAD"),
    ]
    result = invoke(*args, expected=1)
    assert result["gate"] == "BLOCK" and result["revision_matched"]
    invoke(*args, expected=2)
