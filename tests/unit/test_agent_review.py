"""Cross-layer checks with isolated local HTTP, database and real stdio transport."""

import asyncio
import json
import os
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from testos_cli import agent_review, api_flow, connection, local_fixture
from testos_cli.agent_proposal import PROPOSAL
from testos_cli.guided import Reads
from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner


def schema(**fields):
    return {
        "content": {
            "application/json": {
                "schema": dict(
                    type="object",
                    required=list(fields),
                    properties={k: dict(type=v) for k, v in fields.items()},
                )
            }
        }
    }


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    project = tmp_path / "source"
    project.mkdir()
    (project / "outputs").mkdir()
    seed = tmp_path / "initial.db"
    with closing(sqlite3.connect(seed)) as db:
        db.execute(
            "CREATE TABLE things (num INTEGER PRIMARY KEY, qty INTEGER, cost INTEGER DEFAULT 1)"
        )
        db.commit()
    saved = local_fixture.create(project, seed, local_fixture.create(project, seed, "")["digest"])
    fx = local_fixture.Fixture(project, saved["fixture"])
    state = dict(log=[], bad=True, spill=False, unexpected=False)

    class Handler(BaseHTTPRequestHandler):
        def handle_request(self):
            state["log"].append((self.command, self.path))
            html = self.path in {"/", "/two"}
            out = {"id": 7, "qty": 9}
            if not html:
                if self.command in {"POST", "PATCH"}:
                    data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with closing(sqlite3.connect(fx.work)) as db:
                    if self.command == "POST":
                        if not state.get("omit"):
                            db.execute("INSERT INTO things(num,qty) VALUES (7,?)", (data["qty"],))
                        if state["spill"]:
                            (project / "outputs" / "unexpected").write_text("residue")
                        if state["unexpected"]:
                            out["id"] = 8
                    if self.command == "PATCH":
                        if "wait" in state:
                            slot = state["wait"].wait()
                            if state.get("reject_duplicate") and slot:
                                self.send_response(409)
                                self.send_header("Content-Type", "application/json")
                                self.send_header("Content-Length", "2")
                                self.end_headers()
                                self.wfile.write(b"{}")
                                return
                        db.execute("UPDATE things SET qty=?", (1 if state["bad"] else data["qty"],))
                        if state.get("price"):
                            db.execute("UPDATE things SET cost=2")
                    if self.command == "DELETE":
                        db.execute("DELETE FROM things")
                    db.commit()
                if publish := state.get("publish"):
                    publish(self.command)
            page = (
                b'<!DOCTYPE html><html lang="en"><title>Example</title>'
                b'<main><h1>Demo</h1><a href="/two">next</a>'
                b'<label>Flag<input type="checkbox"></label></main></html>'
            )
            payload = page if html else json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if html else "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_PATCH = do_POST = do_DELETE = handle_request

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            response = {"200": schema(id="integer", qty="integer")}
            contract = {
                "openapi": "3.0.0",
                "paths": {
                    "/things": {
                        "post": dict(requestBody=schema(qty="integer"), responses=response)
                    },
                    "/things/{id}": {
                        "parameters": [{"in": "path", "name": "id", "schema": {"type": "integer"}}],
                        "get": dict(responses=response),
                        "patch": dict(requestBody=schema(qty="integer"), responses=response),
                        "delete": dict(responses=response),
                    },
                },
            }
            write(project / "openapi.json", contract)
            path = tmp_path / "link"
            connection.start(path, project)
            link = connection.operator(path)
            write(path / "target.json", dict(connection=link.pin, origin=origin))
            yield link, fx, state
        finally:
            server.shutdown()
            thread.join()


def suggest(link, tool="propose_test_plan", **args):
    reads = Reads(link.root, {tool: getattr(link, tool)}, schemas={"propose_test_plan": PROPOSAL})
    result = reads.read(tool, args)
    agent_review.remember(link, tool, args, result, reads.last_audit)
    return result


def review(link, answers, success=True):
    result = CliRunner().invoke(
        app,
        ["review-next", "--connection", str(link.root)],
        input="\n".join(map(str, answers)) + "\n",
    )
    assert (result.exit_code == 0) == success, (result.output[-500:], result.exception)
    return result


def inputs():
    return [
        "outputs",
        3,
        "insert things num=7 qty=3",
        "id",
        7,
        "id",
        "",
        9,
        "update things num=7 qty=9",
        "id",
        "",
        "delete things num=7 qty=9",
        "y",
        "y",
    ]


