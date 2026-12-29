import json

import pytest
from test_agent_review import review, suggest
from testos_cli import agent_memory, agent_relay, check_pack, connection
from testos_cli.local_retest import write

PROFILE = "a" * 64
MANIFEST = {
    "format": "testos-checks/1",
    "checks": [
        dict(
            method="reconcile_trace",
            limit=0,
            reference=dict(records=[dict(key=7, before=80, after=70, movements=[-10])]),
        ),
        dict(
            method="latency_trace",
            required=False,
            limit=10,
            reference=dict(profile=PROFILE, requests=100, failed=0, p95_us=100, valid=True),
        ),
    ],
}
BAD = dict(
    closed=True,
    records=[dict(key=7, before=80, after=70)],
    events=[dict(key=7, change=-10), dict(key=7, change=-10), dict(key=7, change=10)],
)
GOOD = dict(BAD, events=BAD["events"][:1])


@pytest.fixture
def link(tmp_path, monkeypatch):
    root = tmp_path / "case"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    connection.start(tmp_path / "link", root)
    write(root / check_pack.NAME, MANIFEST)
    write(check_pack.file(root, 1), BAD)
    write(check_pack.file(root, 2), dict(MANIFEST["checks"][1]["reference"], p95_us=108))
    return connection.operator(tmp_path / "link")


def choice(link):
    guide = link.inspect_project()["guide"]
    assert "movements" not in json.dumps(guide)
    return guide["choices"][0]["arguments"]


def invoke(*args, expected=0):
    from testos_cli.main import app
    from typer.testing import CliRunner

    out = CliRunner().invoke(app, list(map(str, args)))
    assert out.exit_code == expected, (out.output[-350:], out.exception)
    if expected in (0, 3) or out.output.startswith("{"):
        return json.loads(out.output.strip().splitlines()[-1])


def test_scaffold(tmp_path):
    path = tmp_path / "pack"
    data = invoke("plugins", "scaffold", path)
    assert data["execution"] == "NOT_RUN" and all(r["ready"] for r in data["checks"])
    assert (path / "schema.json").is_file()
    invoke("plugins", "scaffold", path, expected=2)
    assert data == invoke("plugins", "validate", path)
    check_pack.file(path, 1).write_text("{}")
    invalid = invoke("plugins", "validate", path, expected=2)
    assert invalid["checks"][0]["next_step"] == "check_observation_schema"
    manifest = path / check_pack.NAME
    doc = json.loads(manifest.read_text())
    doc["checks"][0]["version"] = "999"
    manifest.write_text(json.dumps(doc))
    invoke("plugins", "validate", path, expected=2)
    doc["checks"][0].update(version="1", method="shell")
    manifest.write_text(json.dumps(doc))
    invoke("plugins", "validate", path, expected=2)


def test_bound_sources(link):
    root = link.project
    src = root / "maths.py"
    src.write_text("def number(): return 1\n")
    doc = json.loads(json.dumps(MANIFEST))
    doc["checks"][1]["sources"] = [src.name]
    (root / check_pack.NAME).write_text(json.dumps(doc))

    def refresh():
        pack = check_pack.manifest(root)
        code = check_pack.code_id(pack.checks[1], check_pack.inventory(root, pack))
        check_pack.file(root, 2).write_text(
            json.dumps(dict(revision=code, data=doc["checks"][1]["reference"]))
        )

    refresh()
    check_pack.file(root, 1).write_text(json.dumps(GOOD))
    assert choice(link)["operations"] == [1, 2]
    suggest(link, **choice(link))
    review(link, ["y", "y"])
    assert agent_relay.advance(link, True)["gate"] == "PASS"
    assert choice(link)["operations"] == [1]
    src.write_text("def number(): return 2\n")
    args = choice(link)
    assert args["operations"] == [1, 2]
    assert link.propose_test_plan(**args)["status"] == "NEEDS_INPUT"
    refresh()
    assert suggest(link, **choice(link))["status"] == "DRAFT"
    review(link, ["y", "y"])
    src.write_text("def number(): return 3\n")
    with pytest.raises((ValueError, KeyError, OSError)):
        agent_relay.advance(link, True)


