"""Project discovery, stable handoff, parallel business steps and CI."""

import json
import subprocess

import pytest
from test_agent_review import review
from test_check_pack import GOOD, invoke
from test_check_pack import link as link
from test_project_checks import evaluate
from testos_cli import check_pack, connection, delivery_check


def test_resume_after_fix_and_history(link, monkeypatch):
    root = link.bound_project()
    monkeypatch.setattr(
        connection,
        "project_link",
        lambda path: link.root if path == root else link.root.parent / "absent",
    )
    nested = root / "src"
    nested.mkdir()
    (nested / "app.py").write_text("a=1")

    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], text=True).strip()

    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Local", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    args = ["assist", "--resume", "--project", nested]
    assert invoke(*args)["next"] == "review-next"
    review(link, ["y", "y"])
    pin = invoke(*args)["approval"]["plan"]
    refused = invoke(*args, "--plan-pin", pin, "--revision", "0" * 40, expected=2)
    assert refused["execution"] == "NOT_RUN"
    failed = invoke(*args, "--plan-pin", pin, "--revision", base, expected=1)["result"]
    assert failed["gate"] == "BLOCK"
    invoke(*args, "--after-fix", "f" * 64, expected=2)
    check_pack.file(root, 1).write_text(json.dumps(GOOD))
    assert invoke(*args, "--after-fix", failed["receipt"])["next"] == "review-next"
    review(link, ["y"])
    pin = invoke(*args)["approval"]["plan"]
    passed = invoke(*args, "--plan-pin", pin)["result"]
    assert passed["parent"] == failed["receipt"] and passed["gate"] == "PASS"
    invoke(*args, "--plan-pin", pin, expected=2)
    invoke(*args, "--after-fix", passed["receipt"], expected=2)
    (nested / "app.py").write_text("a=2")
    impact = invoke("ci-check", "--project", root, "--base", base, "--history")["impact"]
    repair = impact["pack_review"][0]["last_repair"]
    assert repair["verified_retest"] == passed["receipt"] and repair["failure"] == failed["receipt"]
    assert impact["changed"] == 1 and impact["execution"] == "NOT_RUN"
    assert "app.py" not in json.dumps(impact)
    (nested / ".git").mkdir()
    invoke(*args, expected=2)


def test_review_and_run_once(link, monkeypatch, tmp_path):
    from testos_cli.main import app
    from typer.testing import CliRunner

    root = link.bound_project()
    nested = root / "sub"
    nested.mkdir()
    monkeypatch.setattr(
        connection,
        "project_link",
        lambda path: link.root if path == root else tmp_path / "absent",
    )
    args = ["assist", "--project", nested, "--resume"]
    review_args = ["review-next", "--project", str(nested), "--resume", "--run"]
    assert invoke(*args)["next"] == "review-next"
    runner = CliRunner()
    declined = runner.invoke(app, review_args, input="n\n")
    assert declined.exit_code != 0 and link.active() is None
    run = runner.invoke(app, review_args, input="y\ny\n")
    assert run.exit_code == 1, run.output[-300:]
    failed = invoke(*args)["result"]
    assert failed["gate"] == "BLOCK" and failed["receipt"] in run.output
    assert failed["after_fix"]["requires_new_approval"]
    assert runner.invoke(app, review_args, input="y\ny\n").exit_code != 0
    assert invoke(*args)["result"]["receipt"] == failed["receipt"]
    check_pack.file(root, 1).write_text(json.dumps(GOOD))
    assert invoke(*args, "--after-fix", failed["after_fix"]["receipt"])["next"] == "review-next"
    retry = runner.invoke(app, review_args, input="y\n")
    assert retry.exit_code == 0, retry.output[-300:]
    fixed = invoke(*args)["result"]
    assert fixed["parent"] == failed["receipt"] and fixed["gate"] == "PASS"
    report = tmp_path / "timeline.html"
    command = ["project-history", "--project", root, "--html", report]
    info = invoke(*command)
    assert len(info["runs"]) == 2 and len(info["regressions"]) == 1
    page = report.read_text(encoding="utf8")
    assert "同规则复测通过" in page and f"#r-{failed['receipt']}" in page
    assert f"#r-{fixed['receipt']}" in page and str(root) not in page
    invoke(*command, expected=2)
    assert page == report.read_text(encoding="utf8")
    invoke("project-history", "--project", root, "--connection", link.root, expected=2)


def test_initial_suite_is_draft_only(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "private"))
    root = tmp_path / "fresh"
    root.mkdir()
    (root / "test_first.py").write_text("def test_value(): assert True")
    info = invoke("assist", "--project", root)
    assert info["next"] == "review-next" and info["draft"]["objective"] == "project"
    assert info["execution"] == "NOT_RUN" and connection.selected(None, root).active() is None
    from testos_cli.agent_review import current_request

    assert current_request(connection.selected(None, root))[1] == info["draft"]