def test_flow_and_linked_regression(service):
    link, fx, state = service
    assert suggest(link, objective="flow")["catalog"][0]["method"] == "POST"
    draft = suggest(link, objective="flow", operations=[1, 2, 3, 4])
    assert "/things" not in json.dumps(draft)
    review(link, inputs())
    assert state["log"] == []
    assert link.run()["state"] == "INSPECT_FIRST"
    assert link.inspect()["methods"] == ["flow"]
    failed = link.run()
    assert failed["gate"] == "BLOCK" and failed["diagnostic"]["step"] == 3
    assert failed["diagnostic"]["reason"] == "database"
    assert failed["stages"][0]["steps"][-1]["status"] == "NOT_RUN"
    assert fx.matches() and not fx.pending.exists()
    assert len(state["log"]) == 3 and "/things" not in json.dumps(failed)
    state["bad"] = False
    suggest(link, "propose_retest")
    review(link, ["y"])
    assert link.inspect()["previous"] == failed["receipt"]
    passed = link.run()
    assert passed["gate"] == "PASS" and passed["stages"][0]["recovery"] == "RESTORED"
    assert len(state["log"]) == 7 and fx.matches()
    candidate = link.analyze_changes()["regression_review"]["candidates"][0]
    suggest(link, objective="regression", asset=candidate["asset"])
    review(link, ["y"])
    assert link.inspect()["previous"] == passed["receipt"]
    assert link.run()["gate"] == "PASS"
    evidence = link.active().folder / "flow.json"
    evidence.write_text("{}")
    with pytest.raises(ValueError):
        link.result()


@pytest.mark.parametrize("fault", ["unexpected", "spill"])
def test_unapproved_id_or_files_stop_flow(service, fault):
    link, fx, state = service
    state[fault] = True
    suggest(link, objective="flow", operations=[1, 2, 3, 4])
    review(link, inputs())
    link.inspect()
    report = link.run()
    assert len(state["log"]) == 1 and fx.matches()
    if fault == "spill":
        assert report["gate"] == "BLOCK" and report["diagnostic"]["category"] == "recovery_required"
        assert report["stages"][0]["steps"][0]["files"]["added"] == 1
        assert link.propose_retest()["state"] == "RECOVERY_REQUIRED"
    else:
        assert report["gate"] == "INCONCLUSIVE" and report["diagnostic"]["step"] == 2


def test_scope_and_decline(service):
    link, fx, state = service
    with pytest.raises(ValueError):
        link.propose_test_plan("flow", operations=[1, 99])
    with pytest.raises(ValueError):
        link.propose_test_plan("flow", operations=[2, 1])
    suggest(link, objective="flow", operations=[1, 2, 3, 4])
    review(link, [*inputs()[:-2], "n"], False)
    assert not link.active()
    assert not list(link.project.glob("testos-*.json"))
    spec = link.project / "openapi.json"
    spec.write_text(spec.read_text().replace("things", "entries"))
    review(link, [], False)
    assert not link.active() and state["log"] == []
    with pytest.raises(ValueError):
        api_flow.Step.model_validate(
            dict(method="GET", body={"a": 1}, check=dict(path="/", fields=dict(id="integer")))
        )


def test_review_from_real_stdio(service):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    link, fx, state = service
    connection.setup(link.project, link.root)
    profile = read(link.root / "workbuddy.json")["mcpServers"]["testos"]

    async def exchange():
        async with (
            stdio_client(StdioServerParameters(**profile)) as io,
            ClientSession(*io) as client,
        ):
            await client.initialize()
            brief = await client.call_tool("inspect_project", {"brief": True})
            assert not brief.isError, brief.content[0].text
            record = json.loads(brief.content[0].text)
            assert record["format"] == "agent-brief/1" and record["execution"] == "NOT_RUN"
            assert "journey" not in record["guide"]
            assert (await client.call_tool("inspect_project", {"brief": "yes"})).isError
            answer = await client.call_tool(
                "propose_test_plan", dict(objective="flow", operations=[1, 2, 3, 4])
            )
            assert not answer.isError and "NEEDS_INPUT" in answer.content[0].text
            assert "/things" not in answer.content[0].text

    asyncio.run(exchange())
    review(link, inputs())
    assert link.inspect()["methods"] == ["flow"]
    assert state["log"] == []


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="needs Chromium")
def test_observed_browser_steps(service):
    link, _, state = service
    for goal in ("discover", "expand", "interact"):
        draft = suggest(link, objective=goal)
        assert draft["status"] == "DRAFT", draft
        if goal == "interact":
            assert draft["checks"] >= 1
            assert draft["catalog"][0]["kind"] == "checkbox"
        if goal != "discover":
            assert "/two" not in json.dumps(draft)
            with pytest.raises(ValueError):
                link.propose_test_plan(goal, asset="0" * 64, operations=[1])
            with pytest.raises(ValueError):
                link.propose_test_plan(goal, asset=draft["source"], operations=[1, 1])
            selected = suggest(link, objective=goal, asset=draft["source"], operations=[1])
            assert selected["selected"] == [1]
            if goal == "interact":
                assert selected["checks"] == 1
        review(link, ["y", "y"])
        link.inspect()
        result = link.run()
        assert result["gate"] == "PASS", result
    assert any(path == "/two" for _, path in state["log"])
    assert all(method == "GET" for method, _ in state["log"])