def test_interrupted(link, monkeypatch):
    import os
    import time
    from pathlib import Path

    old = os.replace

    def interrupt(source, target):
        if Path(target).name == "active.json":
            raise OSError("simulate interruption")
        return old(source, target)

    assert invoke("relay", "--connection", link.root, "--wait-seconds", "1", expected=3)[
        "timed_out"
    ]
    suggest(link, **choice(link))
    with monkeypatch.context() as m:
        m.setattr(os, "replace", interrupt)
        review(link, ["y", "y"], False)
    assert link.active() is None
    stranded = {p for p in link.root.iterdir() if p.is_dir() and len(p.name) == 64}
    assert stranded
    review(link, ["y", "y"])
    assert all(p.is_dir() and not (p / "claimed.json").exists() for p in stranded)
    assert agent_relay.advance(link, True, deadline=time.monotonic() - 1)["stop"] == "wait_timeout"
    assert agent_relay.advance(link, True)["gate"] == "BLOCK"
    assert agent_relay.advance(link, True)["execution"] == "NOT_RUN"


def test_profiles(link):
    import asyncio
    import os
    import tomllib
    from pathlib import Path

    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from testos_cli import agent_handoff

    for name in connection.CLIENTS:
        info = invoke(
            "setup",
            "--project",
            link.project,
            "--connection",
            link.root,
            "--quick",
            "--client",
            name,
        )
        assert list(info["profiles"]) == [name] and info["pack"]["checks"]
        assert Path(info["profiles"][name]).is_file()

    async def role(client, expected, tool, args):
        data = invoke("relay", "--connection", link.root, "--client", client)
        assert data["next_role"] == expected
        text = Path(data["profile"]).read_text(encoding="utf-8")
        if client == "codex":
            server = tomllib.loads(text)["mcp_servers"]["testos"]
        elif client == "workbuddy":
            server = json.loads(text)["mcpServers"]["testos"]
        else:
            server = json.loads(text)["mcp"]["servers"]["testos"]
        cfg = StdioServerParameters(
            **server, env={"TESTOS_PROJECT_HOME": os.environ["TESTOS_PROJECT_HOME"]}
        )
        async with stdio_client(cfg) as streams, ClientSession(*streams) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == agent_handoff.TOOLS[
                expected
            ]
            if expected == "runner":
                inspected = await session.call_tool("inspect_test", {})
                assert json.loads(inspected.content[0].text)["state"] == "AVAILABLE"
            reply = await session.call_tool(tool, args)
            assert json.loads(reply.content[0].text).get("state") != "UNVERIFIED"
            assert not reply.isError, reply.content
            if expected == "reviewer":
                answer = json.loads(reply.content[0].text)
                assert answer["parent"] == data["parent"] != answer["receipt"] == data["receipt"]
        return data

    first = asyncio.run(role("codex", "planner", "propose_test_plan", choice(link)))
    review(link, ["y", "y"])
    with pytest.raises(ValueError, match="Stale"):
        agent_relay.advance(link, True, expected=first["handoff"])
    asyncio.run(role("workbuddy", "runner", "run_test", {}))
    failed = link.result()
    assert failed["gate"] == "BLOCK"
    asyncio.run(role("openclaw", "repair", "propose_retest", {}))
    check_pack.file(link.project, 1).write_text(json.dumps(GOOD))
    review(link, ["y"])
    ok = agent_relay.advance(link, True)
    final = asyncio.run(role("workbuddy", "reviewer", "test_result", {}))
    assert (
        final["receipt"] == ok["receipt"]
        and ok["parent"] == failed["receipt"]
        and final["gate"] == "PASS"
    )


