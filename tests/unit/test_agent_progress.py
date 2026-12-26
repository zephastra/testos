"""Local acceptance checks across setup, roles, process sampling, physics and retest."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_agent_review import review, suggest
from testos_cli import agent_memory, agent_relay, connection, trace_check
from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner

ARENA = {
    "seed": 37,
    "jitter_mm": 1,
    "target_x_mm": 1000,
    "target_y_mm": 0,
    "obstacle_x_mm": 500,
    "obstacle_y_mm": 0,
    "radius_mm": 100,
    "ticks": 400,
    "max_speed_mm_s": 1200,
    "stop_mm_s": 5,
}
BAD = {
    "forces": [
        {"ticks": 100, "x_mn": 1000, "y_mn": 0},
        {"ticks": 100, "x_mn": -1000, "y_mn": 0},
        {"ticks": 200, "x_mn": 0, "y_mn": 0},
    ]
}
GOOD = {
    "forces": [
        {"ticks": 100, "x_mn": 0, "y_mn": 400},
        {"ticks": 100, "x_mn": 1000, "y_mn": -400},
        {"ticks": 100, "x_mn": -1000, "y_mn": -400},
        {"ticks": 100, "x_mn": 0, "y_mn": 400},
    ]
}
PROFILE = "b" * 64
BUDGET = dict(
    profile=PROFILE,
    warmup_ms=100,
    min_duration_ms=800,
    max_gap_ms=110,
    peak_rss_bytes=1000,
    thread_growth=1,
    handle_growth=2,
)


def resources(delta=0):
    return dict(
        profile=PROFILE,
        complete=True,
        single_process=True,
        samples=[
            dict(elapsed_ms=i * 100, rss_bytes=100 + i * delta, threads=3, handles=10)
            for i in range(10)
        ],
    )


@pytest.fixture
def linked(tmp_path, monkeypatch):
    root = tmp_path / "case"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    connection.start(tmp_path / "link", root)
    return connection.operator(tmp_path / "link")


def check(args, exit_code=0):
    res = CliRunner().invoke(app, args)
    assert res.exit_code == exit_code, (res.output[-500:], res.exception)
    return json.loads(res.output)


def test_quick_and_market(linked, tmp_path):
    link = linked
    opts = ["--connection", str(link.root)]
    args = ["setup", "--quick", "--project", str(link.project), *opts]
    first = check(args)
    assert first == check(args) and first["execution"] == "NOT_RUN"
    assert all(Path(p).is_file() for p in first["profiles"].values())
    all_methods = link.list_capabilities()["capabilities"]
    assert all(row["contract"]["requires_review"] for row in all_methods)
    assert (
        check(["plugins", "search", "mujoco", "--kind", "template", *opts])[0]["plan"]["unit"]
        == "mm"
    )
    lock = tmp_path / "lock.json"
    opts += ["--kind", "method", "--lockfile", str(lock)]
    check(["plugins", "lock", *opts])
    data = read(lock)
    assert str(tmp_path) not in json.dumps(data)
    assert check(["plugins", "verify", *opts])["status"] == "MATCH"
    data["entries"]["resources_trace"]["version"] = "99"
    lock.write_text(json.dumps(data))
    assert check(["plugins", "verify", *opts], 2)["changed"] == ["resources_trace"]
    assert not link.active()


def test_read_process(tmp_path):
    pytest.importorskip("psutil")
    path = tmp_path / "live.json"
    proc = subprocess.Popen(
        [getattr(sys, "_base_executable", sys.executable), "-c", "import time;time.sleep(10)"]
    )
    try:
        args = [
            "sample-process",
            str(proc.pid),
            str(path),
            PROFILE,
            "--samples",
            "10",
            "--interval-ms",
            "60",
        ]
        assert check(args)["status"] == "PREVIEW" and not path.exists()
        live = check([*args, "--confirm"])
        assert live["status"] == "RECORDED"
        data = read(path)
        assert data["complete"] and len(data["samples"]) == 10
        assert set(data["samples"][0]) == {"elapsed_ms", "rss_bytes", "threads", "handles"}
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    path = tmp_path / "lost.json"
    args[2] = str(path)
    assert check([*args, "--confirm"], 2)["status"] == "INCOMPLETE"
    assert not read(path)["complete"]


def test_launcher_is_not_workload(tmp_path):
    pytest.importorskip("psutil")
    path = tmp_path / "launcher.json"
    cmd = (
        "import subprocess,sys; p=subprocess.Popen([sys.executable,'-c',"
        "'import time;time.sleep(2)']); print(1,flush=True); p.wait()"
    )
    with subprocess.Popen([sys.executable, "-c", cmd], stdout=subprocess.PIPE) as proc:
        assert proc.stdout.readline().strip() == b"1"
        args = ["sample-process", str(proc.pid), str(path), PROFILE, "--confirm"]
        result = check(args, 2)
        assert result["reason"] == "children_detected_select_worker"
        assert not read(path)["complete"]
    scope = trace_check.Limits.model_validate(plan("resources", 5))
    for record in [read(path), dict(resources(), single_process=False)]:
        assert (
            trace_check.verdict(scope, trace_check.observe(scope, BUDGET, record)) == "INCONCLUSIVE"
        )


def plan(kind, limit):
    return dict(
        format="trace-check/1",
        kind=kind,
        limit=limit,
        reference="reference.json",
        candidate="trace.json",
    )


@pytest.mark.parametrize(
    "kind,ref,bad,good,limit",
    [("resources", BUDGET, resources(8), resources(), 15), ("mujoco", ARENA, BAD, GOOD, 2)],
)
def test_relay(linked, kind, ref, bad, good, limit):
    if kind == "mujoco":
        pytest.importorskip("mujoco")
    link = linked
    path = link.project
    write(path / "testos.json", plan(kind, limit))
    write(path / "reference.json", ref)
    write(path / "trace.json", bad)
    with agent_relay.exclusive(link.root), pytest.raises(OSError):
        agent_relay.advance(link, True)
    initial = agent_relay.advance(link)
    assert initial["next_role"] == "planner" and initial == agent_relay.advance(link)
    assert suggest(link, objective="trace")["status"] == "DRAFT"
    assert agent_relay.advance(link, True)["stop"] == "review_next" and not link.active()
    review(link, ["y", "y"])
    assert agent_relay.advance(link)["next_role"] == "runner"
    failed = agent_relay.advance(link, True)
    assert failed["gate"] == "BLOCK" and failed["next_role"] == "repair"
    assert agent_relay.advance(link, True)["execution"] == "NOT_RUN"
    assert agent_relay.advance(link, max_retries=0)["stop"] == "retry_limit"
    (path / "trace.json").write_text(json.dumps(good))
    suggest(link, tool="propose_retest")
    assert agent_relay.advance(link)["stop"] == "review_next"
    review(link, ["y"])
    assert agent_relay.advance(link, True, 0)["stop"] == "retry_limit"
    passed = agent_relay.advance(link, True)
    assert passed["next_role"] == "reviewer" and passed["gate"] == "PASS"
    assert passed["parent"] == failed["receipt"] and passed["retries"] == 1
    assert agent_memory.review(link)[0]["regressions"][0]["failure"] == failed["receipt"]
    (path / "trace.json").write_text(json.dumps(bad))
    suggest(link, tool="propose_retest")
    review(link, ["y"])
    repeated = agent_relay.advance(link, True)
    assert repeated["stop"] == "retry_limit" and repeated["gate"] == "BLOCK"
    history = agent_memory.review(link)[0]
    assert history["regressions"][0]["reopened"]
    assert history["trends"][-1]["baseline"] == passed["receipt"]
    assert history["trends"][-1]["delta"]
    assert link.analyze_changes()["regression_review"]["candidates"][0]["reopened"]


def test_missing_runtime(linked, monkeypatch):
    from testos_cli import capability_catalog

    monkeypatch.setattr(capability_catalog, "compatibility", lambda item: dict(compatible=False))
    write(linked.project / "testos.json", plan("mujoco", 2))
    assert linked.propose_test_plan(objective="trace")["missing"] == ["compatible_mujoco_runtime"]
    assert not linked.active()


def test_quick_local_link(tmp_path, monkeypatch):
    home = tmp_path / "home"
    root = tmp_path / "case"
    root.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "private"))
    monkeypatch.chdir(root)
    setup = check(["setup", "--quick"])
    assert check(["setup", "--quick"]) == setup
    assert check(["relay", "--project", "."])["next_role"] == "planner"
    assert check(["trace-plan", "resources", "400", "--project", "."])["status"] == "DRAFT"
    assert check(["setup", "--quick"])["state"] == "NEEDS_APPROVAL"


def test_modified_relay(linked):
    result = agent_relay.advance(linked)
    (Path(result["profiles"]) / "codex.toml").write_text("invalid")
    with pytest.raises(ValueError):
        agent_relay.advance(linked)


def test_gaps_and_limits():
    scope = trace_check.Limits.model_validate(plan("resources", 25))

    def gate(data):
        return trace_check.verdict(scope, trace_check.observe(scope, BUDGET, data))

    assert gate(resources()) == "PASS"
    for field in ["handles", "threads", "rss_bytes"]:
        data = resources()
        for row in data["samples"][-3:]:
            row[field] += 50
        assert gate(data) == "BLOCK"
    for data in [dict(resources(), profile="a" * 64), dict(resources(), complete=False), {}]:
        assert gate(data) == "INCONCLUSIVE"
    data = resources()
    del data["samples"][3]
    assert gate(data) == "INCONCLUSIVE"


def test_physics_bounds():
    pytest.importorskip("mujoco")
    scope = trace_check.Limits.model_validate(plan("mujoco", 2))
    facts = trace_check.observe(scope, ARENA, BAD)
    assert facts["contacts"] > 0 and facts["missed_deadline"] and facts["replays"] == 2
    assert facts == trace_check.observe(scope, ARENA, BAD)
    assert trace_check.verdict(scope, trace_check.observe(scope, ARENA, GOOD)) == "PASS"
    assert (
        trace_check.verdict(
            scope, trace_check.observe(scope, dict(ARENA, max_speed_mm_s=100), GOOD)
        )
        == "BLOCK"
    )
    for candidate in [dict(GOOD, xml="untrusted"), dict(forces=GOOD["forces"][:2])]:
        assert (
            trace_check.verdict(scope, trace_check.observe(scope, ARENA, candidate))
            == "INCONCLUSIVE"
        )
