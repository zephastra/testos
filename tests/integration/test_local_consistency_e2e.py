"""The same onboarding and comparison pipeline across two independent synthetic schemas."""

import json
import os
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli.local_fixture import Fixture, create
from testos_cli.local_plan import prepare
from testos_cli.local_verification import Verification, summary, verify
from testos_cli.project_scan import fingerprint
from testos_cli.ui_tour import execute
from testos_gui.tour import Tour

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1"
    or os.getenv("TESTOS_LOCAL_LOAD_E2E") != "1"
    or not os.getenv("K6_BIN"),
    reason="local Chromium and k6 required",
)


@pytest.mark.parametrize(
    "table,key,metric,path",
    [("books", "shelf", "copies", "/catalog"), ("cells", "serial", "charge", "/energy")],
)
def test_onboard(tmp_path, monkeypatch, table, key, metric, path):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    seed = tmp_path / "seed.db"
    with closing(sqlite3.connect(seed)) as conn:
        conn.executescript(
            f"CREATE TABLE {table}({key} INTEGER PRIMARY KEY,{metric} INTEGER);"
            f"INSERT INTO {table} VALUES (1,3),(2,2);"
        )
    source = seed.read_bytes()
    fixture_id = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    fixture = Fixture(root, fixture_id)
    schema = dict(type="object", required=["data"], properties={"data": dict(type="object")})
    op = dict(responses={"200": dict(content={"application/json": dict(schema=schema)})})
    (root / "openapi.json").write_text(
        json.dumps(dict(openapi="3.0.2", paths={path: dict(get=op)}))
    )
    checks = dict(
        load=dict(path="/probe", contains="ok", seconds=4, p95_ms=2000),
        unchanged=dict(file="working.sqlite", table=table, rows=2, column=metric, total=5),
        consistency=dict(
            key_column=key,
            matches=[
                dict(step=1, path=["data", "count"], database="rows"),
                dict(step=1, path=["data", "items"], operation="length", database="rows"),
                dict(
                    step=1, path=["data", "items"], operation="sum", field=metric, database="total"
                ),
            ],
        ),
    )
    spec = tmp_path / "checks.json"
    spec.write_text(json.dumps(checks))
    traffic = []
    fault = ""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            traffic.append(self.path)
            content = "application/json"
            if self.path == "/":
                content = "text/html"
                body = (
                    b"<!doctype html><html lang=en><title>Example</title>"
                    b"<main><label>Find<input></label></main>"
                )
            elif self.path == path:
                if fault == "swap":
                    with closing(sqlite3.connect(fixture.work)) as db:
                        db.execute(f"UPDATE {table} SET {metric}=5-{metric}")
                        db.commit()
                items = [{metric: 3}, {metric: 1 if fault == "api" else 2}]
                if fault == "missing":
                    items[1] = {}
                body = json.dumps(dict(data=dict(items=items, count=2), extra="unrelated")).encode()
            else:
                body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", content)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            draft = prepare(root, origin)
            assert not traffic and "verify" not in draft["plans"]
            discovery = Tour.model_validate(draft["plans"]["ui"])
            location, _, sha = execute(discovery, tmp_path / "ui", "")
            with pytest.raises(ValueError):
                prepare(root, origin, tour=location, sha="0" * 64, checks=spec)
            traffic.clear()
            data = prepare(root, origin, tour=location, sha=sha, checks=spec)
            assert not traffic and not data["gaps"], data["gaps"]
            plan = Verification.model_validate(data["plans"]["verify"])
            preview = verify(root, plan, "", fixture=fixture_id)
            assert not traffic and preview["scope"]["format"] == "local-verification/3"
            for fault, gate in (
                ("api", "BLOCK"),
                ("swap", "BLOCK"),
                ("missing", "INCONCLUSIVE"),
                ("", "PASS"),
            ):
                traffic.clear()
                run = verify(root, plan, preview["digest"], fixture=fixture_id)
                current = summary(root, run["id"], run["sha"])
                assert current["gate"] == gate, (fault, run["gaps"])
                assert ("/probe" in traffic) == (not fault)
                assert current["data_changed"] == (fault == "swap")
                assert current["consistency"][-1] == {
                    "api": "BLOCK",
                    "missing": "INCONCLUSIVE",
                }.get(fault, "PASS")
                assert fixture.matches() and seed.read_bytes() == source
                assert "unrelated" not in json.dumps(run)
            # An edited PASS cannot shed required reconciliation evidence.
            from pathlib import Path

            report = Path(run["folder"]) / "report.json"
            original = report.read_bytes()
            record = json.loads(original)
            record["consistency"]["values"][2] = 4
            try:
                report.write_text(json.dumps(record))
                with pytest.raises(ValueError):
                    summary(root, run["id"], fingerprint(record))
                record.pop("consistency")
                report.write_text(json.dumps(record))
                with pytest.raises(ValueError):
                    summary(root, run["id"], fingerprint(record))
            finally:
                report.write_bytes(original)
        finally:
            server.shutdown()
            thread.join()
