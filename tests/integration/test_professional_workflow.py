"""Desktop review -> isolated drivers -> scoped MCP reader, with no model or customer service."""

import asyncio
import json
import os
import sqlite3
import subprocess
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli.mcp_server import create_server
from testos_cli.professional import dispatch
from testos_cli.project_history import home


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "example"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    (root / "module.py").write_text("private_label = 5")
    return root


def reader(project, name, **binding):
    pytest.importorskip("mcp")
    server = create_server(project=project, local_only=True, **binding)
    tools = asyncio.run(server.list_tools())
    assert [t.name for t in tools] == [name] and tools[0].annotations.readOnlyHint
    assert not tools[0].inputSchema["properties"]
    _, result = asyncio.run(server.call_tool(name, {}))
    assert str(project) not in json.dumps(result) and "private_label" not in json.dumps(result)
    return result


def test_agent_inventory_boundary(project):
    counts = reader(project, "inspect_local_project")
    assert counts["execution"] == "NOT_RUN" and counts["sources"]
    for fields in [
        dict(measurement="bad", local_only=True),
        dict(measurement="bad"),
        dict(local_only=True, verification="bad", verification_sha="bad", retest_grant="bad"),
    ]:
        with pytest.raises(ValueError):
            create_server(project=project, **fields)
    for action in ("load_run", "verify_run", "discover_run"):
        with pytest.raises(ValueError):
            dispatch(project, dict(root=str(project), action=action))
        with pytest.raises(ValueError):
            dispatch(
                project,
                dict(
                    root=str(project), action=action.replace("_run", "_preview"), approved="f" * 64
                ),
            )


@contextmanager
def service():
    hits = []

    class Pages(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header(
                "Content-Type", "text/html" if self.path == "/" else "application/json"
            )
            self.end_headers()
            self.wfile.write(
                b"<!doctype html><html lang=en><title>Example</title>"
                b"<main><label>Find<input></label></main>"
                if self.path == "/"
                else b'{"elements":[1,2],"status":"ready"}'
            )

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", hits
        finally:
            server.shutdown()


real = pytest.mark.skipif(
    os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1" or not os.getenv("K6_BIN"), reason="local k6 required"
)


@real
@pytest.mark.parametrize("profile,segments,target", [("steady", 1, 0), ("soak", 2, 3000)])
def test_load_and_pins(project, profile, segments, target):
    with service() as (url, hits):
        q = dict(
            users=1,
            seconds=5,
            errors=0,
            p95=target,
            profile=profile,
            segments=segments,
            contains="ready",
        )
        req = dict(root=str(project), url=url + "/check", quick=q)
        preview = dispatch(project, dict(req, action="load_preview"))
        run = dict(req, action="load_run", approved=preview["digest"])
        with pytest.raises(ValueError):
            dispatch(project, dict(run, quick=dict(q, seconds=6)))
        with pytest.raises(ValueError):
            dispatch(project, dict(run, quick=dict(q, segments=3)))
        assert not hits
        result = dispatch(project, run)
        row = result["result"]
        assert hits and row["gate"] == ("PASS" if target else "INCONCLUSIVE"), row
        if segments > 1:
            assert row["complete"] and len(row["between_windows_seconds"]) == 1
        else:
            assert row["performance"] == "NOT_ASSESSED" and row["response"] == "PASS"
        ref = f"{result['kind']}:{row['id']}:{result['sha']}"
        assert reader(project, "get_local_measurement", measurement=ref) == row
        key = row["id"] if segments == 1 else row["segments"][0]["id"]
        (home(project) / "performance" / key / "report.json").write_text("{}")
        assert (
            reader(project, "get_local_measurement", measurement=ref)["reason"]
            == "unverified_evidence"
        )


@real
@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Chromium required")
def test_composite_and_readback(project):
    with closing(sqlite3.connect(project / "test.db")) as db:
        db.executescript("CREATE TABLE entries(n INTEGER); INSERT INTO entries VALUES(1),(2);")
    with service() as (origin, hits):

        def call(action, **params):
            return dispatch(project, dict(root=str(project), action=action, **params))

        basic = dict(origin=origin, page="/")
        assert call("scan", **basic)["inventory"]["source_detected"]
        probe = call("discover_preview", **basic)
        with pytest.raises(ValueError):
            call("discover_run", origin=origin, page="/other", approved=probe["digest"])
        assert not hits
        d = call("discover_run", **basic, approved=probe["digest"])
        assert d["discovery"]["actions"] == 1
        hits.clear()
        spec = dict(
            ui=d["ui"],
            api=dict(origin=origin, steps=[dict(path="/list", fields=dict(elements="array"))]),
            unchanged=dict(file="test.db", table="entries", rows=2),
            load=dict(path="/check", contains="ready", seconds=5, p95_ms=3000),
            consistency=dict(
                matches=[dict(step=1, path=["elements"], operation="length", database="rows")]
            ),
        )
        saved = call("save", text=json.dumps(spec))
        assert call("save", text=json.dumps(call("open", ref=saved["ref"])["plan"])) == saved
        preview = call("verify_preview", **saved)
        with pytest.raises(ValueError):
            call("verify_run", **saved, approved="b" * 64)
        assert not hits
        result = call("verify_run", **saved, approved=preview["digest"])
        row = result["result"]
        assert hits and row["gate"] == "PASS", row
        args = dict(verification=row["id"], verification_sha=result["sha"])
        assert reader(project, "get_local_verification", **args) == row
        from testos_cli import agent_proposal, connection

        link_path = project.parent / "assistant"
        connection.start(link_path, project)
        link = connection.operator(link_path)
        hits.clear()
        draft = agent_proposal.propose(project, "verification", ref=saved["ref"], save=True)
        assert draft["saved"]
        pin = connection.publish(link, None, False, None, False)["approval_digest"]
        connection.publish(link, None, False, pin, False)
        assert not hits and link.inspect()["methods"] == ["verification"]
        summary = link.run()
        assert hits and summary["gate"] == "PASS" and summary == link.result()
        assert summary["stages"][0]["recovery"] == "UNMANAGED"
        (home(project) / "reviewed-plans" / (saved["ref"] + ".json")).write_text("{}")
        with pytest.raises(ValueError):
            call("verify_preview", **saved)
        assert reader(project, "get_local_verification", **args) == row
