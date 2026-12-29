"""Exercise the same review, receipt, and impact contracts from the short entry point."""

import json
import subprocess
from pathlib import Path

import pytest
from test_agent_review import review
from test_check_pack import GOOD, invoke
from test_check_pack import link as link
from testos_cli import agent_memory, check_pack, connection, pack_author


def test_brief_keeps_review_boundary_and_picks(link, monkeypatch):
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)
    args = ["assist", "--project", link.project]
    short = invoke(*args, "--brief")
    full = invoke(*args, "--describe")
    assert short["guide"]["actions"] == full["guide"]["actions"]
    assert short["guide"]["total_actions"] == len(full["guide"]["actions"])
    assert short["history"]["latest"] is None
    assert short["execution"] == "NOT_RUN" and short["release"] == "UNDECIDED"
    assert not link.active() and "draft" not in short
    pick = short["guide"]["actions"][0]["pick"]
    for arg in (["--describe"], ["--pick", pick], ["--request"]):
        invoke(*args, "--brief", *arg, expected=2)
    assert not link.active()
    assert invoke(*args, "--pick", pick)["next"] == "review-next"
    review(link, ["y", "y"])
    assert invoke(*args, "--brief")["focus"]["action"] == "inspect_approval"
    pin = invoke(*args)["approval"]["plan"]
    failure = invoke(*args, "--plan-pin", pin, expected=1)["result"]
    brief = invoke(*args, "--brief")
    assert brief["history"]["latest"]["receipt"] == failure["receipt"]
    assert brief["history"]["latest"]["gate"] == "BLOCK"
    assert brief["focus"]["next_tool"] == "test_result"
    assert brief["execution"] == "NOT_RUN"


def test_discovered_pick_is_a_reviewable_draft(link):
    from test_agent_review import suggest
    from testos_cli.agent_review import current_request

    action = link.inspect_project(brief=True)["guide"]["actions"][0]
    assert suggest(link, pick=action["pick"]) == link.propose_test_plan(**action["arguments"])
    assert current_request(link)[0]["args"] == {"pick": action["pick"]}
    assert not link.active()
    with pytest.raises(ValueError):
        link.propose_test_plan(pick=action["pick"], operations=[1])
    with pytest.raises(ValueError):
        link.propose_test_plan(pick="a" * 64)
    check_pack.file(link.project, 1).rename(link.project / "unavailable")
    with pytest.raises(ValueError):
        current_request(link)
    assert not link.active()


def test_assist_repair(link, monkeypatch):
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)
    args = ["assist", "--project", link.project]
    result = invoke(*args)
    assert result["draft"]["selected"] == [1, 2]
    assert result["next"] == "review-next" and not link.active()
    review(link, ["y", "y"])
    pin = invoke(*args)["approval"]["plan"]
    invoke(*args, "--plan-pin", "0" * 64, expected=2)
    failed = invoke(*args, "--plan-pin", pin, expected=1)["result"]
    assert failed["gate"] == "BLOCK"
    invoke(*args, "--plan-pin", pin, expected=2)
    assert invoke(*args)["result"]["receipt"] == failed["receipt"]
    check_pack.file(link.project, 1).write_text(json.dumps(GOOD))
    assert invoke(*args, "--objective", "retest")["draft"]["original"] == failed["receipt"]
    review(link, ["y"])
    new = invoke(*args)["approval"]["plan"]
    assert invoke(*args, "--plan-pin", new)["result"]["gate"] == "PASS"
    summary = invoke(*args)
    assert summary["result"]["parent"] == failed["receipt"]
    assert summary["quality"]["changes"][0]["block_delta"] == -1


def test_assist_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "private"))
    project = tmp_path / "blank"
    project.mkdir()
    args = ["assist", "--project", project]
    assert invoke(*args)["execution"] == "NOT_RUN"
    assert invoke(*args, "--objective", "missing")["next"] == "choose_scope"
    assert not connection.selected(None, project).active()
    assert not list(project.iterdir())


def test_git_base(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", tmp_path, *args], text=True).strip()

    git("init", "-q")
    folder = tmp_path / "part"
    folder.mkdir()
    (tmp_path / "outside.py").write_text("a=0")
    (folder / "source.py").write_text("b=2")
    (folder / "test_use.py").write_text("import source\ndef test_value(): assert source.b==2")
    (folder / "test_other.py").write_text("def test_other(): assert True")
    git("add", ".")
    git("-c", "user.name=Local", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    (folder / "source.py").write_text("b=3")
    args = ["ci-check", "--project", folder, "--base"]
    data = invoke(*args, base)
    assert data["impact"]["changed"] == 1
    assert data["impact"]["selected"] == 1 and data["impact"]["tests"] == 2
    assert "source.py" not in json.dumps(data) and data["execution"] == "NOT_RUN"
    for bad in ("HEAD", "0" * 40, "--exec"):
        invoke(*args, bad, expected=2)
    invoke(*args, base, "--plan-pin", "a" * 64, expected=2)


def test_quality_keeps_unknowns():
    runs = [
        dict(rules="one", gate="PASS"),
        dict(rules="two", gate="BLOCK"),
        dict(rules="one", gate="INCONCLUSIVE"),
    ]
    info = agent_memory.quality(runs, 1, 2)
    assert info["comparable"] == 1 and info["unverified"] == 1
    assert info["changes"][0]["inconclusive"] == 1
    assert info["changes"][0]["passes"] == 0


def test_explicit_long_budget(tmp_path):
    args = [
        "sample-process",
        1,
        tmp_path / "absent",
        "f" * 64,
        "--samples",
        1440,
        "--interval-ms",
        60000,
    ]
    invoke(*args, expected=2)
    assert invoke(*args, "--budget-seconds", 86400)["scheduled_ms"] == 86340000
    assert not (tmp_path / "absent").exists()
    invoke(*args, "--budget-seconds", 86401, expected=2)


def test_dwell_drift_and_latency():
    pytest.importorskip("mujoco")
    from test_agent_progress import GOOD as forces
    from test_project_checks import evaluate

    ref = pack_author.example("route_trace")[0]["reference"]
    point = ref["checkpoints"][0]
    normal = dict(ref, checkpoints=[dict(point, dwell_ticks=4)])
    assert evaluate("route", normal, forces)[0] == "PASS"
    for contract in [
        dict(normal, drift_y_mn=40),
        dict(normal, latency_ticks=50),
        dict(ref, checkpoints=[dict(point, dwell_ticks=40)]),
    ]:
        assert evaluate("route", contract, forces)[0] == "BLOCK"
