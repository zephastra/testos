"""Exercise the developer connection with real, isolated engines."""

import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli import agent_plan, connection
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint


@pytest.fixture
def site():
    state = {"total": 2, "requests": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state["requests"] += 1
            is_page = self.path == "/"
            content = (
                b"<!DOCTYPE html><html lang='en'><title>Test</title>"
                b"<main><h1>Ready</h1></main></html>"
                if is_page
                else json.dumps(
                    {
                        "amount": state["total"],
                        "items": [
                            {"n": 1},
                            {"n": 3 if state.get("drift") and state["requests"] == 2 else 2},
                        ],
                    }
                ).encode()
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if is_page else "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port), state
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def link(tmp_path, monkeypatch):
    project = tmp_path / "source"
    project.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    path = tmp_path / "link"
    connection.start(path, project)
    return connection.operator(path)


def grant(link, retry=False):
    preview = connection.publish(link, None, retry, None, False)
    connection.publish(link, None, retry, preview["approval_digest"], False)
    assert link.run()["state"] == "INSPECT_FIRST"
    return link.inspect()


def api(origin):
    return dict(origin=origin, steps=[dict(path="/totals", expect={"amount": 3})])


def test_change_selection_and_fallback(link):
    import shutil
    import subprocess

    if not shutil.which("git"):
        pytest.skip("requires git")
    project = link.project
    for name in ("first", "other"):
        (project / f"{name}.py").write_text("value = 5\n")
        (project / f"test_{name}.py").write_text(
            f"import {name}\ndef test_value(): assert {name}.value == 5\n"
        )
    for args in [
        ("init",),
        ("add", "."),
        (
            "-c",
            "user.name=Local",
            "-c",
            "user.email=local@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "baseline",
        ),
    ]:
        subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)
    (project / "first.py").write_text("value = 6\n")
    result = link.analyze_changes()
    assert result["mode"] == "targeted" and result["selected"] == 1
    assert result["selected_tests"][0]["dependency_edges"] == 1 and "first.py" not in json.dumps(
        result
    )
    (project / "other.py").unlink()
    result = link.analyze_changes()
    assert result["mode"] == "full" and result["selected"] == 2 and result["reasons"]
    assert not link.active()


def contract(link):
    schema = dict(type="object", required=["amount"], properties=dict(amount=dict(type="integer")))
    op = dict(responses={"200": {"content": {"application/json": dict(schema=schema)}}})
    write(
        link.project / "openapi.json",
        dict(openapi="3.0.1", paths={"/totals": {"get": op}, "/change": {"post": op}}),
    )


def test_draft_from_contract_and_missing_input(link, site):
    from testos_cli.main import app
    from typer.testing import CliRunner

    origin, state = site
    contract(link)
    cli = CliRunner()
    args = ["draft-plan", "api", "--connection", str(link.root)]
    missing = cli.invoke(app, args)
    assert missing.exit_code == 2 and json.loads(missing.stdout)["missing"] == ["loopback_origin"]
    assert not (link.project / "testos.json").exists()
    args.extend(["--origin", origin, "--get-step", "1"])
    draft = cli.invoke(app, args)
    assert draft.exit_code == 0 and json.loads(draft.stdout)["saved"]
    assert cli.invoke(app, args).exit_code == 2
    assert read(link.project / "testos.json")["api"]["steps"] == [
        dict(path="/totals", fields={"amount": "integer"})
    ]
    assert not state["requests"] and not link.active()
    grant(link)
    assert link.run()["gate"] == "PASS"


def test_generated_plan_review_and_unchanged_contract(link, site):
    from testos_cli.main import app
    from typer.testing import CliRunner

    origin, state = site
    contract(link)
    cli = CliRunner()
    args = ["--connection", str(link.root)]
    assert cli.invoke(app, ["setup", *args, "--origin", origin]).exit_code == 0
    draft = link.propose_test_plan("api", 1)
    assert origin not in json.dumps(draft) and "amount" not in json.dumps(draft)
    assert draft["status"] == "DRAFT" and not draft["saved"]
    review = ["review-plan", draft["selection"], *args]
    assert cli.invoke(app, review).exit_code == 0
    assert not link.active() and not state["requests"]
    assert cli.invoke(app, [*review, "--confirm"], input="n\n").exit_code != 0
    assert not list(link.project.glob("testos-*.json"))
    assert cli.invoke(app, [*review, "--confirm"], input="y\ny\n").exit_code == 0
    assert not state["requests"] and link.inspect()["state"] == "AVAILABLE"
    assert link.run()["gate"] == "PASS" and state["requests"] == 1
    schema = link.project / "openapi.json"
    schema.write_text(schema.read_text().replace("totals", "other"))
    assert cli.invoke(app, review).exit_code != 0


def test_reviewed_regression_after_switch_and_tamper(link, site):
    from testos_cli import agent_memory
    from testos_cli.main import app
    from typer.testing import CliRunner

    origin, state = site
    state["total"] = 1
    path = link.project / "testos.json"
    write(path, dict(format="agent-plan/1", api=api(origin)))
    grant(link)
    failed = link.run()
    assert failed["gate"] == "BLOCK"
    state["total"] = 3
    grant(link, True)
    fixed = link.run()
    assert fixed["gate"] == "PASS"
    history = link.inspect_project()["history"]
    assert history["verified"] == 2 and history["total_regressions"] == 1
    assert origin not in json.dumps(history) and "/totals" not in json.dumps(history)
    asset = history["regressions"][0]
    assert asset["failure"] == failed["receipt"] and asset["verified_retest"] == fixed["receipt"]
    parent = link.active().folder
    grant(link)
    assert link.run()["gate"] == "PASS"
    cli = CliRunner()
    args = ["run-regression", asset["id"], "--connection", str(link.root)]
    preview = cli.invoke(app, args)
    assert preview.exit_code == 0, preview.output
    pin = json.loads(preview.output)["approval_digest"]
    assert state["requests"] == 3
    assert cli.invoke(app, [*args, "--approve", pin]).exit_code == 0
    assert link.run()["state"] == "INSPECT_FIRST"
    assert link.inspect()["previous"] == fixed["receipt"]
    assert link.run()["gate"] == "PASS" and state["requests"] == 4
    path.write_text(path.read_text().replace('"amount": 3', '"amount": 1'))
    assert cli.invoke(app, args).exit_code != 0
    (parent / "receipt.json").write_text("{}")
    report, assets = agent_memory.review(link)
    assert not assets and report["unverified"] >= 1 and cli.invoke(app, args).exit_code != 0


def test_assistant_selection_survives_client_change(link, site):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from testos_cli.main import app
    from typer.testing import CliRunner

    origin, state = site
    state["total"] = "wrong-type"
    contract(link)
    cli = CliRunner()
    args = ["--connection", str(link.root)]
    assert cli.invoke(app, ["setup", *args, "--origin", origin]).exit_code == 0

    async def actions(server, requests):
        results = []
        async with (
            stdio_client(StdioServerParameters(**server)) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            for name, params in requests:
                result = await client.call_tool(name, params)
                assert not result.isError
                text = result.content[0].text
                assert all(
                    v not in text for v in [origin, "wrong-type", "/totals", str(link.project)]
                )
                results.append(json.loads(text))
        return results

    first = read(link.root / "workbuddy.json")["mcpServers"]["testos"]
    other = read(link.root / "openclaw.json")["mcp"]["servers"]["testos"]
    (draft,) = asyncio.run(
        actions(first, [("propose_test_plan", dict(objective="api", get_step=1))])
    )
    assert (
        cli.invoke(
            app, ["review-plan", draft["selection"], *args, "--confirm"], input="y\ny\n"
        ).exit_code
        == 0
    )
    assert state["requests"] == 0
    _, failed = asyncio.run(actions(first, [("inspect_test", {}), ("run_test", {})]))
    assert failed["gate"] == "BLOCK"
    state["total"] = 10
    grant(link, True)
    _, fixed, history = asyncio.run(
        actions(other, [("inspect_test", {}), ("run_test", {}), ("inspect_project", {})])
    )
    assert fixed["gate"] == "PASS" and state["requests"] == 2
    asset = history["history"]["regressions"][0]
    assert asset["failure"] == failed["receipt"] and asset["verified_retest"] == fixed["receipt"]


def test_live_stdio_eight_tools(link, site):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    origin, state = site
    contract(link)
    profile = read(link.root / "workbuddy.json")["mcpServers"]["testos"]

    async def visit():
        async with (
            stdio_client(StdioServerParameters(**profile)) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "inspect_project",
                "list_capabilities",
                "analyze_changes",
                "propose_test_plan",
                "inspect_test",
                "run_test",
                "test_result",
                "propose_retest",
            }

            async def call(name, **args):
                response = await client.call_tool(name, args)
                assert not response.isError, response
                text = response.content[0].text
                assert (
                    "amount" not in text
                    and "/totals" not in text
                    and origin not in text
                    and str(link.project) not in text
                )
                return json.loads(text)

            assert (await call("list_capabilities"))["limits"]["attempts"] == 1
            assert (await call("inspect_project"))["candidate_gets"] == 1
            assert (await call("analyze_changes"))["execution"] == "NOT_RUN"
            draft = await call("propose_test_plan", objective="api", get_step=1)
            assert draft["gets"] == [dict(step=1, required_types=["integer"])]
            assert (await client.call_tool("propose_test_plan", dict(approve=True))).isError
            assert not state["requests"] and not (link.project / "testos.json").exists()
            write(link.project / "testos.json", dict(format="agent-plan/1", api=api(origin)))
            grant(link)
            assert (await call("run_test"))["state"] == "INSPECT_FIRST"
            assert (await call("inspect_test"))["methods"] == ["api"]
            before = await call("run_test")
            assert before["gate"] == "BLOCK" and before == await call("test_result")
            assert before["diagnostic"]["step"] == 1
            assert before["stages"][0]["steps"][0]["failures"] == [dict(check="value", position=1)]
            suggestion = await call("propose_retest")
            assert suggestion["original"] == before["receipt"] and state["requests"] == 1
            state["total"] = 3
            grant(link, True)
            assert (await call("inspect_test"))["previous"] == before["receipt"]
            assert (await call("run_test"))["gate"] == "PASS" and state["requests"] == 2

    asyncio.run(visit())


@pytest.mark.parametrize("drift", [False, True])
def test_record_contract_and_repeat_read(link, site, drift):
    origin, state = site
    state["drift"] = drift
    rules = dict(
        kind="json-records", path=["items"], columns={"n": "integer"}, unique=["n"], min_rows=2
    )
    step = dict(path="/items", fields={"items": "array"})
    records = [dict(step=1, rules=rules), dict(step=2, rules=rules, same_as=1)]
    plan = dict(
        format="agent-plan/1", api=dict(origin=origin, steps=[step, step, step]), records=records
    )
    file = link.project / "testos.json"
    write(file, plan)
    grant(link)
    result = link.run()
    assert result["gate"] == ("BLOCK" if drift else "PASS")
    assert state["requests"] == (2 if drift else 3)
    steps = result["stages"][0]["steps"]
    assert steps[1]["records"]["difference"]["unexpected"] == int(drift)
    assert steps[2]["status"] == ("NOT_RUN" if drift else "PASS")
    assert "items" not in json.dumps(result)
    records[1]["same_as"] = 2
    file.write_text(json.dumps(plan))
    with pytest.raises(ValueError):
        agent_plan.perform(file, link.root / "unknown", None, None, None)


def test_json_lines_difference_and_recheck(link):
    file = link.project / "testos.json"
    write(
        file,
        dict(
            reference="expected.ndjson",
            export="actual.ndjson",
            rules=dict(kind="json-lines", columns=dict(id="integer", ok="boolean"), unique=["id"]),
        ),
    )
    (link.project / "expected.ndjson").write_text('{"id":1,"ok":true}\n')
    actual = link.project / "actual.ndjson"
    actual.write_text('{"id":1,"ok":false}\n')
    grant(link)
    failed = link.run()
    assert failed["gate"] == "BLOCK" and failed["difference"]["changed_by_column"] == [0, 1]
    actual.write_text('{"id":1,"ok":true}\n')
    grant(link, True)
    assert link.run()["gate"] == "PASS"


def test_repeated_state_detects_duplicate_effects_and_rechecks(link):
    import shutil
    import sqlite3
    from contextlib import closing

    root = link.project
    ref = root / "expected"
    ref.mkdir()
    with closing(sqlite3.connect(ref / "storage.db")) as db:
        db.executescript(
            "CREATE TABLE totals(id INTEGER PRIMARY KEY, value INTEGER);"
            "INSERT INTO totals VALUES(1, 8);"
        )
    shutil.copytree(ref, root / "once")
    repeated = root / "again"
    shutil.copytree(ref, repeated)
    with closing(sqlite3.connect(repeated / "storage.db")) as db:
        db.executescript("UPDATE totals SET value=value+8;")
    (repeated / "extra.log").write_text("hidden")
    write(
        root / "testos.json",
        dict(
            format="state-check/2",
            reference="expected",
            candidate="once",
            repeated="again",
            database="storage.db",
            keys=dict(totals=["id"]),
        ),
    )
    grant(link)
    failed = link.run()
    assert failed["gate"] == "BLOCK" and failed["database"]["tables"][0]["changed"] == 0
    assert failed["replay"]["database"]["tables"][0]["changed"] == 1
    assert failed["replay"]["files"]["added"] == 1 and "extra.log" not in json.dumps(failed)
    (repeated / "extra.log").unlink()
    shutil.copyfile(ref / "storage.db", repeated / "storage.db")
    grant(link, True)
    assert link.run()["gate"] == "PASS"


def test_concurrent_replay_with_and_without_deduplication(link):
    import shutil
    import sqlite3
    from contextlib import closing
    from threading import Barrier

    from testos_cli.main import app
    from testos_cli.state_check import record_batch
    from typer.testing import CliRunner

    root = link.project
    ref = root / "expected"
    ref.mkdir()
    with closing(sqlite3.connect(ref / "store.db")) as db:
        db.executescript(
            "CREATE TABLE ledger(id INTEGER PRIMARY KEY,n INTEGER);INSERT INTO ledger VALUES(1,10);"
        )
    shutil.copytree(ref, root / "once")
    again = root / "again"
    trace = root / "batch.json"
    args = [
        "draft-plan",
        "state",
        "--connection",
        str(link.root),
        "--reference",
        "expected",
        "--candidate",
        "once",
        "--repeated",
        "again",
        "--database",
        "store.db",
        "--table-key",
        "ledger.id",
        "--workers",
        "2",
    ]
    written = CliRunner().invoke(app, args)
    assert written.exit_code == 0, written.output
    for duplicate in (True, False):
        barrier = Barrier(2, timeout=5)
        shutil.copytree(ref, again, dirs_exist_ok=True)

        def operation(index, barrier=barrier, duplicate=duplicate):
            with closing(sqlite3.connect(again / "store.db")) as db:
                barrier.wait()
                if duplicate:
                    db.execute("UPDATE ledger SET n=n+10 WHERE id=1")
                else:
                    db.execute("INSERT OR IGNORE INTO ledger VALUES(1,10)")
                db.commit()

        record_batch(again, 2, operation, trace)
        grant(link, retry=not duplicate)
        outcome = link.run()
        assert outcome["batch"]["overlap_ns"] > 0
        assert outcome["gate"] == ("BLOCK" if duplicate else "PASS")
        trace.rename(root / ("failed-batch.json" if duplicate else "fixed-batch.json"))


def test_approved_failure_stops_later_steps(link, site):
    origin, state = site
    plan = dict(
        format="agent-plan/1", api=api(origin), ui=dict(origin=origin, pages=["/"], pixels=True)
    )
    # No local browser required to exercise fail-fast ordering.
    from unittest.mock import patch

    with patch(
        "testos_cli.local_verification.browser_pin", return_value=({"version": "test"}, "unused")
    ):
        write(link.project / "testos.json", plan)
        grant(link)
        result = link.run()
    assert result["diagnostic"]["unrun"] == ["ui"] and result["gate"] == "BLOCK"
    assert state["requests"] == 1


def test_mismatched_objective_and_local_options_rejected(link):
    from testos_cli.agent_proposal import propose

    with pytest.raises(ValueError):
        propose(link.project, "project", users=4, save=True)
    assert not (link.project / "testos.json").exists()


def test_agent_draft_data(link):
    from testos_cli.agent_proposal import propose

    for path in ("reference.csv", "actual.csv"):
        (link.project / path).write_text("code,value\n003,15\n")
    draft = propose(
        link.project,
        "data",
        reference="reference.csv",
        candidate="actual.csv",
        key="code",
        save=True,
    )
    assert draft["saved"]
    grant(link)
    assert link.run()["gate"] == "PASS"


def test_real_api_pin_and_retest(link, site):
    origin, state = site
    file = link.project / "testos.json"
    plan = dict(format="agent-plan/1", api=api(origin))
    write(file, plan)
    grant(link)
    assert not state["requests"]
    failed = link.run()
    assert failed["gate"] == "BLOCK" and failed == link.result() == link.run()
    assert (
        state["requests"] == 1
        and "amount" not in json.dumps(failed)
        and origin not in json.dumps(failed)
    )
    previous = link.active().folder
    plan["api"]["steps"][0]["expect"]["amount"] = 2
    file.write_text(json.dumps(plan))
    with pytest.raises(Exception, match="Check plan"):
        connection.publish(link, None, True, None, False)
    file.write_text(json.dumps(dict(format="agent-plan/1", api=api(origin))))
    state["total"] = 3
    assert grant(link, True)["previous"] == failed["receipt"]
    succeeded = link.run()
    assert succeeded["gate"] == "PASS" and state["requests"] == 2
    assert fingerprint(read(previous / "receipt.json")) == failed["receipt"]
    (link.active().folder / "api.json").write_text("{}")
    with pytest.raises(ValueError):
        link.result()


def test_invalid_scope(link, site):
    origin, state = site
    for index, spec in enumerate(
        [
            {},
            dict(api=api("https://invalid.example")),
            dict(project="yes"),
            dict(
                api=api(origin), ui=dict(pages=["/"], origin="http://127.0.0.1:1111", pixels=True)
            ),
            dict(
                load=dict(profile="steady", url=origin + "/", marker="ready", users=12, seconds=5)
            ),
            dict(ui=dict(pages=["/"], origin=origin, pixels=True, discover=True)),
        ]
    ):
        file = link.project / f"{index}.json"
        write(file, dict(format="agent-plan/1", **spec))
        with pytest.raises(ValueError):
            agent_plan.perform(file, link.root / "out", None, None, None)
    assert not state["requests"]


def test_project_retest_freezes_tests(link):
    file = link.project / "testos.json"
    write(file, dict(format="agent-plan/1", project=True))
    test = link.project / "test_calculator.py"
    test.write_text("from calculator import number\n\ndef test_total():\n    assert number == 3\n")
    source = link.project / "calculator.py"
    source.write_text("number = 2\n")
    grant(link)
    failed = link.run()
    assert failed["gate"] == "BLOCK" and failed["stages"][0]["failed_cases"] == [1]
    source.write_text("number = 3\n")
    test.write_text(test.read_text() + "# changed\n")
    with pytest.raises(Exception, match="Check plan"):
        connection.publish(link, None, True, None, False)
    test.write_text(test.read_text().split("#")[0])
    grant(link, True)
    assert link.run()["gate"] == "PASS"


async def run_via_stdio(link):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    profile = read(link.root / "workbuddy.json")["mcpServers"]["testos"]
    keys = ("TESTOS_PROJECT_HOME", "K6_BIN", "PLAYWRIGHT_BROWSERS_PATH")
    env = {key: os.environ[key] for key in keys if key in os.environ}
    async with (
        stdio_client(StdioServerParameters(**profile, env=env)) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        await client.call_tool("inspect_test", {})
        response = await client.call_tool("run_test", {})
        assert not response.isError
        return json.loads(response.content[0].text)


@pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1"
    or os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1"
    or not os.getenv("K6_BIN"),
    reason="local Chromium + k6",
)
@pytest.mark.parametrize("segments,expected", [(1, "PASS"), (2, "INCONCLUSIVE")])
def test_real_combined_engines(link, site, segments, expected):
    pytest.importorskip("mcp")
    origin, state = site
    state["total"] = 3
    write(
        link.project / "testos.json",
        dict(
            format="agent-plan/1",
            api=api(origin),
            ui=dict(origin=origin, pages=["/"], pixels=True),
            load=dict(
                profile="steady" if segments == 1 else "soak",
                url=origin + "/",
                marker="Ready",
                users=1,
                seconds=4,
                segments=segments,
                p95_ms=2000 if segments == 1 else None,
            ),
        ),
    )
    grant(link)
    assert not state["requests"]
    result = asyncio.run(run_via_stdio(link))
    assert result["gate"] == expected, result
    if segments > 1:
        assert result["diagnostic"]["category"] == "latency_not_assessed"
    assert [s["gate"] for s in result["stages"]] == ["PASS", "PASS", expected]
    assert result["stages"][-1]["requests"] > 0 and result == link.result()
    shots = list(link.active().folder.rglob("*.png"))
    assert shots
    shots[0].write_bytes(b"bad")
    with pytest.raises(ValueError):
        link.result()
