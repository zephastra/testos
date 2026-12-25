import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli.local_api import ApiPlan, Get, check, draft
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.fixture
def service():
    hits = []

    class Public(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            status = {"/move": 302, "/none": 404}.get(self.path, 200)
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/unexpected")
            if self.path == "/start":
                self.send_header("Set-Cookie", "tmp=value; Path=/")
            self.end_headers()
            body = {
                "/start": {"id": 7, "item": "green", "description": "hidden response text"},
                "/item/7": {"id": 7, "stateless": "Cookie" not in self.headers},
                "/other": {"id": 8},
                "/flag": {"ok": 1},
                "/none": {"present": False},
                "/plain": None,
            }.get(self.path, {})
            self.wfile.write(json.dumps(body).encode() if body is not None else b"bad")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Public) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", hits
        finally:
            server.shutdown()
            worker.join(3)


FIRST = {"path": "/start", "fields": {"id": "integer"}, "expect": {"item": "green"}}
SECOND = {
    "path": "/item/{id}",
    "previous_id": "id",
    "allowed_ids": [6, 7],
    "same": ["id"],
    "expect": {"stateless": True},
}


def test_cli_scope_and_replay(service, tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    origin, hits = service
    path = tmp_path / "plan.json"
    data = dict(
        origin=origin,
        steps=[FIRST, SECOND, {"path": "/none", "status": 404, "expect": {"present": False}}],
    )
    path.write_text(json.dumps(data))
    args = ["api-check", str(path), "--project", str(tmp_path)]
    cli = CliRunner()
    preview = cli.invoke(app, args)
    assert preview.exit_code == 0, preview.output
    pin = json.loads(preview.output)["digest"]
    assert hits == []
    args += ["--approve", pin]
    path.write_text(json.dumps(dict(data, steps=[FIRST])))
    assert cli.invoke(app, args).exit_code == 2 and hits == []
    path.write_text(json.dumps(data))
    runs = [cli.invoke(app, args) for _ in range(2)]
    assert all(r.exit_code == 0 and "hidden response text" not in r.output for r in runs)
    a, b = [json.loads(r.output) for r in runs]
    assert a["id"] != b["id"] and a["plan"] == b["plan"] == pin
    assert a["gate"] == "PASS" and hits == ["/start", "/item/7", "/none"] * 2


@pytest.mark.parametrize(
    "step,gate",
    [
        ({"path": "/move", "fields": {"id": "integer"}}, "BLOCK"),
        ({"path": "/flag", "expect": {"ok": True}}, "BLOCK"),
        ({"path": "/plain", "expect": {"ok": True}}, "BLOCK"),
        (dict(SECOND, allowed_ids=[9]), "INCONCLUSIVE"),
        ({"path": "/other", "same": ["id"]}, "BLOCK"),
        ({"path": "/none", "expect": {"present": False}}, "BLOCK"),
    ],
)
def test_stop_without_following_redirects_or_unapproved_values(service, step, gate):
    origin, hits = service
    record = check(
        ApiPlan(origin=origin, steps=[FIRST, step, {"path": "/last", "expect": {"ok": True}}])
    )
    assert record["gate"] == gate and record["steps"][-1]["status"] == "NOT_RUN"
    assert "/unexpected" not in hits and "/last" not in hits and "/item/7" not in hits


@pytest.mark.parametrize(
    "path", ["https://invalid.example", "/../x", "//host", "/a?b", "/a#b", "/{id}"]
)
def test_no_out_of_scope_paths(path):
    with pytest.raises(ValueError):
        Get(path=path, expect={"ok": True})


def test_contract_candidates_have_no_automatic_authority(tmp_path):
    schema = dict(type="object", properties={"id": {"type": "integer"}}, required=["id"])
    op = {"responses": {"200": {"content": {"application/json": {"schema": schema}}}}}
    document = {
        "openapi": "3.1.0",
        "servers": [{"url": "http://ignored.invalid/"}],
        "paths": {
            "/start": {"get": op},
            "/write": {"post": op},
            "/p/{id}": {"get": op},
            "/bad": {"get": dict(op, security=[{"auth": []}])},
        },
    }
    result = draft(document)
    assert len(result["gaps"]) == 3 and result["steps"] == [
        {"path": "/start", "fields": {"id": "integer"}}
    ]
    source = tmp_path / "openapi.json"
    source.write_text(json.dumps(document))
    args = ["api-check", str(source), "--openapi"]
    cli = CliRunner()
    assert json.loads(cli.invoke(app, args).output) == result
    assert cli.invoke(app, [*args, "--approve", "abc"]).exit_code == 2


@pytest.mark.parametrize(
    "origin",
    [
        "https://127.0.0.1:9001",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:1023",
        "http://example.com:8000",
    ],
)
def test_external_rejected(origin):
    with pytest.raises(ValueError):
        ApiPlan(origin=origin, steps=[FIRST])


@pytest.mark.parametrize("field", ["cookie", "sessionToken", "api_key", "password"])
def test_no_private_fields(field):
    with pytest.raises(ValueError):
        Get(path="/ok", fields={field: "string"})


@pytest.mark.parametrize("payload", [b'{"id":1,"id":2}', b'{"id":NaN}', b'{"id":Infinity}', b"[]"])
def test_no_ambiguous_json(payload):
    from testos_cli.local_api import decode

    with pytest.raises(ValueError):
        decode(payload)
