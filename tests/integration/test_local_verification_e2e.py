"""Real browser, GET and k6 runs. The service and its reset belong to this fixture alone."""

import asyncio
import importlib.util
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from testos_cli.main import app
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1"
    or os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1"
    or not os.getenv("K6_BIN"),
    reason="requires local Chromium and k6 integration flags",
)


@pytest.mark.parametrize("use_map", [False, True], ids=["classic", "state-map"])
def test_public_archive(tmp_path, monkeypatch, use_map):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "evidence"))
    path = tmp_path / "catalog.sqlite"
    hits = []
    fault = False
    fault_route = "/available"

    def reset():
        with closing(sqlite3.connect(path)) as db:
            db.executescript(
                "CREATE TABLE IF NOT EXISTS books(copies INTEGER); "
                "DELETE FROM books; INSERT INTO books VALUES(3),(2);"
            )

    class Archive(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == fault_route and fault:
                with closing(sqlite3.connect(path)) as db:
                    db.executescript("UPDATE books SET copies=copies+1 WHERE rowid=1;")
            self.send_response(200)
            self.send_header(
                "Content-Type", "text/html" if self.path == "/" else "application/json"
            )
            self.end_headers()
            self.wfile.write(
                b'<!doctype html><html lang="en"><title>Archive</title><main>'
                b'<details data-testid="books"><summary>Books</summary>5</details>'
                b"</main></html>"
                if self.path == "/"
                else b'{"status":"ready"}'
            )

        def log_message(self, *args):
            pass

    reset()
    with ThreadingHTTPServer(("127.0.0.1", 0), Archive) as service:
        thread = Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{service.server_port}"
            plan = dict(
                api=dict(origin=origin, steps=[dict(path="/catalog", expect={"status": "ready"})]),
                ui=dict(
                    origin=origin,
                    pages=["/"],
                    views=["desktop"],
                    pixels=True,
                    toggles=[dict(path="/", test_id="books")],
                ),
                load=dict(path="/available", contains="ready", seconds=4, p95_ms=2000),
                unchanged=dict(file=path.name, table="books", rows=2, column="copies", total=5),
                observe_pid=os.getpid(),
            )
            if use_map:
                from testos_cli.ui_tour import pin_map
                from testos_gui.tour import Tour

                ui, _ = pin_map(Tour.model_validate(dict(plan["ui"], explore="state-v1")))
                plan["ui"] = ui.model_dump()
            spec = tmp_path / "plan.json"
            spec.write_text(json.dumps(plan))
            cli = CliRunner()
            args = ["verify-local", str(spec), "--project", str(tmp_path)]
            preview = cli.invoke(app, args)
            assert preview.exit_code == 0, (preview.output, preview.exception)
            digest = json.loads(preview.output)["digest"]
            args.extend(["--approve", digest])
            spec.write_text(json.dumps(dict(plan, load=dict(plan["load"], users=2))))
            assert cli.invoke(app, args).exit_code == 2 and not hits
            spec.write_text(json.dumps(plan))

            def run(code):
                result = cli.invoke(app, args)
                print(result.output)
                assert result.exit_code == code, (result.output, result.exception)
                data = json.loads(result.output)
                assert data["plan"] == digest and data["release"] == "UNDECIDED"
                lookup = [
                    "verification-result",
                    data["id"],
                    "--sha",
                    data["sha"],
                    "--project",
                    str(tmp_path),
                ]
                read = cli.invoke(app, lookup)
                assert read.exit_code == code, read.output
                reduced = json.loads(read.output)
                assert reduced["gate"] == data["gate"]
                assert reduced["data_changed"] is (None if code == 2 else code == 1)
                assert "catalog" not in read.output and "127.0.0.1" not in read.output
                assert cli.invoke(app, [*lookup, "--sha", "0" * 64]).exit_code == 2
                return data

            clean = run(0)
            fault = True
            broken = run(1)
            assert broken["gate"] == "BLOCK"
            assert broken["steps"] == clean["steps"] == dict(ui="OBSERVED", api="PASS", load="PASS")
            assert broken["observations"][-1]["database"]["total"] > 5
            assert broken["observations"][2]["database"]["total"] == 5
            prior = Path(broken["folder"]) / "report.json"
            evidence = prior.read_bytes()
            if use_map:
                import hashlib

                from testos_cli.local_verification import ui_complete
                from testos_cli.ui_map import load_map
                from testos_kernel.ui_map import state_map

                item = broken["ui"]
                ui_dir = prior.parent / item["id"]

                sha = hashlib.sha256((ui_dir / "tour.json").read_bytes()).hexdigest()
                _, observed = load_map(ui_dir, sha)
                assert observed["state_map"]["counts"]["transitions"] == 1
                assert observed["coverage"]["verified"] == 1
                assert ui_complete(ui, observed)
                assert not ui_complete(ui, dict(observed, state_map={}))
                # Even a recomputed projection cannot replace missing action evidence.
                observed["runs"][0]["nodes"][0]["state"]["checks"][0].pop("observed")
                observed["state_map"] = state_map(observed["runs"])
                assert not ui_complete(ui, observed)
            fault = False
            hits.clear()
            stale = run(2)
            assert not hits and set(stale["steps"].values()) == {"NOT_RUN"}
            reset()
            fixed = run(0)
            assert prior.read_bytes() == evidence
            assert len({r["id"] for r in (clean, broken, stale, fixed)}) == 4
            assert fixed["observations"][-1]["process"]["resident_bytes"] > 0
            fault_route = "/catalog"
            fault = True
            early = run(1)
            assert early["steps"] == dict(ui="OBSERVED", api="PASS", load="NOT_RUN")
            assert early["gaps"] == ["restore_fixture_before_retest"]
            assert [s["database"]["total"] for s in early["observations"]] == [5, 5, 6, 6]
            fault = False
            reset()
            if importlib.util.find_spec("mcp"):
                from testos_cli.mcp_server import create_server

                subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
                mcp = create_server(
                    project=tmp_path, verification=fixed["id"], verification_sha=fixed["sha"]
                )

                async def query():
                    result = await mcp.call_tool("get_local_verification", {})
                    return json.loads(result[0][0].text)

                assert asyncio.run(query())["gate"] == "PASS"
                # Invalidate just the test copy. The failure record is left intact.
                tour_dir = Path(fixed["folder"]) / fixed["ui"]["id"]
                image = next(tour_dir.glob("*.png"))
                original = image.read_bytes()
                try:
                    image.write_bytes(b"damaged")
                    assert asyncio.run(query())["gate"] == "INCONCLUSIVE"
                finally:
                    image.write_bytes(original)
            assert prior.read_bytes() == evidence
        finally:
            service.shutdown()
            thread.join(3)