def test_empty_link_stale_audit_and_changed_fixture(service):
    link, fx, state = service
    review(link, [], False)
    suggest(link, objective="flow", operations=[1, 2, 3, 4])
    request = link.root / "suggestion.json"
    original = read(request)
    request.write_text(json.dumps(dict(original, created=0)))
    review(link, [], False)
    request.write_text(json.dumps(original))
    audit = link.root / original["audit"]
    record = read(audit)
    record["record"]["result_digest"] = "0" * 64
    audit.write_text(json.dumps(record))
    review(link, [], False)
    assert not link.active()
    suggest(link, objective="flow", operations=[1, 2, 3, 4])
    review(link, inputs())
    (link.project / "outputs" / "change").write_text("external")
    link.inspect()
    outcome = link.run()
    assert outcome["state"] == "FAILED" and outcome["gate"] == "INCONCLUSIVE"
    assert link.run() == outcome
    assert not state["log"] and fx.matches()


def test_operator_handles_csv_and_replay(service):
    link, _, _ = service
    for name, qty in [("reference", 2), ("observed", 1)]:
        (link.project / (name + ".csv")).write_text(f"key,qty\nA,{qty}\n")
    suggest(link, objective="data")
    review(link, ["reference.csv", "observed.csv", "key", "y", "y"])
    link.inspect()
    assert link.run()["gate"] == "BLOCK"
    (link.project / "observed.csv").write_text("key,qty\nA,2\n")
    suggest(link, "propose_retest")
    review(link, ["y"])
    link.inspect()
    assert link.run()["gate"] == "PASS"


def test_untrusted_operation_and_incomplete_setup(service):
    link, _, state = service
    spec = link.project / "openapi.json"
    doc = read(spec)
    doc["paths"]["/things"]["post"]["security"] = [{"account": []}]
    spec.write_text(json.dumps(doc))
    options = link.propose_test_plan("flow")
    assert "POST" not in [op["method"] for op in options["catalog"]]
    assert not link.active() and not state["log"]


@pytest.mark.parametrize("fault", ["bad", "price"])
def test_parallel_review_and_linked_retest(service, fault):
    from threading import Barrier

    from testos_cli import agent_plan, managed_sequence

    link, fx, state = service
    state["wait"] = Barrier(2, timeout=4)
    state.update(bad=fault == "bad", price=fault == "price")
    reply = suggest(link, objective="sequence")
    assert reply["candidates"][0]["operations"] == [1, 2, 3, 2, 4]
    assert "things" not in json.dumps(reply)
    args = dict(objective="sequence", operations=[1, 3, 4], parallel_step=2)
    suggest(link, **args)
    answers = [
        "outputs",
        3,
        "insert things num=7 qty=3",
        2,
        0,
        "id",
        7,
        9,
        "update things num=7 qty=9",
        1,
        "id",
        7,
        "delete things num=7 qty=9",
    ]
    review(link, [*answers, "n"], False)
    assert not link.active() and not state["log"]
    result = review(link, [*answers, "y", "y"])
    assert "HTTP 409" in result.output and not state["log"]
    plan = read(link.project / Path(link.active().ticket["plan"]).name)
    assert plan["format"] == "agent-plan/3"
    for version in ["agent-plan/1", "agent-plan/2"]:
        with pytest.raises(ValueError):
            agent_plan.Plan.model_validate(dict(plan, format=version)).order()
    seq = plan["sequence"]
    for change in [dict(workers=5), dict(conflicts=2), dict(source=2), dict(workers=True)]:
        with pytest.raises(ValueError):
            managed_sequence.Sequence.model_validate(
                dict(seq, steps=[seq["steps"][0], dict(seq["steps"][1], **change)])
            )
    with pytest.raises(ValueError):
        managed_sequence.Sequence.model_validate(
            dict(seq, steps=[dict(seq["steps"][0], workers=4)] * 4)
        )
    with pytest.raises(ValueError):
        managed_sequence.Sequence.model_validate(dict(seq, observer="mysql"))
    link.inspect()
    report = link.run()
    assert report["gate"] == "BLOCK" and report["diagnostic"]["failed_tables"] == [1]
    assert report["diagnostic"]["overlap_observed"] and len(state["log"]) == 3
    assert report["stages"][0]["steps"][2]["status"] == "NOT_RUN"
    assert fx.matches() and not fx.pending.exists()
    state[fault] = False
    suggest(link, "propose_retest")
    review(link, ["y"])
    assert link.inspect()["previous"] == report["receipt"]
    assert link.run()["gate"] == "PASS" and fx.matches()
    assert link.analyze_changes()["regression_review"]["candidates"]
    evidence = link.active().folder / "flow.json"
    raw = read(evidence)
    raw["steps"][1]["batch"]["overlap_ns"] = 0
    evidence.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        link.result()