def test_compose_hint_draft(link, monkeypatch):
    from testos_cli import delivery_setup

    root = link.bound_project()
    (root / check_pack.NAME).unlink()
    (root / "compose.yml").write_text(
        "services:\n  internal:\n    image: postgres:18\n"
        "    environment: [SECRET_VALUE]\n  queue:\n    image: redis:7\n"
    )
    monkeypatch.setattr(
        delivery_setup, "expectation", lambda root: ([[1, 54132], [2, 54321]], 4000, "a" * 64)
    )
    setup = link.inspect_project()["guide"]["delivery_setup"]
    assert {r["observer"] for r in setup["observers"] if r["compose_hint"]} == {
        "postgresql_live_projection",
        "redis_observer",
    }
    assert "SECRET_VALUE" not in json.dumps(setup) and "54132" not in json.dumps(setup)
    preview = invoke("delivery-plan", "--from-profiles", "--connection", link.root)
    assert setup["draft"]["draft_id"] == preview["draft_id"]
    assert preview["digest"] not in json.dumps(setup)
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)
    assert invoke("delivery-plan", "--from-profiles", "--project", root) == preview
    assert not (root / check_pack.NAME).exists()


def test_join_edges(link):
    root = link.bound_project()
    (root / check_pack.NAME).unlink()
    args = [
        "delivery-plan",
        "--connection",
        link.root,
        "--operations",
        "[[10,11],[30,25],[15,42]]",
        "--deadline-ms",
        "1200",
        "--precedence",
    ]
    for bad in ("[[1,1]]", "[[3,1]]", "[[2,3],[2,3]]", "[[1,4]]", "[[1]]", "[[true,2]]"):
        invoke(*args, bad, expected=2)
    args.append("[[1,3],[2,3]]")
    invoke(*args, "--sequential", expected=2)
    ref = invoke(*args)["plan"]["checks"][0]["reference"]
    for when, want in ((20, "PASS"), (100, "INCONCLUSIVE"), (101, "BLOCK")):
        data = {
            s: dict(
                closed=True,
                until_ms=1200,
                events=[
                    dict(o, at_ms=t, success=True)
                    for o, t in zip(ref["operations"], [when, 10, 100], strict=True)
                ],
            )
            for s in delivery_check.SOURCES
        }
        gate, facts = evaluate("delivery", ref, data)
        assert gate == want
        if gate == "BLOCK":
            assert connection.trace_findings(facts)["dependencies"] == {"early": [[1, 3]]}
        rule = dict(
            index=1,
            method="delivery_trace",
            limit=0,
            require_sequence=True,
            edges=ref["precedence"],
        )
        row = dict(index=1, gate=gate, facts=facts)
        assert check_pack.judge([rule], [row]) == gate
        facts["sequence"]["edges"] = [[1, 2], [2, 3]]
        with pytest.raises(ValueError):
            check_pack.judge([rule], [row])


def test_network_faults_and_join_starters(tmp_path):
    joined = tmp_path / "join"
    invoke("plugins", "scaffold", joined, "--starter", "delivery_join")
    example = invoke("plugins", "test", joined)
    assert example["checks"][0]["sequence"]["early"] == [2]
    folder = tmp_path / "tcp"
    invoke("plugins", "scaffold", folder, "--starter", "network_recovery")
    assert invoke("plugins", "review", folder)["examples"] == "NOT_RUN"
    ref = check_pack.manifest(folder).checks[0].reference
    for dedup, gate in [(False, "BLOCK"), (True, "PASS")]:
        result, facts = evaluate("outage", ref, dict(retry=True, deduplicate=dedup))
        assert result == gate and facts["cleaned"]
        assert [row["reply"] for row in facts["trials"]] == ["closed", "late"]
        assert all(
            row["probe"] == 1 and row["effects"] == (1 if dedup else 2) for row in facts["trials"]
        )
    assert evaluate("outage", ref, dict(retry=False, deduplicate=True))[0] == "INCONCLUSIVE"


def test_repeated_short_slowdowns():
    baseline = dict(requests=20, valid=True, failed=0, p95_us=100, profile="c" * 64)
    ref = dict(windows=1440, baseline=baseline, max_consecutive=1)
    windows = [dict(baseline, p95_us=110 if i % 100 == 0 else 100) for i in range(1440)]
    data = dict(samples=windows, closed=True)
    assert evaluate("sustained", ref, data)[0] == "PASS"
    gate, facts = evaluate("sustained", dict(ref, max_slow_windows=14), data)
    assert gate == "BLOCK" and facts["slow_episodes"] == 15 and facts["slow_streak"] == 1
    assert facts["last_slow"] == 1401
    windows.pop()
    assert evaluate("sustained", ref, data)[0] == "INCONCLUSIVE"


def test_route_sweep():
    pytest.importorskip("mujoco")
    from test_agent_progress import GOOD as safe
    from testos_cli import pack_author, trace_check

    ref = pack_author.example("route_trace")[0]["reference"]
    late = dict(ref, checkpoints=[dict(ref["checkpoints"][0], deadline=120)])
    scope = trace_check.Limits(
        format="trace-check/1", kind="sweep", limit=2, reference="ref.json", candidate="sample.json"
    )
    facts = trace_check.observe(scope, dict(cases=[ref, late, dict(ref, mass_g=1800)]), safe)
    assert facts["failed_cases"] == [2, 3] and facts["route_cases"] == [1, 2, 3]
    assert trace_check.verdict(scope, facts) == "BLOCK"
    facts["route_cases"] = [1, 3]
    assert trace_check.verdict(scope, facts) == "INCONCLUSIVE"
    normal = trace_check.observe(scope, dict(cases=[ref, dict(ref, seed=555)]), safe)
    assert trace_check.verdict(scope, normal) == "PASS"