def test_sustained():
    from test_agent_progress import plan
    from testos_cli import trace_check

    baseline = MANIFEST["checks"][1]["reference"]
    scope = trace_check.Limits.model_validate(plan("sustained", 10))
    ref = dict(baseline=baseline, windows=4, max_consecutive=1)

    def check(times, closed=True):
        windows = dict(samples=[dict(baseline, p95_us=n) for n in times], closed=closed)
        return trace_check.verdict(scope, trace_check.observe(scope, ref, windows))

    assert check([150, 120, 100, 100]) == "BLOCK"
    assert check([111, 110, 111, 100]) == "PASS"
    assert check([110, 109]) == "INCONCLUSIVE"
    assert check([110] * 4, False) == "INCONCLUSIVE"


def test_process_exit_after_claim(link):
    import subprocess
    import sys

    suggest(link, **choice(link))
    review(link, ["y", "y"])
    script = """
import os,sys
from pathlib import Path
from testos_cli import connection,agent_relay,check_pack
def crash(*args,**kwargs):
    os._exit(47)
link=connection.operator(Path(sys.argv[1]))
check_pack.perform=crash
agent_relay.advance(link,True)
"""
    proc = subprocess.run([sys.executable, "-I", "-c", script, str(link.root)], timeout=45)
    assert proc.returncode == 47
    from testos_cli.assist import propose

    status = propose(link)
    assert status["next"] == "operator_review" and "Do not retry" in status["focus"]["recovery"]
    for _ in range(2):
        info = agent_relay.advance(link, True)
        assert info["state"] == "CLAIMED_UNKNOWN"
        assert not info["replay_allowed"] and info["checkpoint"] == "awaiting_receipt"
        assert info["execution"] == "NOT_RUN" and info["recovery"] == "verify_effects_no_replay"
    assert not link.active().folder.exists()


def test_unaudited_receipt_stays_unknown(link):
    suggest(link, **choice(link))
    review(link, ["y", "y"])
    session = link.active()
    assert session.run()["gate"] == "BLOCK"
    audit = next(p for p in session.root.glob("*.json") if len(p.stem) == 32)
    audit.rename(audit.with_suffix(".unavailable"))
    for _ in range(2):
        status = agent_relay.advance(link, True)
        assert status["checkpoint"] == "unaudited_result"
        assert status["state"] == "CLAIMED_UNKNOWN" and status["execution"] == "NOT_RUN"
        assert "receipt" not in status and not status["replay_allowed"]


def test_pointer_sharing_violation_does_not_repeat_grant(link, monkeypatch):
    import os
    from pathlib import Path

    replace = os.replace
    calls = []

    def locked(src, dest):
        if Path(dest).name == "active.json":
            calls.append(src)
            if len(calls) == 1:
                error = PermissionError()
                error.winerror = 5
                raise error
        return replace(src, dest)

    monkeypatch.setattr(os, "replace", locked)
    suggest(link, **choice(link))
    review(link, ["y", "y"])
    assert len(calls) == 2 and calls[0] == calls[1]
    assert len(list(link.root.glob("*/grant.json"))) == 1
    assert link.inspect()["state"] == "AVAILABLE"


def test_soak():
    from test_agent_progress import BUDGET, plan, resources
    from testos_cli import trace_check

    scope = trace_check.Limits.model_validate(plan("endurance", 100))
    ref = dict(BUDGET, high_rss_bytes=125, max_high_ms=300)

    def judge(candidate):
        facts = trace_check.observe(scope, ref, candidate)
        return trace_check.verdict(scope, facts)

    assert judge(resources(8)) == "BLOCK"
    assert judge(resources()) == "PASS"
    data = resources(8)
    data["samples"][6]["rss_bytes"] = 100
    assert judge(data) == "PASS"
    data["samples"].pop(5)
    assert judge(data) == "INCONCLUSIVE"


