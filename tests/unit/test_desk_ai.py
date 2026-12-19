import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli import desk_ai
from testos_cli.project_center import inspect
from testos_cli.project_scan import scan
from testos_cli.project_suite import execute
from testos_cli.runtime_review import run_runtime


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "shop"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    (root / "sensor.py").write_text("def trigger(n): return n > 10\n")
    (root / "test_sensor.py").write_text(
        "from sensor import trigger\ndef test_range():\n"
        "    assert trigger(11)\n    assert not trigger(9)\n"
    )
    return root


def test_local_ai(project):
    calls = []

    class Service(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = {"digest": "a" * 64, "model": "stub", "endpoint": "offline"}
            if len(calls) == 2:
                reply["result"] = {
                    "cases": [{"basis": "above 10", "check": "[10]", "expected": "false"}]
                }
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    center = inspect(project)
    target = desk_ai.candidates(scan(project))[0]
    assert target["probes"] == [10]
    with ThreadingHTTPServer(("127.0.0.1", 0), Service) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            preview = desk_ai.request(url, "test", "above 10", target)
            data = desk_ai.request(url, "test", "above 10", target, preview["digest"])
        finally:
            server.shutdown()
            thread.join()
    assert calls[0] == {"requirement": "above 10", "operators": [">"]}
    plan, code = desk_ai.prepare(project, center, target, "above 10", data)
    assert "target(*[10])" in code
    assert run_runtime(project, plan.parent.name)[0]["gate"] == "PASS"
    data["result"]["cases"][0]["basis"] = "fiction"
    with pytest.raises(ValueError):
        desk_ai.prepare(project, center, target, "above 10", data)
    with pytest.raises(ValueError):
        desk_ai.request("http://invalid.example", "test", "above 10", target)


def test_trace(project):
    class Local(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

    (project / "store.py").write_text("""
import sqlite3
import http.client
def read(port):
    db=sqlite3.connect(':memory:')
    db.execute("create table hidden_table(v text)")
    db.execute("insert into hidden_table values (?)",('secret_value',))
    result=db.execute("select v from hidden_table").fetchone()
    db.close()
    client=http.client.HTTPConnection("127.0.0.1",port,timeout=2)
    client.request("GET","/private_path")
    assert client.getresponse().status == 200
    client.close()
    return result[0]
""")
    with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            (project / "test_sensor.py").write_text(
                "from store import read\ndef test_store():\n    assert read("
                + str(server.server_port)
                + ") == 'secret_value'\n"
            )
            plan = inspect(project)
            report, path = execute(project, plan["suite"]["id"])
        finally:
            server.shutdown()
            thread.join()
    assert report["gate"] == "PASS", report
    raw = path.read_text()
    for private in ("private_path", "hidden_table", "secret_value", "127.0.0.1"):
        assert private not in raw
    for run in report["cases"][0]["runs"]:
        edges = run["observed"]["edges"]
        assert ["test_sensor.py", "store.py", 1] in edges
        assert all(
            any(target.startswith(prefix) for _, target, _ in edges)
            for prefix in ("SQLite/read/", "SQLite/insert/", "HTTP?/")
        )


def test_authorized_repair(project):
    from testos_cli.watch_repair import follow

    source = project / "sensor.py"
    source.write_text("def trigger(n): return n > 11")
    key = inspect(project)["suite"]["id"]
    assert execute(project, key)[0]["gate"] == "BLOCK"
    source.write_text("def trigger(n): return n > 10")
    assert follow(project, key, 10)[0]["gate"] == "PASS"
    (project / "test_sensor.py").write_text(
        "from sensor import trigger\\ndef test_range(): assert True"
    )
    with pytest.raises(ValueError, match="已停止"):
        follow(project, key, 10)