@pytest.mark.parametrize("mode", ["missing", "conflict", "extra", "uncertain", "ambiguous"])
def test_parallel_evidence_is_required(service, monkeypatch, mode):
    from testos_cli import managed_sequence as seq
    from testos_cli import state_check

    link, fx, state = service
    cfg = seq.Sequence.model_validate(
        dict(
            fixture=fx.manifest["id"],
            origin=read(link.root / "target.json")["origin"],
            steps=[
                dict(
                    method="POST",
                    workers=2,
                    conflicts=1 if mode == "conflict" else 0,
                    check=dict(path="/things", fields={"id": "integer"}),
                    effects=[dict(table="things", change="insert", row=dict(num=7, qty=4))],
                ),
                dict(
                    method="GET",
                    check=dict(
                        path="/things/{id}",
                        previous_id="id",
                        allowed_ids=[7],
                        fields={"id": "integer"},
                    ),
                ),
            ],
        )
    )

    def measure(workers, invoke):
        for i in range(workers):
            invoke(i)
        return [
            state_check.Interval(
                worker=i,
                start=i * 2,
                end=i * 2 + (1 if mode == "missing" else 5),
                completed=not (mode == "uncertain" and i == 1),
            )
            for i in range(workers)
        ]

    def request(_client, _origin, _path, _step, row):
        i = len(state["log"])
        state["log"].append(i)
        if i == 0:
            with closing(sqlite3.connect(fx.work)) as db:
                db.execute("INSERT INTO things VALUES (7,4,1)")
                if mode == "extra":
                    db.execute("INSERT INTO things VALUES (8,5,1)")
                db.commit()
        if i == 1 and mode == "conflict":
            row.update(status="BLOCK", reason="http_status", http_status=409)
            return {}
        row["http_status"] = 200
        return {"id": 8 if i == 1 and mode == "ambiguous" else 7}

    monkeypatch.setattr(state_check, "measure_batch", measure)
    monkeypatch.setattr(api_flow, "request", request)
    report = seq.run(link.project, cfg, seq.bind(link.project, cfg))
    if mode == "conflict":
        assert report["gate"] == "PASS" and len(state["log"]) == 3
        assert report["steps"][0]["calls"][1] == dict(status="CONFLICT", http_status=409)
    else:
        assert len(state["log"]) == 2
        assert report["gate"] == ("BLOCK" if mode == "extra" else "INCONCLUSIVE")
    assert fx.pending.exists() == (mode == "uncertain")
    if mode == "uncertain":
        assert report["recovery"] == "REQUIRED"
        fx.recover(fx.recover("")["digest"])
    assert fx.matches()


def test_only_operator_selects_database_and_budget(service):
    from testos_cli import flow_observer

    link, _, state = service
    for args in [
        dict(objective="sequence", operations=[1, 2], parallel_step=2),
        dict(objective="flow", operations=[1, 3], parallel_step=1),
        dict(objective="sequence", operations=[1, 3], parallel_step=True),
        dict(objective="sequence", operations=[1, 3], parallel_step=3),
    ]:
        with pytest.raises(ValueError):
            link.propose_test_plan(**args)
    for fields in [["id", "credentials"], ["id;"], ["id", "id"], ["id", "ID"]]:
        with pytest.raises(ValueError):
            flow_observer.Observer(
                project=str(link.project),
                engine="mysql",
                port=3306,
                database="testos_local",
                origin="http://127.0.0.1:27000",
                user="readonly",
                password_file="unused",
                tables={"people": fields},
            ).query()
    assert not state["log"]


def test_sequence_proposal_via_stdio(service):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    link, _, state = service
    connection.setup(link.project, link.root)
    profile = read(link.root / "workbuddy.json")["mcpServers"]["testos"]

    async def session():
        async with (
            stdio_client(StdioServerParameters(**profile)) as io,
            ClientSession(*io) as client,
        ):
            await client.initialize()
            answer = await client.call_tool(
                "propose_test_plan",
                dict(objective="sequence", operations=[1, 3, 4], parallel_step=2),
            )
            assert not answer.isError and "parallel_step" in answer.content[0].text
            assert "/things" not in answer.content[0].text

    asyncio.run(session())
    _, reply, _ = agent_review.current_request(link)
    assert reply["parallel_step"] == 2 and not state["log"] and not link.active()