def test_physics():
    pytest.importorskip("mujoco")
    from test_agent_progress import ARENA, plan
    from test_agent_progress import GOOD as control
    from testos_cli import trace_check

    scope = trace_check.Limits.model_validate(plan("sweep", 2))
    same = dict(cases=[ARENA, ARENA])
    with pytest.raises(ValueError):
        trace_check.validate_reference(scope, same)
    varied = dict(cases=[ARENA, dict(ARENA, seed=51, obstacle_y_mm=180)])
    ok = trace_check.observe(scope, varied, control)
    assert trace_check.verdict(scope, ok) == "PASS"
    ok["trials"].pop()
    assert trace_check.verdict(scope, ok) == "INCONCLUSIVE"
    varied["cases"][1]["obstacle_y_mm"] = 380
    failed = trace_check.observe(scope, varied, control)
    assert trace_check.verdict(scope, failed) == "BLOCK" and failed["failed_cases"] == [2]
    failed["failed_cases"] = []
    assert trace_check.verdict(scope, failed) == "INCONCLUSIVE"


def test_pack(link):
    args = choice(link)
    result = suggest(link, **dict(args, operations=[2]))
    assert result["selected"] == [1, 2] and not result["omitted"]
    review(link, ["y", "y"])
    fail = agent_relay.advance(link, True)
    assert fail["gate"] == "BLOCK"
    report = link.result()
    assert report["failed_checks"] == [1]
    assert report["pack"][0]["facts"]["first"] == [dict(position=1, reasons=["event_sequence"])]
    assert "movements" not in json.dumps(report)
    check_pack.file(link.project, 1).write_text(json.dumps(GOOD))
    suggest(link, tool="propose_retest")
    review(link, ["y"])
    ok = agent_relay.advance(link, True)
    assert ok["parent"] == fail["receipt"] and ok["gate"] == "PASS"
    check_pack.file(link.project, 2).write_text(
        json.dumps(dict(MANIFEST["checks"][1]["reference"], p95_us=115))
    )
    assert choice(link)["operations"] == [1, 2]
    assert (
        link.analyze_changes()["regression_review"]["candidates"][0]["reason"]
        == "changed_check_inputs"
    )
    assert agent_memory.review(link)[0]["regressions"][0]["failure"] == fail["receipt"]


def test_filtered_retest(link):
    args = choice(link)
    selected = suggest(link, **dict(args, operations=[1]))
    assert selected["omitted"] == [2]
    review(link, ["y", "y"])
    assert agent_relay.advance(link, True)["gate"] == "BLOCK"
    saved = link.result()
    assert [row["index"] for row in saved["pack"]] == [1]
    suggest(link, tool="propose_retest")
    relaxed = json.loads(json.dumps(MANIFEST))
    relaxed["checks"][0]["reference"]["records"][0]["movements"] = [-10, -10, 10]
    (link.project / check_pack.NAME).write_text(json.dumps(relaxed))
    review(link, [], False)
    assert link.result() == saved


def test_no_bypass(link):
    args = choice(link)
    for invalid in ([], [3], [2, 2], [True]):
        assert link.propose_test_plan(**dict(args, operations=invalid))["status"] == "NEEDS_INPUT"
    assert link.propose_test_plan(**dict(args, asset="0" * 64))["status"] == "NEEDS_INPUT"
    assert suggest(link, **args)["status"] == "DRAFT"
    check_pack.file(link.project, 1).write_text(json.dumps(GOOD))
    review(link, [], False)
    assert not link.active()
    assert agent_relay.advance(link)["stop"] == "stale_suggestion"


def test_incomplete(link):
    check_pack.file(link.project, 1).write_text("{}")
    assert suggest(link, **choice(link))["status"] == "DRAFT"
    review(link, ["y", "y"])
    assert agent_relay.advance(link, True)["gate"] == "INCONCLUSIVE"
