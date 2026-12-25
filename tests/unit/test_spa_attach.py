"""A running site stays owner-managed. No approval or recovery is inferred."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest
from testos_cli import spa_attach as attach
from testos_cli.local_retest import read, write
from testos_cli.main import app
from testos_cli.project_scan import fingerprint as sha
from testos_cli.spa import events
from testos_cli.spa_connection import Connection, Policy, Running, database_options
from testos_cli.spa_setup import project_sample
from testos_contracts.spa import PageRead
from typer.testing import CliRunner


def settings():
    return dict(target="http://127.0.0.1:4444", policy="scope.json", session="env:TESTOS_TRIAL")


def policy():
    return dict(
        scope=dict(
            sign_in="/login",
            login_path="/session",
            role="operator",
            page="/form",
            endpoint="/item",
            method="PUT",
            status=200,
            reads=["/item"],
            assets="/static",
            labels=["Apply", "Color"],
            before={"color": "Purple"},
            changes={"color": "Green"},
            tables=["things"],
        ),
        action="Apply",
        columns=dict(things=["id", "color"]),
        revision="a" * 64,
        auth="basic",
    )


def test_connection_restricts_files_secrets_and_external_targets():
    base = settings()
    assert Connection(**base).recovery is None
    for change in (
        dict(target="http://localhost:4444"),
        dict(target="http://127.0.0.1:99999"),
        dict(policy="../scope.json"),
        dict(session="private-value"),
        dict(recovery="external"),
        dict(recovery="script", database="env:TESTOS_DB"),
        dict(deploy="run"),
    ):
        with pytest.raises(ValueError):
            Connection(**(base | change))
    raw = "postgresql://reader:sample@127.0.0.1:5432/demo"
    assert database_options(raw)["dbname"] == "demo"
    for invalid in (
        raw + "?host=other",
        raw + "#test",
        raw.replace("127.0.0.1", "other"),
        raw + "/test",
        raw.replace(":sample", ""),
        raw.replace("reader", "role%2Creader"),
    ):
        with pytest.raises(ValueError):
            database_options(invalid)
    for change in (
        dict(action="Remove"),
        dict(columns={"other": ["id"]}),
        dict(columns={"things": ["password"]}),
        dict(expected={"missing": []}),
        dict(preserved=""),
    ):
        with pytest.raises(ValueError):
            Policy(**(policy() | change))


def test_secrets_and_failed_configuration_do_not_leak(tmp_path, monkeypatch):
    write(tmp_path / "connection.json", settings())
    write(tmp_path / "scope.json", policy())
    monkeypatch.setenv("TESTOS_TRIAL", "test-hidden-value")
    res = CliRunner().invoke(
        app, ["spa-attach", str(tmp_path / "connection.json"), str(tmp_path / "out")]
    )
    assert res.exit_code != 0 and "test-hidden-value" not in res.output
    monkeypatch.setenv(
        "TESTOS_TRIAL", json.dumps(dict(identity="sample", password="test-hidden-value"))
    )
    site = Running(Connection(**settings()), Policy(**policy()))
    assert not hasattr(site, "start") and not hasattr(site, "restore")
    with pytest.raises(ValueError):
        site.site(None)
    with pytest.raises(ValueError):
        attach.prepare(site, tmp_path / "attempt", None, None, tmp_path / "other")
    assert not (tmp_path / "attempt/run").exists()


def test_role_and_plan_change_binding_but_password_does_not(monkeypatch):
    def build(identity, secret, revision):
        monkeypatch.setenv("TESTOS_TRIAL", json.dumps(dict(identity=identity, password=secret)))
        return Running(
            Connection(**settings()), Policy(**(policy() | dict(revision=revision * 64)))
        )

    known = build("editor", "one", "a")
    assert known.binding == build("editor", "two", "a").binding
    assert known.binding != build("user", "one", "a").binding
    assert known.binding != build("editor", "one", "b").binding


def test_reference_hash_covers_siblings_and_foreign_keys():
    schema = {"things": {"primary": "id"}}
    binding = dict(schema=schema, table="things", columns={"field": "label"})
    rows = dict(things=[dict(id=2, label="A", parent=7), dict(id=3, label="B", parent=7)])

    def stable():
        return sha(project_sample(2, binding, schema, rows)[1])

    original = stable()
    rows["things"][0]["label"] = "C"
    assert stable() == original
    rows["things"][0]["parent"] = 8
    assert stable() != original
    rows["things"][0]["parent"] = 7
    rows["things"][1]["label"] = "D"
    assert stable() != original


def test_survey_cannot_arm_or_expand_authorization():
    ev = events()
    guard = attach.ReadBoundary("http://127.0.0.1:4567", PageRead(reads=["/allowed"]), ev)
    with pytest.raises(ValueError):
        guard.arm()
    stopped = []
    for path, method in [
        ("/allowed?x=1", "GET"),
        ("/private/token", "GET"),
        ("/list", "GET"),
        ("/allowed", "POST"),
        ("/other/123", "GET"),
    ]:
        req = SimpleNamespace(url=guard.origin + path, method=method, redirected_from=None)
        guard.handle(SimpleNamespace(request=req, abort=lambda: stopped.append(True)))
    assert len(stopped) == 5 and not ev["writes"] and ev["review_get"] == ["/allowed", "/list"]
    assert "token" not in json.dumps(ev)


def test_repeated_discovery_keeps_the_original_control_evidence(tmp_path):
    obs = dict(proof={"color": "f1"}, offer=dict(buttons={"b1": "Apply"}, fields=["f1"]))
    stored = dict(schema={"item": {"primary": "id", "columns": {"id": "integer"}}})
    acquired = dict(sample=3)
    packet = attach.offer(obs, stored)
    write(tmp_path / "offer.json", packet)
    write(
        tmp_path / "discovery.json",
        dict(binding="scope", packet=sha(packet), proof=sha([obs, stored, acquired])),
    )
    newer = dict(obs, offer=dict(obs["offer"], buttons={"b1": "Apply", "b2": "Back"}))
    assert attach.initial_observation(tmp_path, "scope", newer, stored, acquired) == obs
    with pytest.raises(ValueError):
        attach.initial_observation(tmp_path, "scope", newer, stored, dict(sample=4))
    with pytest.raises(ValueError):
        attach.initial_observation(tmp_path, "other", newer, stored, acquired)
    with pytest.raises(ValueError):
        attach.initial_observation(
            tmp_path, "scope", dict(newer, proof={"color": "f2"}), stored, acquired
        )


def test_approved_run_cannot_be_repeated(tmp_path, monkeypatch):
    draft = {"payload": "draft"}
    monkeypatch.setattr(attach, "attached", lambda *args: (draft, None, None))
    (tmp_path / "setup").mkdir()
    write(tmp_path / "setup/proposal.json", {})
    with pytest.raises(ValueError, match="Wrong approval"):
        attach.submit(None, tmp_path, None, "x" * 64)
    assert not (tmp_path / "run").exists()
    (tmp_path / "run").mkdir()
    with pytest.raises(FileExistsError):
        attach.submit(None, tmp_path, None, sha(draft))


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Chromium opt-in")
def test_url_only_browser_blocks_submissions_and_never_returns_values(tmp_path):
    seen = []

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append(self.path)
            self.send_response(404 if self.path == "/missing" else 200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if self.path == "/form":
                self.wfile.write(b"""<form><input value='not-in-record'><button>Save</button></form>
                <script>fetch('/items');fetch('/save',{method:'POST'});fetch('/secret');
                fetch('/form?q=1');</script>""")

        do_POST = do_GET

    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            origin = f"http://127.0.0.1:{http.server_port}"
            with attach.chromium() as browser:
                result = attach.survey(dict(target=origin + "/form"), tmp_path / "out", browser)
                missing = attach.survey(
                    dict(target=origin + "/missing"), tmp_path / "error", browser
                )
            assert seen == ["/form", "/missing"]
            assert result["controls"]["input"] == 1 and result["writes"] == 0
            assert result["status"] == missing["status"] == "PARTIAL"
            assert result["business"] == "NOT_RUN" and "/items" in result["review_get"]
            assert "/secret" not in result["review_get"]
            assert "not-in-record" not in json.dumps(
                [result, read(tmp_path / "out/observation.json")]
            )
        finally:
            http.shutdown()
            worker.join()
